import subprocess

from web_vault.container.wsl import Result, Wsl


class Stub:
    def __init__(self, stdout=b"", code=0, stderr=b"", exc=None):
        self.calls = []
        self._r = (stdout, code, stderr)
        self._exc = exc

    def __call__(self, args, **kw):
        self.calls.append((args, kw))
        if self._exc:
            raise self._exc
        out, code, err = self._r
        return subprocess.CompletedProcess(args, code, out, err)


def test_distros_utf16():
    stub = Stub("Ubuntu\r\nDebian\r\n".encode("utf-16-le"))
    assert Wsl(runner=stub).distros() == ["Ubuntu", "Debian"]
    stub = Stub(b"U\0b\0u\0n\0t\0u\0\r\0\n\0")
    assert Wsl(runner=stub).distros() == ["Ubuntu"]
    assert stub.calls[0][0] == ["wsl.exe", "-l", "-q"]


def test_running_empty():
    stub = Stub(b"", code=1)
    assert Wsl(runner=stub).running() == []
    assert stub.calls[0][0] == ["wsl.exe", "-l", "--running", "-q"]


def test_sh_passes_stdin_not_argv():
    stub = Stub("grüße".encode(), 0, b"")
    res = Wsl(runner=stub).sh("Ubuntu", "cat > f", stdin="SECRET")
    args, kw = stub.calls[0]
    assert args == ["wsl.exe", "-d", "Ubuntu", "--exec", "sh", "-c", "cat > f"]
    assert "SECRET" not in " ".join(args)
    assert kw["input"] == b"SECRET"
    assert res == Result(0, "grüße", "") and res.ok


def test_timeout_gives_result_code_124():
    stub = Stub(exc=subprocess.TimeoutExpired("wsl.exe", 1))
    res = Wsl(runner=stub).sh("Ubuntu", "sleep 9", timeout=1)
    assert res == Result(124, "", "timeout") and not res.ok


def test_creationflags_no_window():
    stub = Stub()
    Wsl(runner=stub).sh("Ubuntu", "true")
    assert stub.calls[0][1]["creationflags"] & subprocess.CREATE_NO_WINDOW


def test_sh_oserror_gives_result_code_127():
    stub = Stub(exc=FileNotFoundError("wsl.exe"))
    res = Wsl(runner=stub).sh("Ubuntu", "true")
    assert res == Result(127, "", "wsl.exe not found") and not res.ok
