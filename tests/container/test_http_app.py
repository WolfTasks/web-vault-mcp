import socket
import threading
import time

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.testclient import TestClient

from web_vault.container.http_app import build_app
from web_vault.server import create_server
from web_vault.store import SiteStore

KEY = "k-SECRET-0123456789"
PORT = 8765
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "t", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def no_dialog(summary: str) -> bool:
    return False


def make_app(fake_keyring, tmp_path, port=PORT):
    server = create_server(SiteStore(fake_keyring), dialog=no_dialog, audit_path=tmp_path / "a.log")
    return build_app(server, KEY, port)


@pytest.fixture
def client(fake_keyring, tmp_path):
    with TestClient(make_app(fake_keyring, tmp_path), base_url=f"http://127.0.0.1:{PORT}") as c:
        yield c


def auth(**extra):
    return {"Authorization": f"Bearer {KEY}", **MCP_HEADERS, **extra}


def test_ok_without_key(client):
    r = client.get("/ok")
    assert r.status_code == 200
    assert r.text == "web-vault ok"


def test_ok_wrong_host_421(client):
    # Same host rule as /mcp, so the diagnosis 200 / 401 / 421 from /ok works.
    r = client.get("/ok", headers={"Host": "example.invalid"})
    assert r.status_code == 421
    assert "web-vault" not in r.text


def test_ok_localhost_host_allowed(client):
    assert client.get("/ok", headers={"Host": "localhost:8765"}).status_code == 200


def test_mcp_without_key_401(client):
    r = client.post("/mcp", json=INIT, headers=MCP_HEADERS)
    assert r.status_code == 401
    assert r.json() == {"error": "unauthorized"}
    assert KEY not in r.text


def test_mcp_wrong_key_401(client):
    r = client.post("/mcp", json=INIT, headers={**MCP_HEADERS, "Authorization": "Bearer nope"})
    assert r.status_code == 401
    assert KEY not in r.text
    assert "nope" not in r.text


def test_mcp_wrong_host_rejected(client):
    r = client.post("/mcp", json=INIT, headers=auth(Host="172.20.0.5:8765"))
    # The SDK's own host check answers 421 Misdirected Request (not 403).
    assert r.status_code == 421


def test_localhost_host_allowed(client):
    r = client.post("/mcp", json=INIT, headers=auth(Host="localhost:8765"))
    assert r.status_code not in (401, 403)


def test_foreign_origin_403(client):
    r = client.post("/mcp", json=INIT, headers=auth(Origin="http://evil.example"))
    assert r.status_code == 403


async def test_list_sites_over_http(fake_keyring, tmp_path, jira_site):
    SiteStore(fake_keyring).put(jira_site)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = uvicorn.Config(
        make_app(fake_keyring, tmp_path, port), host="127.0.0.1", port=port, log_level="warning"
    )
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if srv.started:
                break
            time.sleep(0.05)
        assert srv.started
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {KEY}"})
        async with http:
            transport = streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=http)
            async with Client(transport) as c:
                result = await c.call_tool("list_sites", {})
        assert jira_site.name in "".join(
            getattr(x, "text", "") for x in result.content
        )
    finally:
        srv.should_exit = True
        thread.join(timeout=5)
