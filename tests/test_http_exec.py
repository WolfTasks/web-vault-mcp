import base64
import json

import httpx
import pytest

from web_vault.http_exec import (
    MAX_BODY_CHARS,
    RequestRejected,
    WebResult,
    execute,
)
from web_vault.site import Site
from web_vault.urls import PathRejected


async def test_bearer_header_sent(jira_site, respx_mock):
    r = respx_mock.get("https://jira.example.com/rest/api/2/myself").respond(json={"name": "w"})
    res = await execute(jira_site, "GET", "/rest/api/2/myself")
    assert r.calls[0].request.headers["authorization"] == "Bearer pat-SECRET-123456"
    assert res.status == 200 and '"name"' in res.body


async def test_basic_auth(cloud_site, respx_mock):
    r = respx_mock.get("https://kunde.atlassian.net/x").respond(200)
    await execute(cloud_site, "GET", "/x")
    expected = base64.b64encode(b"me@example.com:cloud-SECRET-abcdef").decode()
    assert r.calls[0].request.headers["authorization"] == "Basic " + expected


async def test_custom_header_auth(respx_mock):
    site = Site(
        name="gitlab",
        base_url="https://gitlab.example.com",
        auth="header",
        header_name="PRIVATE-TOKEN",
        secret="glpat-SECRET-999",
    )
    r = respx_mock.get("https://gitlab.example.com/api/v4/user").respond(200)
    await execute(site, "GET", "/api/v4/user")
    request = r.calls[0].request
    assert request.headers["private-token"] == "glpat-SECRET-999"
    assert "authorization" not in request.headers


@pytest.mark.parametrize(
    "h", ["Authorization", "cookie", "Proxy-Authorization", "X-Forwarded-Host", "AUTHORIZATION"]
)
async def test_blocked_request_headers(jira_site, respx_mock, h):
    with pytest.raises(RequestRejected):
        await execute(jira_site, "GET", "/x", headers={h: "v"})
    assert respx_mock.calls.call_count == 0


async def test_own_header_name_blocked(respx_mock):
    site = Site(
        name="gitlab",
        base_url="https://gitlab.example.com",
        auth="header",
        header_name="PRIVATE-TOKEN",
        secret="s3cret-value",
    )
    with pytest.raises(RequestRejected):
        await execute(site, "GET", "/x", headers={"private-token": "other"})
    assert respx_mock.calls.call_count == 0


async def test_allowed_headers_forwarded_case_insensitive(jira_site, respx_mock):
    r = respx_mock.get("https://jira.example.com/x").respond(200)
    await execute(jira_site, "GET", "/x", headers={"ACCEPT": "application/json"})
    assert r.calls[0].request.headers["accept"] == "application/json"


async def test_invalid_path_rejected_before_io(jira_site, respx_mock):
    with pytest.raises(PathRejected):
        await execute(jira_site, "GET", "//evil.example/x")
    assert respx_mock.calls.call_count == 0


async def test_cross_origin_redirect_not_followed(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(
        302, headers={"Location": "https://login.microsoftonline.com/abc"}
    )
    entra = respx_mock.get("https://login.microsoftonline.com/abc")
    res = await execute(jira_site, "GET", "/x")
    assert not entra.called
    assert res.status == 302 and "login.microsoftonline.com" in res.note
    assert "web-vault set-secret firmen-jira" in res.note


async def test_same_origin_redirect_followed(jira_site, respx_mock):
    a = respx_mock.get("https://jira.example.com/a").respond(302, headers={"Location": "/b"})
    b = respx_mock.get("https://jira.example.com/b").respond(200, text="ok")
    res = await execute(jira_site, "GET", "/a")
    assert res.status == 200 and res.body == "ok"
    assert a.calls[0].request.headers["authorization"] == "Bearer pat-SECRET-123456"
    assert b.calls[0].request.headers["authorization"] == "Bearer pat-SECRET-123456"


async def test_redirect_chain_limited_to_max(jira_site, respx_mock):
    routes = [
        respx_mock.get(f"https://jira.example.com/r{i}").respond(
            302, headers={"Location": f"/r{i + 1}"}
        )
        for i in range(7)
    ]
    res = await execute(jira_site, "GET", "/r0")
    assert res.status == 302 and "too many redirects" in res.note
    assert [r.called for r in routes] == [True] * 6 + [False]


@pytest.mark.parametrize(
    ("method", "status"),
    [("POST", 302), ("POST", 307), ("POST", 308), ("DELETE", 301), ("POST", 303)],
)
async def test_redirect_not_followed_for_non_get(jira_site, respx_mock, method, status):
    first = respx_mock.route(method=method, url="https://jira.example.com/a").respond(
        status, headers={"Location": "/browse/X-1"}
    )
    other = respx_mock.route(url="https://jira.example.com/browse/X-1").respond(200)
    res = await execute(jira_site, method, "/a", body={"k": "v"})
    assert first.call_count == 1 and not other.called
    assert res.status == status
    assert res.headers["location"] == "/browse/X-1"
    assert "not followed" in res.note and "/browse/X-1" in res.note


async def test_redirect_note_redacts_secret_for_non_get(jira_site, respx_mock):
    respx_mock.post("https://jira.example.com/a").respond(
        302, headers={"Location": "/x?t=pat-SECRET-123456"}
    )
    res = await execute(jira_site, "POST", "/a", body={"k": "v"})
    assert "pat-SECRET-123456" not in res.note + str(res.headers)


async def test_redirect_outside_base_path_not_followed(respx_mock):
    site = Site(
        name="wiki",
        base_url="https://firma.example/confluence",
        auth="bearer",
        secret="wiki-SECRET-1",
    )
    respx_mock.get("https://firma.example/confluence/a").respond(
        302, headers={"Location": "/jira/x"}
    )
    other = respx_mock.get("https://firma.example/jira/x")
    res = await execute(site, "GET", "/a")
    assert not other.called
    assert res.status == 302 and "/jira/x" in res.note


async def test_redirect_with_dot_segments_not_followed(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/a").respond(302, headers={"Location": "/b/%2e%2e/c"})
    res = await execute(jira_site, "GET", "/a")
    assert res.status == 302 and respx_mock.calls.call_count == 1


async def test_secret_redacted_and_set_cookie_dropped(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(
        200,
        text="token=pat-SECRET-123456",
        headers={"Set-Cookie": "JSESSIONID=1", "X-Total": "3"},
    )
    res = await execute(jira_site, "GET", "/x")
    assert "pat-SECRET" not in res.body
    assert "set-cookie" not in {k.lower() for k in res.headers}
    assert res.headers["x-total"] == "3"


async def test_secret_in_forwarded_header_redacted(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(
        200, headers={"Link": "<https://jira.example.com/?t=pat-SECRET-123456>; rel=next"}
    )
    res = await execute(jira_site, "GET", "/x")
    assert "pat-SECRET" not in res.headers["link"]


async def test_401_hint(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(401)
    assert "web-vault set-secret firmen-jira" in (await execute(jira_site, "GET", "/x")).note


def test_response_cap_is_80k():
    assert MAX_BODY_CHARS == 80_000


async def test_403_hint(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(403)
    note = (await execute(jira_site, "GET", "/x")).note
    assert "rights" in note and "web-vault set-secret firmen-jira" in note


async def test_truncation(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(
        200, text="a" * (MAX_BODY_CHARS + 50_000), headers={"Content-Type": "text/plain"}
    )
    res = await execute(jira_site, "GET", "/x")
    assert len(res.body) == MAX_BODY_CHARS and res.truncated
    assert "pagina" in res.note.lower()


async def test_binary_returns_type_and_size_only(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(
        200, content=b"\x89PNG" + b"\x00" * 96, headers={"Content-Type": "image/png"}
    )
    res = await execute(jira_site, "GET", "/x")
    assert res.body == "" and not res.truncated
    assert "image/png" in res.note and "100" in res.note


async def test_network_error_has_no_secret(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").mock(
        side_effect=httpx.ConnectError("boom pat-SECRET-123456")
    )
    res = await execute(jira_site, "GET", "/x")
    assert res.status == 0 and "pat-SECRET" not in res.note
    assert "ConnectError" in res.note


async def test_json_body_sets_content_type(jira_site, respx_mock):
    r = respx_mock.post("https://jira.example.com/x").respond(200)
    await execute(jira_site, "POST", "/x", body={"a": 1})
    request = r.calls[0].request
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {"a": 1}


async def test_str_body_sent_unchanged(jira_site, respx_mock):
    r = respx_mock.post("https://jira.example.com/x").respond(200)
    await execute(
        jira_site, "POST", "/x", body="a=ü&b=2", headers={"Content-Type": "text/plain"}
    )
    request = r.calls[0].request
    assert request.content == "a=ü&b=2".encode()
    assert request.headers["content-type"] == "text/plain"


async def test_query_dict_and_given_client(jira_site, respx_mock):
    r = respx_mock.get("https://jira.example.com/s").respond(200)
    async with httpx.AsyncClient() as client:
        await execute(jira_site, "GET", "/s", query={"q": "a b"}, client=client)
        assert not client.is_closed
    assert r.calls[0].request.url.params["q"] == "a b"


def test_to_dict():
    res = WebResult(200, {"x-total": "1"}, "b", False, None)
    assert res.to_dict() == {
        "status": 200,
        "headers": {"x-total": "1"},
        "body": "b",
        "truncated": False,
        "note": None,
    }


async def test_client_with_follow_redirects_does_not_leak_credential(respx_mock):
    site = Site(
        name="gitlab",
        base_url="https://gitlab.example.com",
        auth="header",
        header_name="PRIVATE-TOKEN",
        secret="glpat-SECRET-999",
    )
    respx_mock.get("https://gitlab.example.com/x").respond(
        302, headers={"Location": "https://evil.example/x"}
    )
    evil = respx_mock.get("https://evil.example/x").respond(200)
    async with httpx.AsyncClient(follow_redirects=True) as client:
        res = await execute(site, "GET", "/x", client=client)
    assert not evil.called
    assert res.status == 302
