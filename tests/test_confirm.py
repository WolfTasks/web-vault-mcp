import sys
import threading

import pytest

from web_vault import confirm
from web_vault.confirm import WriteRequest, confirm_write, format_summary, windows_dialog

REQ = WriteRequest("j", "POST", "https://j.example/x", "{}")


def fake(answer):
    async def elicit(summary):
        return answer

    return elicit


def raising():
    async def elicit(summary):
        raise RuntimeError("boom")

    return elicit


async def test_elicit_accept_confirms():
    assert await confirm_write(REQ, elicit=fake("accept"), dialog=None) == "confirmed"


@pytest.mark.parametrize("answer,expected", [("decline", "declined"), ("cancel", "cancelled")])
async def test_elicit_other_answers(answer, expected):
    assert await confirm_write(REQ, elicit=fake(answer), dialog=lambda s: True) == expected


async def test_unknown_elicit_answer_is_unavailable_without_dialog_fallback():
    calls = []
    result = await confirm_write(REQ, elicit=fake("???"), dialog=lambda s: calls.append(s) or True)
    assert result == "unavailable"
    assert calls == []


async def test_dialog_used_when_no_elicit_and_runs_off_loop():
    seen = {}

    def dialog(s):
        seen["thread"] = threading.current_thread() is not threading.main_thread()
        return True

    assert await confirm_write(REQ, elicit=None, dialog=dialog) == "confirmed"
    assert seen["thread"]


async def test_dialog_no_declines():
    assert await confirm_write(REQ, elicit=None, dialog=lambda s: False) == "declined"


async def test_nothing_available_or_errors_fail_closed():
    assert await confirm_write(REQ, elicit=None, dialog=None) == "unavailable"
    assert await confirm_write(REQ, elicit=raising(), dialog=None) == "unavailable"


async def test_dialog_exception_fails_closed():
    def dialog(s):
        raise OSError("x")

    assert await confirm_write(REQ, elicit=None, dialog=dialog) == "unavailable"


def test_summary_truncates_body():
    s = format_summary(WriteRequest("j", "POST", "https://j.example/x", "a" * 5000))
    assert "POST" in s and "https://j.example/x" in s and "5000" in s and len(s) < 2500


def test_summary_short_body_intact():
    s = format_summary(REQ)
    assert "j" in s and "{}" in s and "Zeichen insgesamt" not in s


class FakeMessageBox:
    def __init__(self, result):
        self.result = result
        self.args = None

    def __call__(self, *args):
        self.args = args
        return self.result


def test_windows_dialog_flags_and_result(monkeypatch):
    box = FakeMessageBox(6)
    monkeypatch.setattr(confirm, "_message_box", lambda: box)
    monkeypatch.setattr(sys, "platform", "win32")
    assert windows_dialog("zusammenfassung") is True
    hwnd, text, title, flags = box.args
    assert hwnd is None and text == "zusammenfassung"
    assert title == "web-vault: Schreiben bestätigen?"
    assert flags == 0x4 | 0x30 | 0x100 | 0x40000 | 0x1000


def test_windows_dialog_no_is_false(monkeypatch):
    monkeypatch.setattr(confirm, "_message_box", lambda: FakeMessageBox(7))
    monkeypatch.setattr(sys, "platform", "win32")
    assert windows_dialog("x") is False


def test_windows_dialog_non_windows_raises(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(RuntimeError):
        windows_dialog("x")


def test_windows_dialog_zero_result_raises(monkeypatch):
    monkeypatch.setattr(confirm, "_message_box", lambda: FakeMessageBox(0))
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(RuntimeError):
        windows_dialog("x")


async def test_undisplayable_dialog_maps_to_unavailable(monkeypatch):
    monkeypatch.setattr(confirm, "_message_box", lambda: FakeMessageBox(0))
    monkeypatch.setattr(sys, "platform", "win32")
    assert await confirm_write(REQ, elicit=None, dialog=windows_dialog) == "unavailable"
