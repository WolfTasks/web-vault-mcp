import pytest

from web_vault.store import SiteNotFound, SiteStore


def test_put_get_names_remove(fake_keyring, jira_site, cloud_site):
    s = SiteStore(fake_keyring)
    s.put(jira_site)
    s.put(cloud_site)
    assert s.names() == sorted([jira_site.name, cloud_site.name])
    assert s.get(jira_site.name) == jira_site
    s.remove(jira_site.name)
    assert s.names() == [cloud_site.name]


def test_get_unknown_lists_available(fake_keyring, jira_site):
    s = SiteStore(fake_keyring)
    s.put(jira_site)
    with pytest.raises(SiteNotFound) as e:
        s.get("firmen-jria")
    assert e.value.available == [jira_site.name]


def test_get_invalid_name_does_not_read_keyring(fake_keyring, jira_site):
    class Spy:
        def __init__(self, inner):
            self.inner, self.lookups = inner, []

        def get_password(self, service, username):
            self.lookups.append(username)
            return self.inner.get_password(service, username)

    s = SiteStore(fake_keyring)
    s.put(jira_site)
    s._kr = spy = Spy(fake_keyring)
    for bad in ("../x", "__index__", "A b"):
        with pytest.raises(SiteNotFound) as e:
            s.get(bad)
        assert e.value.available == [jira_site.name]
    assert spy.lookups == ["__index__"] * 3  # only the index, never the bad name


def test_purge_removes_all(fake_keyring, jira_site, cloud_site):
    store = SiteStore(fake_keyring)
    store.put(jira_site)
    store.put(cloud_site)
    assert store.purge() == 2
    assert store.names() == []
    assert fake_keyring._data == {}


def test_purge_with_dangling_index(fake_keyring, jira_site):
    store = SiteStore(fake_keyring)
    store.put(jira_site)
    fake_keyring.delete_password("web-vault-mcp", "firmen-jira")
    assert store.purge() == 1
    assert fake_keyring._data == {}


def test_purge_empty_store(fake_keyring):
    assert SiteStore(fake_keyring).purge() == 0


def test_purge_removes_container_key(fake_keyring, jira_site):
    from web_vault.container.config import get_key, get_or_create_key

    store = SiteStore(fake_keyring)
    store.put(jira_site)
    get_or_create_key(fake_keyring)
    assert store.purge() == 1  # still counts sites only
    assert get_key(fake_keyring) is None
    assert fake_keyring._data == {}
