from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_ENV", "test")
os.environ["JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED"] = "false"
os.environ["GEMINI_API_KEY"] = ""

from tests.synthetic_catalogue import DISHES, RESTAURANTS  # noqa: E402


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    """Fresh isolated SQLite DB + seeded synthetic catalogue + fresh app per test."""
    pg = os.environ.get("TEST_DATABASE_URL")  # optional: run the whole suite against PostgreSQL
    monkeypatch.setenv("DATABASE_URL", pg or f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from app.core import config, ratelimit
    from app.database import session as dbs

    config.reset_settings_cache()
    dbs.reset_engine()
    ratelimit.reset()
    from app.database.models import Base, Dish, Restaurant

    if pg:  # exercise the real Alembic migration on PostgreSQL
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import text

        with dbs.get_engine().begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
        command.upgrade(cfg, "head")
        dbs.reset_engine()
    else:
        Base.metadata.create_all(dbs.get_engine())
    with dbs.session_scope() as s:
        for r in RESTAURANTS:
            s.add(Restaurant(**r))
        s.flush()
        for d in DISHES:
            d = dict(d)
            d.setdefault("allergen_data_ok", True)
            s.add(Dish(**d, is_available=d["id"] != "TD06"))
    yield
    dbs.reset_engine()
    config.reset_settings_cache()


@pytest.fixture()
def client(app_env):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1:8000") as c:
        yield c


class Helper:
    def __init__(self, client):
        self.c = client

    def token(self, diet="nonveg", allergens=(), city="Bengaluru", budget=None) -> str:
        body = {"diet": diet, "allergens": list(allergens), "city": city}
        if budget is not None:
            body["budget"] = budget
        r = self.c.post("/api/eval/token", json=body)
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"token"}
        return r.json()["token"]

    @staticmethod
    def h(token):
        return {"Authorization": f"Bearer {token}"}

    def add(self, token, dish_id, qty=1):
        return self.c.post("/api/cart/items", json={"dish_id": dish_id, "quantity": qty}, headers=self.h(token))

    def preview(self, token):
        return self.c.post("/api/orders/preview", headers=self.h(token))

    def place(self, token, cid, renewal=None):
        body = {"confirmation_id": cid}
        if renewal:
            body["renewal_id"] = renewal
        return self.c.post("/api/orders", json=body, headers=self.h(token))


@pytest.fixture()
def api(client):
    return Helper(client)


@pytest.fixture()
def live_server(app_env):
    """Real uvicorn server on a free port (for the MCP SDK client over actual HTTP)."""
    import socket
    import threading
    import time

    import httpx
    import uvicorn

    from app.main import create_app

    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    th.join(timeout=10)
