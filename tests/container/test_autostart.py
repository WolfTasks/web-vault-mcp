import sys

from web_vault.container import autostart


class FakeKey:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    KEY_READ = 1
    REG_SZ = 1

    def __init__(self):
        self.data: dict[tuple[str, str], str] = {}

    def OpenKey(self, root, sub, reserved=0, access=0):
        return FakeKey()

    def SetValueEx(self, key, name, reserved, typ, value):
        self.data[("Run", name)] = value

    def QueryValueEx(self, key, name):
        if ("Run", name) not in self.data:
            raise FileNotFoundError(name)
        return self.data[("Run", name)], self.REG_SZ

    def DeleteValue(self, key, name):
        if ("Run", name) not in self.data:
            raise FileNotFoundError(name)
        del self.data[("Run", name)]


def test_autostart_enable_disable():
    reg = FakeWinreg()
    assert not autostart.is_enabled(reg)
    autostart.enable("cmd x", reg)
    assert reg.data[("Run", "web-vault-container")] == "cmd x"
    assert autostart.is_enabled(reg)
    autostart.disable(reg)
    assert not autostart.is_enabled(reg)
    autostart.disable(reg)  # idempotent


def test_service_command(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    assert autostart.service_command() == f'"{tmp_path}\\pythonw.exe" -m web_vault container run'
