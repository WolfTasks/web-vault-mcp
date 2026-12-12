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
