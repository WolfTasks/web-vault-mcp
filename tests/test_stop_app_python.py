import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "installer" / "stop_app_python.py"


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("stop_app_python", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


APP = r"C:\Users\Max Muster\AppData\Local\Programs\web-vault-mcp\python"


def test_stops_console_python_of_the_app(mod):
    assert mod.should_stop(APP + r"\python.exe", APP, own_pid=1, pid=2)
    assert mod.should_stop(APP.upper() + r"\PYTHON.EXE", APP, own_pid=1, pid=2)


def test_keeps_everything_else(mod):
    # pythonw.exe: the window (Restart Manager closes it) and the container service
    # (stopped with "container stop"); other Pythons; itself.
    assert not mod.should_stop(APP + r"\pythonw.exe", APP, own_pid=1, pid=2)
    assert not mod.should_stop(r"C:\Python314\python.exe", APP, own_pid=1, pid=2)
    assert not mod.should_stop(APP + r"\Scripts\python.exe", APP, own_pid=1, pid=2)
    assert not mod.should_stop(APP + r"\python.exe", APP, own_pid=2, pid=2)
    assert not mod.should_stop("", APP, own_pid=1, pid=2)


def test_ends_a_real_process_from_the_folder_and_spares_others(mod, tmp_path):
    # A harmless stand-in: ping.exe copied as python.exe into its own folder.
    app = tmp_path / "app" / "python"
    app.mkdir(parents=True)
    fake = app / "python.exe"
    shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE", fake)
    other = tmp_path / "other"
    other.mkdir()
    victim = subprocess.Popen([str(fake), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        assert mod.stop(str(other)) == 0
        assert victim.poll() is None
        assert mod.stop(str(app)) == 1
        assert victim.wait(timeout=10) is not None
    finally:
        if victim.poll() is None:
            victim.kill()


def test_script_runs_standalone_and_always_exits_0(tmp_path):
    res = subprocess.run([sys.executable, "-I", str(SCRIPT), str(tmp_path)],
                         capture_output=True, text=True, timeout=30)
    assert res.returncode == 0
    res = subprocess.run([sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True,
                         timeout=30)
    assert res.returncode == 0
