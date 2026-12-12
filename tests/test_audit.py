import json

from web_vault import audit
from web_vault.audit import audit_log_path, write_audit


def test_audit_line_has_no_body(tmp_path):
    p = tmp_path / "audit.log"
    write_audit("j", "POST", "/rest/api/2/issue", "confirmed", 201, path_override=p)
    rec = json.loads(p.read_text(encoding="utf-8").strip())
    assert rec["decision"] == "confirmed" and rec["status"] == 201 and "body" not in rec
    assert set(rec) == {"time", "site", "method", "path", "decision", "status"}
    assert rec["time"].endswith("+00:00")


def test_audit_appends_and_creates_parent(tmp_path):
    p = tmp_path / "sub" / "audit.log"
    write_audit("j", "PUT", "/ä", "declined", None, path_override=p)
    write_audit("j", "PUT", "/b", "unavailable", None, path_override=p)
    lines = p.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["path"] == "/ä" and "ä" in lines[0]
    assert json.loads(lines[0])["status"] is None


def test_audit_failure_does_not_raise(tmp_path, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    write_audit("j", "POST", "/x", "confirmed", 200, path_override=blocker / "audit.log")
    assert "audit" in capsys.readouterr().err.lower()


def test_audit_log_path_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert audit_log_path() == tmp_path / "web-vault-mcp" / "audit.log"
    assert audit.audit_log_path().name == "audit.log"
