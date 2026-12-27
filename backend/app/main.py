"""Single FastAPI process: /api/*, Streamable HTTP MCP at exactly /mcp, the built React UI at /,
plus the order-lifecycle worker (started in the lifespan)."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import router as api_router
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AuthError, CommerceError
from app.database.session import session_scope
from app.mcp.server import mcp
from app.services.auth import authenticate
from app.worker.simulator import run_worker


log = logging.getLogger("twiggy")


class MCPAuthMiddleware:
    """Pure ASGI gate: every request to /mcp must carry a valid bearer JWT for an existing user."""

    def __init__(self, app):  # noqa: ANN001
        self.app = app

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] == "http" and (
            scope["path"] == "/mcp" or scope["path"].startswith("/mcp/")
        ):
            if scope["path"] != "/mcp":
                return await _json(
                    send,
                    404,
                    {
                        "error": {
                            "code": "NOT_FOUND",
                            "message": "MCP endpoint is exactly /mcp",
                        }
                    },
                )

            headers = {
                k.decode().lower(): v.decode()
                for k, v in scope["headers"]
            }

            try:
                if scope["method"] == "OPTIONS":
                    return await self.app(scope, receive, send)

                ip = (scope.get("client") or ("unknown",))[0]
                ratelimit.check(
                    ip,
                    "mcp",
                    get_settings().rate_limit_per_minute,
                )

                scheme, _, token = headers.get(
                    "authorization",
                    "",
                ).partition(" ")

                if scheme.lower() != "bearer" or not token.strip():
                    raise AuthError("Missing bearer token")

                def verify() -> None:
                    with session_scope() as session:
                        authenticate(session, token.strip())

                await anyio.to_thread.run_sync(verify)

            except CommerceError as exc:
                headers_out = None
                if exc.status == 401:
                    headers_out = {
                        "www-authenticate": 'Bearer realm="twiggy-genie"'
                    }

                return await _json(
                    send,
                    exc.status,
                    {"error": exc.as_dict()},
                    headers_out,
                )

        await self.app(scope, receive, send)


async def _json(
    send,
    status: int,
    body: dict,
    extra: dict | None = None,
) -> None:  # noqa: ANN001
    raw = json.dumps(body).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(raw)).encode()),
    ]
    headers += [
        (k.encode(), v.encode())
        for k, v in (extra or {}).items()
    ]

    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": headers,
        }
    )
    await send(
        {
            "type": "http.response.body",
            "body": raw,
        }
    )


def create_app() -> FastAPI:
    settings = get_settings()

    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    mcp_app = mcp.http_app(
        path="/mcp",
        transport="streamable-http",
        stateless_http=True,
        json_response=True,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = asyncio.Event()

        task = (
            asyncio.create_task(run_worker(stop))
            if settings.simulator_enabled
            else None
        )

        try:
            async with mcp_app.lifespan(app):
                yield
        finally:
            stop.set()
            if task:
                await task

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        description=(
            "Twiggy Genie - simulated food ordering. "
            "REST + MCP share one commerce layer."
        ),
    )

    app.add_middleware(MCPAuthMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=[
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ],
        allow_headers=[
            "authorization",
            "content-type",
            "mcp-protocol-version",
            "mcp-session-id",
            "accept",
        ],
        expose_headers=["mcp-session-id"],
    )
    @app.middleware("http")
    async def security_headers(
        request: Request,
        call_next,
    ):  # noqa: ANN001
        rid = uuid.uuid4().hex[:12]

        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001
            log.exception(
                "unhandled error rid=%s path=%s",
                rid,
                request.url.path,
            )  # no headers/bodies logged

            response = JSONResponse(
                {
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "Unexpected server error",
                        "request_id": rid,
                    }
                },
                status_code=500,
            )

        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"

        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"

        return response

    @app.exception_handler(CommerceError)
    async def _commerce(
        _: Request,
        exc: CommerceError,
    ):  # noqa: ANN001
        headers = (
            {"WWW-Authenticate": "Bearer"}
            if exc.status == 401
            else None
        )
        return JSONResponse(
            {"error": exc.as_dict()},
            status_code=exc.status,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(
        _: Request,
        exc: RequestValidationError,
    ):  # noqa: ANN001
        errors = [
            {
                "field": ".".join(
                    str(part)
                    for part in item["loc"]
                    if part not in ("body", "query", "path")
                ),
                "message": item["msg"],
                "type": item["type"],
            }
            for item in exc.errors()
        ]  # never echo submitted values (could contain secrets)

        return JSONResponse(
            {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed",
                    "details": {"errors": errors},
                }
            },
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(
        _: Request,
        exc: StarletteHTTPException,
    ):  # noqa: ANN001
        code = {
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            401: "UNAUTHENTICATED",
        }.get(exc.status_code, "HTTP_ERROR")

        return JSONResponse(
            {
                "error": {
                    "code": code,
                    "message": str(exc.detail),
                }
            },
            status_code=exc.status_code,
        )

    app.include_router(api_router)

    # MCP routes are registered at the root app so the endpoint is exactly
    # /mcp (no mount redirect, no /mcp/mcp).
    app.router.routes.extend(mcp_app.routes)

    dist = Path(settings.frontend_dist)

    @app.api_route(
        "/{full_path:path}",
        methods=["GET", "HEAD"],
        include_in_schema=False,
    )
    async def spa(
        full_path: str,
        request: Request,
    ):  # noqa: ANN001
        path = "/" + full_path

        if path.startswith("/api") or path.startswith("/mcp"):
            return JSONResponse(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No such API route",
                    }
                },
                status_code=404,
            )

        if not dist.is_dir():
            return JSONResponse(
                {
                    "app": settings.app_name,
                    "ui": "not built",
                    "hint": (
                        "cd frontend && npm ci && npm run build"
                    ),
                    "api_docs": "/api/docs",
                },
                status_code=200,
            )

        candidate = (dist / full_path).resolve()

        if (
            full_path
            and dist.resolve() in candidate.parents
            and candidate.is_file()
        ):
            return FileResponse(candidate)

        return FileResponse(dist / "index.html")

    return app


app = create_app()