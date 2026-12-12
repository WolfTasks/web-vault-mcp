"""Smoke test: start `web-vault serve` over stdio and check the three tools.

Uses a throwaway keyring (null backend), so the real Credential Manager is never read.
Usage: .venv/Scripts/python scripts/smoke_stdio.py [COMMAND ARGS...]
Without arguments it starts the venv's `web-vault.exe serve`; e.g. for the bundled build:
  .venv/Scripts/python scripts/smoke_stdio.py build/app/python/python.exe -m web_vault serve
"""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

EXPECTED = {"list_sites", "web_read", "web_write"}
EXE = Path(__file__).resolve().parent.parent / ".venv" / "Scripts" / "web-vault.exe"


async def main() -> int:
    env = dict(os.environ, PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    command, *args = sys.argv[1:] or [str(EXE), "serve"]
    params = StdioServerParameters(command=command, args=args, env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print(f"server: {init.server_info.name}")
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            print(f"tools: {sorted(names)}")
            if names != EXPECTED:
                print(f"FAIL: expected {sorted(EXPECTED)}", file=sys.stderr)
                return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
