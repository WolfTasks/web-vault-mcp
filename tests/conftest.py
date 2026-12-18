import pytest
from keyring.backend import KeyringBackend

from web_vault.site import Site


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self._data: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self._data.get((service, username))

    def set_password(self, service, username, password):
        self._data[(service, username)] = password

    def delete_password(self, service, username):
        from keyring.errors import PasswordDeleteError

        try:
            del self._data[(service, username)]
        except KeyError:
            raise PasswordDeleteError(username) from None


@pytest.fixture
def fake_keyring():
    return MemoryKeyring()


@pytest.fixture
def jira_site():
    return Site(
        name="firmen-jira",
        base_url="https://jira.example.com",
        auth="bearer",
        secret="pat-SECRET-123456",
    )


@pytest.fixture
def cloud_site():
    return Site(
        name="kunde-cloud",
        base_url="https://kunde.atlassian.net",
        auth="basic",
        username="me@example.com",
        secret="cloud-SECRET-abcdef",
    )


@pytest.fixture(autouse=True)
def _german_messages(monkeypatch):
    monkeypatch.setenv("WEB_VAULT_LANG", "de")


@pytest.fixture(autouse=True)
def _private_localappdata(tmp_path, monkeypatch):
    """No test may read or write the real %LOCALAPPDATA% (container state, logs, keys)."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
