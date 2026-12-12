import pytest

from web_vault import i18n

SITE_CODES = [
    "name", "auth", "basic_user", "header_name", "read_post_paths",
    "url_invalid", "url_host", "url_scheme", "url_credentials", "url_query",
    "proxy_invalid", "proxy_scheme", "proxy_credentials",
]


def test_languages_have_same_keys():
    assert i18n.MESSAGES["de"].keys() == i18n.MESSAGES["en"].keys()


def test_env_override(monkeypatch):
    monkeypatch.setenv("WEB_VAULT_LANG", "en")
    assert i18n.detect_language() == "en"
    en = i18n.t("site.url_scheme")
    monkeypatch.setenv("WEB_VAULT_LANG", "de")
    assert i18n.detect_language() == "de"
    de = i18n.t("site.url_scheme")
    assert "https" in en and "https" in de and en != de


@pytest.mark.parametrize("code", SITE_CODES)
def test_every_site_error_code_translated(code):
    for lang in ("de", "en"):
        assert i18n.MESSAGES[lang][f"site.{code}"]


def test_unknown_key_raises():
    with pytest.raises(KeyError):
        i18n.t("no.such.key")


def test_format_kwargs():
    assert "8" in i18n.t("secret.short", min=8)


def test_site_error_text_uses_code():
    from web_vault.site import SiteError

    assert i18n.site_error_text(SiteError("url_scheme", "x")) == i18n.t("site.url_scheme")
