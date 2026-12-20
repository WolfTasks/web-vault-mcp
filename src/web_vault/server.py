"""MCP layer: list_sites, web_read and web_write for Claude Code.

No ``from __future__ import annotations`` here: the SDK evaluates the tools' type
hints, and ``Resolve(ask_user)`` names a closure that only exists at runtime.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import (
    AcceptedElicitation,
    Context,
    Elicit,
    ElicitationResult,
    MCPServer,
    Resolve,
)
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from web_vault.audit import write_audit
from web_vault.confirm import Decision, WriteRequest, confirm_write, format_summary, windows_dialog
from web_vault.http_exec import RequestRejected, _check_headers, execute, make_client
from web_vault.redact import redact, secret_variants
from web_vault.site import Site
from web_vault.store import SiteNotFound, SiteStore
from web_vault.urls import PathRejected, build_url, is_read_post_allowed

SERVER_NAME = "web-vault"
READ_METHODS = ("GET", "POST")
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")

Body = dict | list | str | None
Query = dict[str, str | list[str]] | None
Headers = dict[str, str] | None

_SITE_HELP = (
    "`site` is a configured site name from list_sites (never a URL); `path` is the API path "
    "below the site's base URL, starting with '/', e.g. Jira Data Center `/rest/api/2/...`, "
    "Jira Cloud `/rest/api/3/...`, Confluence `/rest/api/content/...`, GitLab `/api/v4/...`, "
    "GitHub (base URL https://api.github.com) `/repos/{owner}/{repo}/...`. "
    "Credentials are added by the server and never shown. Allowed request headers: Accept, "
    "Accept-Language, Content-Type, X-Atlassian-Token, X-GitHub-Api-Version."
)
LIST_SITES_DOC = (
    "List the configured websites: name, base URL, auth type, description, read_only and the "
    "paths that accept read-only POST. Use a name from here as `site` in web_read/web_write."
)
WEB_READ_DOC = (
    "Read from a configured website (GET; POST only for the site's read_post_paths, e.g. a "
    "search endpoint). Returns status, selected headers and the body (redacted, truncated to "
    "200000 characters). " + _SITE_HELP
)
WEB_WRITE_DOC = (
    "Change data on a configured website with POST, PUT, PATCH or DELETE. Every call asks the "
    "user to confirm (MCP elicitation or a Windows dialog); nothing is sent without "
    "confirmation, and read-only sites are refused. " + _SITE_HELP
)
INSTRUCTIONS = (
    "web-vault calls configured websites with stored credentials. Start with list_sites; "
    "use web_read for reads and web_write for changes (the user must confirm each write)."
)


class Approval(BaseModel):
    """Empty elicitation form: the user's accept/decline is the whole answer."""


@dataclass(frozen=True)
class _UseDialog:
    """Resolver outcome when the client cannot elicit: confirm with the dialog instead."""


@dataclass
class _PreparedWrite:
    site: Site
    method: str
    variants: list[str]
    request: WriteRequest


def _body_preview(body: Body) -> str:
    if body is None:
        return ""
    if isinstance(body, str):
        return body
    return json.dumps(body, ensure_ascii=False, indent=2)


def _fail(message: str, variants: list[str] | None = None) -> ToolError:
    return ToolError(redact(message, variants or []))


def create_server(
    store: SiteStore | None = None,
    *,
    dialog: Callable[[str], bool] = windows_dialog,
    audit_path: Path | None = None,
    elicitation: bool = True,
) -> MCPServer:
    """elicitation=False: writes are always confirmed with the dialog, never by the client.
    The container mode needs that: a process in the container can read the connection key
    and could answer its own elicitation."""
    sites = store if store is not None else SiteStore()
    server = MCPServer(SERVER_NAME, instructions=INSTRUCTIONS)

    def load(name: str) -> Site:
        try:
            return sites.get(name)
        except SiteNotFound as e:
            raise _fail(str(e)) from None

    def prepare_write(
        site_name: str, method: str, path: str, body: Body, query: Query, headers: Headers
    ) -> _PreparedWrite:
        """All checks that need no user: they run before anyone is asked to confirm."""
        site = load(site_name)
        variants = secret_variants(site)
        verb = method.upper()
        if verb not in WRITE_METHODS:
            raise _fail(f"method must be one of {', '.join(WRITE_METHODS)}; use web_read to read")
        if site.read_only:
            raise _fail(f"site {site.name!r} is read-only; nothing was sent")
        try:
            _check_headers(site, headers)
            url = build_url(site, path, query)
        except (PathRejected, RequestRejected) as e:
            raise _fail(str(e), variants) from None
        request = WriteRequest(
            site=site.name,
            method=verb,
            url=redact(str(url), variants),
            body_preview=redact(_body_preview(body), variants),
        )
        return _PreparedWrite(site, verb, variants, request)

    async def ask_user(
        ctx: Context,
        site: str,
        method: str,
        path: str,
        body: Body,
        query: Query,
        headers: Headers,
    ) -> Elicit[Approval] | _UseDialog:
        """Validate, then ask via elicitation when the client declared it, else defer to dialog."""
        prepared = prepare_write(site, method, path, body, query, headers)
        if not elicitation:
            return _UseDialog()
        caps = ctx.client_capabilities
        can_elicit = caps.elicitation if caps is not None else None
        if can_elicit is None or (can_elicit.form is None and can_elicit.url is not None):
            return _UseDialog()
        return Elicit(format_summary(prepared.request), Approval)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True), description=LIST_SITES_DOC)
    def list_sites() -> list[dict]:
        return [sites.get(name).public_view() for name in sites.names()]

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True), description=WEB_READ_DOC)
    async def web_read(
        site: str,
        path: str,
        method: str = "GET",
        query: Query = None,
        headers: Headers = None,
        body: Body = None,
    ) -> dict:
        target = load(site)
        variants = secret_variants(target)
        verb = method.upper()
        if verb not in READ_METHODS:
            raise _fail("web_read accepts only GET or POST; use web_write to change data")
        if verb == "GET" and body is not None:
            raise _fail("a body is only allowed with POST")
        if verb == "POST" and not is_read_post_allowed(target, path):
            raise _fail(
                f"POST via web_read is only allowed on {list(target.read_post_paths)}; "
                "use web_write for other POST requests",
                variants,
            )
        return await _send(target, verb, path, query, headers, body, variants)

    @server.tool(annotations=ToolAnnotations(destructiveHint=True), description=WEB_WRITE_DOC)
    async def web_write(
        approval: Annotated[ElicitationResult[Approval], Resolve(ask_user)],
        site: str,
        method: str,
        path: str,
        body: Body = None,
        query: Query = None,
        headers: Headers = None,
    ) -> dict:
        prepared = prepare_write(site, method, path, body, query, headers)
        decision = await _decide(prepared.request, approval, dialog)
        logged_path = redact(path, prepared.variants)
        if decision != "confirmed":
            write_audit(
                site, prepared.method, logged_path, decision, None, path_override=audit_path
            )
            if decision == "unavailable":
                raise _fail("no confirmation was possible; the request was not sent")
            raise _fail(f"write {decision} by the user; the request was not sent")
        status: int | None = None
        try:
            result = await _send(
                prepared.site, prepared.method, path, query, headers, body, prepared.variants
            )
            status = result["status"] or None
            return result
        finally:
            write_audit(
                site, prepared.method, logged_path, decision, status, path_override=audit_path
            )

    return server


async def _decide(request: WriteRequest, approval: Any, dialog: Callable[[str], bool]) -> Decision:
    if isinstance(approval, AcceptedElicitation) and isinstance(approval.data, _UseDialog):
        return await confirm_write(request, elicit=None, dialog=dialog)
    action = approval.action

    async def answered(_summary: str) -> str:
        return action

    return await confirm_write(request, elicit=answered, dialog=None)


async def _send(
    site: Site,
    method: str,
    path: str,
    query: Query,
    headers: Headers,
    body: Body,
    variants: list[str],
) -> dict:
    try:
        async with make_client(site) as client:
            result = await execute(
                site, method, path, query=query, headers=headers, body=body, client=client
            )
    except (PathRejected, RequestRejected) as e:
        raise _fail(str(e), variants) from None
    except Exception as e:
        # Never pass exception text on: it could carry request details.
        raise _fail(f"request failed ({type(e).__name__})") from None
    return result.to_dict()


def run() -> None:
    """Start the server over stdio (entry point for Claude Code)."""
    create_server().run()
