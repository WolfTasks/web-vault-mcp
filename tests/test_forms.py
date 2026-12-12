from dataclasses import replace

import pytest

from web_vault import forms
from web_vault.forms import FormError, SiteForm
from web_vault.http_exec import WebResult
from web_vault.store import SiteStore

SECRET = "tok-SECRET-123456"


@pytest.fixture
def store(fake_keyring):
    return SiteStore(fake_keyring)


def bearer_form(**kw) -> SiteForm:
    return replace(SiteForm(name="jira", url="https://jira.example.com", auth="bearer", secret=SECRET), **kw)


@pytest.mark.parametrize("bad", ["short", " lead-123456", "trail-123456 ", "a\nb-1234567", "trail-123456\n"])
def test_check_secret_rejects(bad):
    with pytest.raises(FormError) as e:
        forms.check_secret(bad)
    assert e.value.field == "secret"


def test_check_secret_accepts():
    forms.check_secret(SECRET)


def test_create_site_saves(store):
    site = forms.create_site(store, bearer_form(description="Firmen-Jira"))
    assert store.get("jira") == site
    assert site.secret == SECRET and site.description == "Firmen-Jira"


def test_create_site_maps_optional_fields(store):
    form = bearer_form(proxy="", ca_file="", read_post_paths="/a\n\n /b \n", user="", header_name="")
    site = forms.create_site(store, form)
    assert site.proxy is None and site.ca_file is None and site.username is None
    assert site.read_post_paths == ("/a", "/b")


def test_create_site_rejects_existing_name(store):
    forms.create_site(store, bearer_form())
    with pytest.raises(FormError) as e:
        forms.create_site(store, bearer_form(secret="other-SECRET-999", description="neu"))
    assert e.value.field == "name"
    assert store.get("jira").secret == SECRET


def test_create_invalid_url_maps_to_field(store):
    with pytest.raises(FormError) as e:
        forms.create_site(store, bearer_form(url="http://evil.example"))
    assert e.value.field == "url"
    assert store.names() == []


def test_create_bad_secret_saves_nothing(store):
    with pytest.raises(FormError) as e:
        forms.create_site(store, bearer_form(secret="trail-123456\n"))
    assert e.value.field == "secret"
    assert store.names() == []


def test_update_empty_secret_keeps_old(store):
    forms.create_site(store, bearer_form())
    site = forms.update_site(store, bearer_form(secret="", description="geändert"))
    assert site.secret == SECRET and store.get("jira").description == "geändert"


def test_update_new_secret_checked_and_saved(store):
    forms.create_site(store, bearer_form())
    with pytest.raises(FormError):
        forms.update_site(store, bearer_form(secret="short"))
    forms.update_site(store, bearer_form(secret="new-SECRET-7890"))
    assert store.get("jira").secret == "new-SECRET-7890"


def test_update_invalid_leaves_site_untouched(store):
    original = forms.create_site(store, bearer_form())
    with pytest.raises(FormError) as e:
        forms.update_site(store, bearer_form(secret="", auth="basic", user=""))
    assert e.value.field == "user"
    assert store.get("jira") == original


def test_update_cannot_rename(store):
    forms.create_site(store, bearer_form())
    form = forms.form_from_site(store.get("jira"))
    form.name = "anders"
    forms.update_site(store, form, name="jira")
    assert store.names() == ["jira"]


def test_apply_preset_jira_cloud():
    form = forms.apply_preset(bearer_form(), "jira-cloud")
    assert form.auth == "basic"
    assert form.read_post_paths == "/rest/api/3/search/jql"
    assert form.url == "https://jira.example.com"


def test_enabled_fields():
    assert "user" in forms.enabled_fields("basic") and "header_name" not in forms.enabled_fields("basic")
    assert "header_name" in forms.enabled_fields("header") and "user" not in forms.enabled_fields("header")
    assert not {"user", "header_name"} & forms.enabled_fields("bearer")


def test_form_from_site_has_no_secret(cloud_site):
    form = forms.form_from_site(cloud_site)
    assert form.secret == "" and form.user == "me@example.com" and form.auth == "basic"


def test_connection_test_unreachable(store, monkeypatch):
    forms.create_site(store, bearer_form())

    async def fake_execute(site, method, path):
        return WebResult(0, {}, "", False, "connect failed")

    monkeypatch.setattr(forms, "execute", fake_execute)
    ok, text = forms.connection_test(store, "jira")
    assert not ok and "0" in text and "connect failed" in text


def test_connection_test_ok(store, monkeypatch):
    forms.create_site(store, bearer_form())

    async def fake_execute(site, method, path):
        assert (method, path) == ("GET", "/")
        return WebResult(200, {}, "", False, None)

    monkeypatch.setattr(forms, "execute", fake_execute)
    assert forms.connection_test(store, "jira")[0]


def test_no_secret_in_error_texts(store):
    with pytest.raises(FormError) as e:
        forms.create_site(store, bearer_form(url="http://evil.example"))
    assert SECRET not in str(e.value) and SECRET not in e.value.text


def test_english_texts(store, monkeypatch):
    monkeypatch.setenv("WEB_VAULT_LANG", "en")
    with pytest.raises(FormError) as e:
        forms.check_secret("short")
    assert "token" in e.value.text.lower() and "zu kurz" not in e.value.text
