"""Append-only audit log: one JSON line per write attempt, never a body."""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from web_vault.confirm import Decision


def audit_log_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "web-vault-mcp" / "audit.log"


def write_audit(
    site: str,
    method: str,
    path: str,
    decision: Decision,
    status: int | None,
    *,
    path_override: Path | None = None,
) -> None:
    record = {
        "time": datetime.now(UTC).isoformat(),
        "site": site,
        "method": method,
        "path": path,
        "decision": decision,
        "status": status,
    }
    target = path_override or audit_log_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"web-vault: audit log write failed: {e.__class__.__name__}", file=sys.stderr)
