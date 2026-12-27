"""The agent's ONLY way to touch commerce: a real MCP client (Streamable HTTP, local ASGI transport)
calling the eight registered tools with the authenticated user's bearer token."""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from app.core.config import get_settings

WRITE_TOOLS = {"add_to_cart", "preview_order", "place_order", "cancel_order"}
_REDACT_KEYS = {"confirmation_id", "renewal_id"}


@dataclass
class ToolResult:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    code: str | None = None
    message: str | None = None


class ToolBudgetExceeded(RuntimeError):
    pass


def _redact(args: dict[str, Any]) -> dict[str, Any]:
    return {k: ("***" if k in _REDACT_KEYS else v) for k, v in args.items()}


class MCPToolClient:
    """Async context manager. Holds one MCP session for a chat turn and records a redacted trace."""

    def __init__(self, app: Any, token: str, max_calls: int | None = None):
        self.app = app
        self.token = token
        s = get_settings()
        self.max_calls = max_calls or s.agent_max_tool_calls
        self.timeout = s.agent_tool_timeout_seconds
        self.trace: list[dict[str, Any]] = []
        self._client: Client | None = None
        self.tool_names: list[str] = []

    def _factory(self, headers=None, timeout=None, auth=None, **_kw):  # noqa: ANN001
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), headers=headers, timeout=timeout,
                                 auth=auth, base_url="http://twiggy.internal", follow_redirects=False)

    async def __aenter__(self) -> "MCPToolClient":
        transport = StreamableHttpTransport("http://twiggy.internal/mcp", headers={"Authorization": f"Bearer {self.token}"},
                                            httpx_client_factory=self._factory)
        self._client = Client(transport, timeout=self.timeout)
        await self._client.__aenter__()
        self.tool_names = [t.name for t in await self._client.list_tools()]
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._client:
            await self._client.__aexit__(*exc)

    async def call(self, name: str, args: dict[str, Any] | None = None) -> ToolResult:
        args = {k: v for k, v in (args or {}).items() if v is not None}
        if len(self.trace) >= self.max_calls:
            raise ToolBudgetExceeded("tool-call budget for this turn exhausted")
        if name not in self.tool_names:
            raise ValueError(f"tool {name} is not registered")
        assert self._client is not None
        t0 = time.perf_counter()
        attempts = 1 if name in WRITE_TOOLS else 2  # never blindly retry a write
        res: ToolResult | None = None
        for attempt in range(attempts):
            try:
                r = await asyncio.wait_for(self._client.call_tool(name, args, raise_on_error=False), self.timeout)
                if r.is_error:
                    text = " ".join(getattr(c, "text", "") for c in r.content)
                    code, _, msg = text.partition(": ")
                    res = ToolResult(False, code=code if code.isupper() or "_" in code else "TOOL_ERROR", message=msg or text)
                else:
                    data = r.structured_content if r.structured_content is not None else json.loads(r.content[0].text)
                    if isinstance(data, dict) and set(data) == {"result"} and isinstance(data["result"], dict):
                        data = data["result"]
                    res = ToolResult(True, data)
                break
            except (asyncio.TimeoutError, httpx.TransportError) as e:
                res = ToolResult(False, code="TOOL_TIMEOUT" if isinstance(e, asyncio.TimeoutError) else "TOOL_TRANSPORT",
                                 message="The tool did not respond in time" if attempts == 1 or attempt else None)
                if name in WRITE_TOOLS:
                    res.message = "The tool did not respond; the action may not have completed. Check your cart/orders before retrying."
        assert res is not None
        self.trace.append({
            "tool": name, "args": _redact(args), "ok": res.ok, "ms": round((time.perf_counter() - t0) * 1000, 1),
            "error_code": res.code, "summary": _summarise(name, res),
        })
        return res


def _summarise(name: str, r: ToolResult) -> str:
    if not r.ok:
        return f"{r.code}: {(r.message or '')[:120]}"
    d = r.data
    if name == "search_restaurants":
        return f"{d.get('total', 0)} restaurants ({d.get('match_mode')})"
    if name == "get_menu":
        return f"{len(d.get('dishes', []))} dishes shown, {d.get('hidden_count', 0)} hidden"
    if name in ("add_to_cart", "view_cart"):
        return f"cart total ₹{d.get('total')}, {len(d.get('items', []))} lines"
    if name == "preview_order":
        return f"quote total ₹{d.get('total')} (confirmation issued)"
    if name == "place_order":
        return "order placed" if d.get("placed") else "renewed approval required"
    return f"status {d.get('status')}"
