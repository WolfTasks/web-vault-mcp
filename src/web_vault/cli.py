"""`web-vault` command line: manage sites and tokens (entered hidden, never printed)."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from dataclasses import replace

from web_vault.http_exec import execute
from web_vault.site import Site, SiteError
from web_vault.store import SiteNotFound, SiteStore

MIN_SECRET_LENGTH = 8

PRESETS: dict[str, tuple[str, ...]] = {
    "jira-dc": ("/rest/api/2/search",),
    "jira-cloud": ("/rest/api/3/search/jql",),
    "confluence": (),
    "github": (),  # GraphQL bewusst nicht
    "gitlab": (),
    "wrike": (),
}


class CliError(Exception):
    """User-facing error (message is German and never contains a secret)."""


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
    return parser


def _ask_secret(getpass_fn, prompt: str) -> str:
    secret = getpass_fn(prompt)
    if secret != secret.strip():
        raise CliError("Das Token beginnt oder endet mit Leerzeichen/Zeilenumbruch (Einfüge-Fehler?).")
    if "\n" in secret or "\r" in secret:
        raise CliError("Das Token enthält einen Zeilenumbruch (Einfüge-Fehler?).")
    if len(secret) < MIN_SECRET_LENGTH:
        raise CliError(f"Das Token ist zu kurz (mindestens {MIN_SECRET_LENGTH} Zeichen).")
    return secret


def _cmd_add(args, store: SiteStore, getpass_fn) -> int:
    if args.name in store.names():
        raise CliError(f"Die Seite '{args.name}' existiert bereits; zum Ändern des Tokens: web-vault set-secret {args.name}")
    paths = tuple(args.read_post_paths) or PRESETS.get(args.preset, ())
    secret = _ask_secret(getpass_fn, f"Token für '{args.name}' (Eingabe verdeckt): ")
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
        raise CliError(f"Ungültige Seitenkonfiguration: {e}") from None
    store.put(site)
    print(f"Seite '{site.name}' gespeichert.")
    return 0


def _cmd_set_secret(args, store: SiteStore, getpass_fn) -> int:
    site = store.get(args.name)
    secret = _ask_secret(getpass_fn, f"Neues Token für '{args.name}' (Eingabe verdeckt): ")
    store.put(replace(site, secret=secret))
    print(f"Token für '{args.name}' ersetzt.")
    return 0


def _cmd_remove(args, store: SiteStore) -> int:
    store.remove(args.name)
    print(f"Seite '{args.name}' entfernt.")
    return 0


def _cmd_list(store: SiteStore) -> int:
    names = store.names()
    if not names:
        print("Keine Seiten konfiguriert.")
        return 0
    for name in names:
        v = store.get(name).public_view()
        line = f"{v['name']}  {v['base_url']}  auth={v['auth']}  read_only={'ja' if v['read_only'] else 'nein'}"
        if v["description"]:
            line += f"  {v['description']}"
        print(line)
    return 0


def _cmd_test(args, store: SiteStore) -> int:
    result = asyncio.run(execute(store.get(args.name), "GET", "/"))
    print(f"Status: {result.status}")
    if result.note:
        print(f"Hinweis: {result.note}")
    return 0 if 200 <= result.status < 400 else 1


def _cmd_serve() -> int:
    from web_vault import server

    server.run()
    return 0


def main(
    argv: list[str] | None = None,
    *,
    store: SiteStore | None = None,
    getpass_fn=getpass.getpass,
) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "serve":
        return _cmd_serve()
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
            case _:
                return _cmd_test(args, store)
    except SiteNotFound as e:
        available = ", ".join(e.available) or "(keine)"
        print(f"Unbekannte Seite '{e.name}'. Verfügbar: {available}", file=sys.stderr)
        return 1
    except CliError as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
