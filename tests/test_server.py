import json

import mcp.types as types
import pytest
from mcp import Client

from web_vault.server import create_server
from web_vault.site import Site
from web_vault.store import SiteStore

JIRA = "https://jira.example.com"
SECRET = "pat-SECRET-123456"
NO_EXTRA_ROUTES = pytest.mark.respx(assert_all_called=False)
# "legacy" = 2025-11-25 handshake (elicitation as a server-to-client request),
# "auto" = 2026-07-28 in-process (elicitation via InputRequiredResult rounds).
MODES = pytest.mark.parametrize("mode", ["legacy", "auto"])


class FakeDialog:
    def __init__(self, answer: bool):
        self.answer = answer
        self.summaries: list[str] = []

    def __call__(self, summary: str) -> bool:
        self.summaries.append(summary)
        return self.answer


class FakeElicitation:
    def __init__(self, action: str):
        self.action = action
        self.messages: list[str] = []

    async def __call__(self, context, params):
        self.messages.append(params.message)
        content = {} if self.action == "accept" else None
        return types.ElicitResult(action=self.action, content=content)


@pytest.fixture
def store(fake_keyring, jira_site, cloud_site):
    s = SiteStore(fake_keyring)
    s.put(jira_site)
    s.put(cloud_site)
    s.put(
        Site(
            name="ro-jira",
            base_url="https://ro.example.com",
            auth="bearer",
            secret="ro-SECRET-777",
            read_only=True,
        )
    )
    s.put(
        Site(
            name="search-jira",
            base_url=JIRA,
            auth="bearer",
            secret=SECRET,
            read_post_paths=("/rest/api/2/search",),
        )
    )
    return s


@pytest.fixture
def audit_path(tmp_path):
    return tmp_path / "audit.log"


def make_server(store, audit_path, dialog=None):
    return create_server(store, dialog=dialog or FakeDialog(False), audit_path=audit_path)


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, types.TextContent))


def audit_records(audit_path) -> list[dict]:
    if not audit_path.exists():
        return []
    return [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]


async def test_tools_listed_without_context_parameter(store, audit_path):
    async with Client(make_server(store, audit_path)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {"list_sites", "web_read", "web_write"}
    write_props = tools["web_write"].input_schema["properties"]
    assert set(write_props) == {"site", "method", "path", "body", "query", "headers"}
    read_props = tools["web_read"].input_schema["properties"]
    assert set(read_props) == {"site", "path", "method", "query", "headers", "body"}
    assert "list_sites" in tools["web_read"].description
    assert "/rest/api/2" in tools["web_read"].description
    assert "confirm" in tools["web_write"].description.lower()


async def test_list_sites_has_no_secrets(store, audit_path):
    async with Client(make_server(store, audit_path)) as client:
        result = await client.call_tool("list_sites", {})
    text = text_of(result)
    assert not result.is_error
    assert "SECRET" not in text and "SECRET" not in json.dumps(result.structured_content)
    assert "firmen-jira" in text and "kunde-cloud" in text and "jira.example.com" in text


@NO_EXTRA_ROUTES
async def test_unknown_site_names_available(store, audit_path, respx_mock):
    async with Client(make_server(store, audit_path)) as client:
        result = await client.call_tool("web_read", {"site": "firmen-jria", "path": "/x"})
    assert result.is_error
    assert "firmen-jira" in text_of(result) and "kunde-cloud" in text_of(result)
    assert respx_mock.calls.call_count == 0


async def test_read_get_ok(store, audit_path, respx_mock):
    route = respx_mock.get(f"{JIRA}/rest/api/2/myself", params={"expand": "groups"}).respond(
        json={"name": "w", "echo": SECRET}
    )
    async with Client(make_server(store, audit_path)) as client:
        result = await client.call_tool(
            "web_read",
            {"site": "firmen-jira", "path": "/rest/api/2/myself", "query": {"expand": "groups"}},
        )
    assert not result.is_error, text_of(result)
    assert route.calls[0].request.headers["authorization"] == f"Bearer {SECRET}"
    data = json.loads(text_of(result))
    assert data["status"] == 200 and '"name"' in data["body"]
    assert SECRET not in text_of(result)
    assert audit_records(audit_path) == []


@NO_EXTRA_ROUTES
async def test_read_post_only_on_allowed_paths(store, audit_path, respx_mock):
    search = respx_mock.post(f"{JIRA}/rest/api/2/search").respond(json={"issues": []})
    issue = respx_mock.post(f"{JIRA}/rest/api/2/issue").respond(201)
    async with Client(make_server(store, audit_path)) as client:
        ok = await client.call_tool(
            "web_read",
            {
                "site": "search-jira",
                "path": "/rest/api/2/search",
                "method": "POST",
                "body": {"jql": "project = X"},
            },
        )
        denied = await client.call_tool(
            "web_read",
            {"site": "search-jira", "path": "/rest/api/2/issue", "method": "POST", "body": {}},
        )
    assert not ok.is_error, text_of(ok)
    assert json.loads(search.calls[0].request.content) == {"jql": "project = X"}
    assert denied.is_error and "web_write" in text_of(denied)
    assert not issue.called


@NO_EXTRA_ROUTES
@pytest.mark.parametrize("method", ["PUT", "DELETE", "HEAD"])
async def test_read_rejects_other_methods(store, audit_path, respx_mock, method):
    async with Client(make_server(store, audit_path)) as client:
        result = await client.call_tool(
            "web_read", {"site": "firmen-jira", "path": "/x", "method": method}
        )
    assert result.is_error
    assert respx_mock.calls.call_count == 0


@NO_EXTRA_ROUTES
async def test_read_rejects_path_escape_and_blocked_header(store, audit_path, respx_mock):
    async with Client(make_server(store, audit_path)) as client:
        escape = await client.call_tool("web_read", {"site": "firmen-jira", "path": "//evil.com/x"})
        header = await client.call_tool(
            "web_read",
            {"site": "firmen-jira", "path": "/x", "headers": {"Authorization": "Bearer other"}},
        )
    assert escape.is_error and header.is_error
    assert "Authorization" in text_of(header)
    assert respx_mock.calls.call_count == 0


@NO_EXTRA_ROUTES
async def test_write_rejected_on_read_only_site(store, audit_path, respx_mock):
    dialog = FakeDialog(True)
    elicit = FakeElicitation("accept")
    async with Client(make_server(store, audit_path, dialog), elicitation_callback=elicit) as c:
        result = await c.call_tool(
            "web_write", {"site": "ro-jira", "method": "POST", "path": "/x", "body": {"a": 1}}
        )
    assert result.is_error and "read-only" in text_of(result)
    assert respx_mock.calls.call_count == 0
    assert dialog.summaries == [] and elicit.messages == []
    assert audit_records(audit_path) == []


@NO_EXTRA_ROUTES
@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS", "TRACE"])
async def test_write_rejects_get_method(store, audit_path, respx_mock, method):
    dialog = FakeDialog(True)
    async with Client(make_server(store, audit_path, dialog)) as client:
        result = await client.call_tool(
            "web_write", {"site": "firmen-jira", "method": method, "path": "/x"}
        )
    assert result.is_error and "POST" in text_of(result)
    assert respx_mock.calls.call_count == 0 and dialog.summaries == []


@NO_EXTRA_ROUTES
async def test_write_rejects_bad_path_and_header_before_confirmation(store, audit_path, respx_mock):
    dialog = FakeDialog(True)
    async with Client(make_server(store, audit_path, dialog)) as client:
        escape = await client.call_tool(
            "web_write", {"site": "firmen-jira", "method": "POST", "path": "/a/../../x"}
        )
        header = await client.call_tool(
            "web_write",
            {"site": "firmen-jira", "method": "POST", "path": "/x", "headers": {"Cookie": "a=b"}},
        )
    assert escape.is_error and header.is_error
    assert respx_mock.calls.call_count == 0 and dialog.summaries == []


@MODES
async def test_write_confirmed_via_elicitation(store, audit_path, respx_mock, mode):
    route = respx_mock.put(f"{JIRA}/rest/api/2/issue/X-1").respond(204)
    dialog = FakeDialog(False)
    elicit = FakeElicitation("accept")
    server = make_server(store, audit_path, dialog)
    async with Client(server, mode=mode, elicitation_callback=elicit) as client:
        result = await client.call_tool(
            "web_write",
            {
                "site": "firmen-jira",
                "method": "put",
                "path": "/rest/api/2/issue/X-1",
                "body": {"fields": {"summary": "neu"}},
            },
        )
    assert not result.is_error, text_of(result)
    assert route.call_count == 1
    assert json.loads(route.calls[0].request.content) == {"fields": {"summary": "neu"}}
    assert json.loads(text_of(result))["status"] == 204
    assert len(elicit.messages) == 1 and dialog.summaries == []
    message = elicit.messages[0]
    assert "firmen-jira" in message and "PUT" in message
    assert f"{JIRA}/rest/api/2/issue/X-1" in message and "neu" in message
    [record] = audit_records(audit_path)
    assert record["site"] == "firmen-jira" and record["method"] == "PUT"
    assert record["path"] == "/rest/api/2/issue/X-1"
    assert record["decision"] == "confirmed" and record["status"] == 204


@MODES
@NO_EXTRA_ROUTES
@pytest.mark.parametrize(
    ("action", "decision"), [("decline", "declined"), ("cancel", "cancelled")]
)
async def test_write_declined_sends_nothing(store, audit_path, respx_mock, mode, action, decision):
    route = respx_mock.post(f"{JIRA}/rest/api/2/issue").respond(201)
    dialog = FakeDialog(True)
    elicit = FakeElicitation(action)
    server = make_server(store, audit_path, dialog)
    async with Client(server, mode=mode, elicitation_callback=elicit) as client:
        result = await client.call_tool(
            "web_write",
            {"site": "firmen-jira", "method": "POST", "path": "/rest/api/2/issue", "body": {}},
        )
    assert result.is_error and decision in text_of(result) and "not sent" in text_of(result)
    assert not route.called and dialog.summaries == []
    [record] = audit_records(audit_path)
    assert record["decision"] == decision and record["status"] is None


@MODES
@pytest.mark.parametrize("answer", [True, False])
async def test_write_falls_back_to_dialog(store, audit_path, respx_mock, mode, answer):
    route = respx_mock.delete(f"{JIRA}/rest/api/2/issue/X-1").respond(204)
    dialog = FakeDialog(answer)
    async with Client(make_server(store, audit_path, dialog), mode=mode) as client:
        result = await client.call_tool(
            "web_write", {"site": "firmen-jira", "method": "DELETE", "path": "/rest/api/2/issue/X-1"}
        )
    assert len(dialog.summaries) == 1 and "DELETE" in dialog.summaries[0]
    assert route.called is answer
    assert result.is_error is not answer
    [record] = audit_records(audit_path)
    assert record["decision"] == ("confirmed" if answer else "declined")
    assert record["status"] == (204 if answer else None)


@NO_EXTRA_ROUTES
async def test_write_summary_is_redacted(store, audit_path, respx_mock):
    route = respx_mock.post(f"{JIRA}/rest/api/2/issue").respond(201)
    elicit = FakeElicitation("decline")
    server = make_server(store, audit_path)
    async with Client(server, elicitation_callback=elicit) as client:
        result = await client.call_tool(
            "web_write",
            {
                "site": "firmen-jira",
                "method": "POST",
                "path": f"/rest/api/2/issue?token={SECRET}",
                "body": {"description": f"leaked {SECRET}"},
            },
        )
    [message] = elicit.messages
    assert SECRET not in message and "[REDACTED]" in message and "leaked" in message
    assert SECRET not in text_of(result) and not route.called
    assert SECRET not in audit_path.read_text(encoding="utf-8")


async def test_write_dialog_summary_is_redacted(store, audit_path, respx_mock):
    respx_mock.post(f"{JIRA}/x").respond(201)
    dialog = FakeDialog(True)
    async with Client(make_server(store, audit_path, dialog)) as client:
        result = await client.call_tool(
            "web_write", {"site": "firmen-jira", "method": "POST", "path": "/x", "body": SECRET}
        )
    assert not result.is_error, text_of(result)
    assert SECRET not in dialog.summaries[0] and "[REDACTED]" in dialog.summaries[0]


@MODES
@NO_EXTRA_ROUTES
@pytest.mark.parametrize(("answer", "calls"), [(False, 0), (True, 1)])
async def test_without_elicitation_dialog_decides_even_if_client_can_elicit(
    store, audit_path, respx_mock, mode, answer, calls
):
    """Container mode: a client in the container could approve its own elicitation, so the
    Windows dialog decides even when the client declares elicitation."""
    route = respx_mock.post(f"{JIRA}/rest/api/2/issue").respond(201)
    dialog = FakeDialog(answer)
    elicit = FakeElicitation("accept")
    server = create_server(store, dialog=dialog, audit_path=audit_path, elicitation=False)
    async with Client(server, mode=mode, elicitation_callback=elicit) as client:
        result = await client.call_tool(
            "web_write",
            {"site": "firmen-jira", "method": "POST", "path": "/rest/api/2/issue", "body": {}},
        )
    assert elicit.messages == []
    assert len(dialog.summaries) == 1
    assert route.call_count == calls
    assert result.is_error is (not answer)
