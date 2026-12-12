"""Explicit confirmation before any write request (fail closed)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

Decision = Literal["confirmed", "declined", "cancelled", "unavailable"]

MAX_PREVIEW = 2000

MB_YESNO = 0x4
MB_ICONWARNING = 0x30
MB_DEFBUTTON2 = 0x100
MB_SYSTEMMODAL = 0x1000
MB_TOPMOST = 0x40000
IDYES = 6
DIALOG_TITLE = "web-vault: Schreiben bestätigen?"

_ELICIT_DECISIONS: dict[str, Decision] = {
    "accept": "confirmed",
    "decline": "declined",
    "cancel": "cancelled",
}


@dataclass
class WriteRequest:
    site: str
    method: str
    url: str
    body_preview: str


def format_summary(req: WriteRequest) -> str:
    body = req.body_preview
    if len(body) > MAX_PREVIEW:
        body = f"{body[:MAX_PREVIEW]}… ({len(req.body_preview)} Zeichen insgesamt)"
    return f"Seite: {req.site}\nMethode: {req.method}\nURL: {req.url}\n\n{body}"


def _message_box() -> Callable[..., int]:
    import ctypes

    return ctypes.windll.user32.MessageBoxW  # type: ignore[attr-defined]


def windows_dialog(summary: str) -> bool:
    if sys.platform != "win32":
        raise RuntimeError("confirmation dialog is only available on Windows")
    flags = MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 | MB_TOPMOST | MB_SYSTEMMODAL
    result = _message_box()(None, summary, DIALOG_TITLE, flags)
    if result == 0:
        raise RuntimeError("confirmation dialog could not be shown")
    return result == IDYES


async def confirm_write(
    req: WriteRequest,
    *,
    elicit: Callable[[str], Awaitable[str]] | None,
    dialog: Callable[[str], bool] | None,
) -> Decision:
    summary = format_summary(req)
    try:
        if elicit is not None:
            return _ELICIT_DECISIONS.get(await elicit(summary), "unavailable")
        if dialog is not None:
            return "confirmed" if await asyncio.to_thread(dialog, summary) else "declined"
    except Exception:
        return "unavailable"
    return "unavailable"
