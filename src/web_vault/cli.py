"""`web-vault` command line: manage sites and tokens (entered hidden, never printed)."""

from __future__ import annotations

import argparse
import getpass
import sys
from dataclasses import replace

from web_vault.forms import PRESETS, FormError, check_secret, connection_test
from web_vault.i18n import site_error_text, t
from web_vault.site import Site, SiteError
from web_vault.store import SiteNotFound, SiteStore


class CliError(Exception):
    """User-facing error (translated message that never contains a secret)."""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="web-vault", description="Zugangsdaten für web-vault-mcp verwalten")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Seite hinzufügen (Token wird verdeckt abgefragt)")
    add.add_argument("name")
    add.add_argument("--url", required=True)
    add.add_argument("--auth", required=True, choices=["bearer", "basic", "header"])
    add.add_argument("--user")
    add.add_argument("--header-name")
    add.add_argument("--description", default="")
    add.add_argument("--read-only", action="store_true")
    add.add_argument("--read-post-path", action="append", default=[], dest="read_post_paths")
    add.add_argument("--ca-file")
    add.add_argument("--proxy")
    add.add_argument("--preset", choices=sorted(PRESETS))

    for cmd, text in (
        ("set-secret", "Token einer Seite ersetzen"),
        ("remove", "Seite entfernen"),
        ("test", "Verbindung testen (GET /, nur Statuscode)"),
    ):
        sub.add_parser(cmd, help=text).add_argument("name")
    sub.add_parser("list", help="Seiten auflisten (ohne Token)")
    sub.add_parser("serve", help="MCP-Server über stdio starten")
    sub.add_parser("gui", help="Verwaltungsfenster öffnen")
    container = sub.add_parser("container", help="Container-Dienst: run (Standard), stop, status")
    container.add_argument("action", nargs="?", choices=["run", "stop", "status"], default="run")
    purge = sub.add_parser("purge", help="Alle Seiten und Token löschen")
    purge.add_argument("--yes", action="store_true", help="ohne Rückfrage")
    return parser


def _ask_secret(getpass_fn, prompt: str) -> str:
    secret = getpass_fn(prompt)
    try:
        check_secret(secret)
    except FormError as e:
        raise CliError(e.text) from None
    return secret


def _cmd_add(args, store: SiteStore, getpass_fn) -> int:
    if args.name in store.names():
        raise CliError(t("cli.exists", name=args.name))
    paths = tuple(args.read_post_paths) or (PRESETS[args.preset].read_post_paths if args.preset else ())
    secret = _ask_secret(getpass_fn, t("cli.prompt_secret", name=args.name))
    try:
        site = Site(
            name=args.name,
            base_url=args.url,
            auth=args.auth,
            secret=secret,
            description=args.description,
            read_only=args.read_only,
            read_post_paths=paths,
            username=args.user,
            header_name=args.header_name,
            ca_file=args.ca_file,
            proxy=args.proxy,
        )
    except SiteError as e:
        raise CliError(t("cli.invalid_site", error=site_error_text(e))) from None
    store.put(site)
    print(t("cli.saved", name=site.name))
    return 0


def _cmd_set_secret(args, store: SiteStore, getpass_fn) -> int:
    site = store.get(args.name)
    secret = _ask_secret(getpass_fn, t("cli.prompt_new_secret", name=args.name))
    store.put(replace(site, secret=secret))
    print(t("cli.secret_replaced", name=args.name))
    return 0


def _cmd_remove(args, store: SiteStore) -> int:
    store.remove(args.name)
    print(t("cli.removed", name=args.name))
    return 0


def _cmd_list(store: SiteStore) -> int:
    names = store.names()
    if not names:
        print(t("cli.no_sites"))
        return 0
    for name in names:
        v = store.get(name).public_view()
        read_only = t("cli.yes") if v["read_only"] else t("cli.no")
        line = t("cli.list_line", name=v["name"], url=v["base_url"], auth=v["auth"], read_only=read_only)
        if v["description"]:
            line += f"  {v['description']}"
        print(line)
    return 0


def _cmd_test(args, store: SiteStore) -> int:
    ok, text = connection_test(store, args.name)
    print(text)
    return 0 if ok else 1


def _cmd_purge(args, store: SiteStore, input_fn) -> int:
    if not args.yes:
        answer = input_fn(t("cli.purge_prompt", count=len(store.names()))).strip().lower()
        if answer not in ("j", "ja", "y", "yes"):
            print(t("cli.purge_cancelled"))
            return 1
    print(t("cli.purged", count=store.purge()))
    return 0


def _cmd_gui() -> int:
    from web_vault import gui

    gui.run_gui()
    return 0


def _cmd_serve() -> int:
    from web_vault import server

    server.run()
    return 0


def _cmd_container(action: str) -> int:
    from web_vault.container import service

    if action == "status":
        state = service.status()
        if state is None:
            print(t("cli.container.not_running"))
            reason = service.read_last_error()
            if reason:
                from web_vault.container.setup import state_text

                print(t("cli.container.last_error", reason=state_text(reason)))
            return 1
        print(t("cli.container.status", pid=state.pid, tunnel=state.tunnel, port=state.port))
        if state.detail:
            print(t("cli.container.detail", detail=state.detail))
        return 0
    if action == "stop":
        if service.stop_service():
            print(t("cli.container.stopped"))
            return 0
        print(t("cli.container.not_running"))
        return 1
    code = service.run_service()
    messages = {1: "cli.container.failed", 2: "cli.container.no_config", 3: "cli.container.port_busy"}
    if code in messages:
        print(t(messages[code]), file=sys.stderr)
    return code


def main(
    argv: list[str] | None = None,
    *,
    store: SiteStore | None = None,
    getpass_fn=getpass.getpass,
    input_fn=input,
) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "serve":
        return _cmd_serve()
    if args.command == "gui":
        return _cmd_gui()
    if args.command == "container":
        return _cmd_container(args.action)
    store = store if store is not None else SiteStore()
    try:
        match args.command:
            case "add":
                return _cmd_add(args, store, getpass_fn)
            case "set-secret":
                return _cmd_set_secret(args, store, getpass_fn)
            case "remove":
                return _cmd_remove(args, store)
            case "list":
                return _cmd_list(store)
            case "purge":
                return _cmd_purge(args, store, input_fn)
            case _:
                return _cmd_test(args, store)
    except SiteNotFound as e:
        available = ", ".join(e.available) or t("cli.none")
        print(t("cli.unknown", name=e.name, available=available), file=sys.stderr)
        return 1
    except CliError as e:
        print(t("cli.error", error=e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
