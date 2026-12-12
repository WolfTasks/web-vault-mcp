import pytest

from web_vault.site import Site, SiteError


def test_roundtrip_json(jira_site):
    assert Site.from_json("firmen-jira", jira_site.to_json()) == jira_site


def test_repr_and_public_view_hide_secret(jira_site):
    assert "pat-SECRET" not in repr(jira_site)
    assert "secret" not in jira_site.public_view()
    assert "pat-SECRET" not in str(jira_site.public_view())


@pytest.mark.parametrize(
    "url",
    [
        "http://jira.example.com",
        "ftp://x",
        "https://",
        "jira.example.com",
        "https://user:pw@jira.example.com",
        "https://jira.example.com/?a=1",
    ],
)
def test_invalid_base_url(url):
    with pytest.raises(SiteError):
        Site(name="x", base_url=url, auth="bearer", secret="longenough")


def test_http_allowed_for_localhost():
    Site(name="x", base_url="http://localhost:8080", auth="bearer", secret="longenough")


def test_basic_requires_username():
    with pytest.raises(SiteError):
        Site(name="x", base_url="https://a.example", auth="basic", secret="longenough")


def test_header_requires_header_name():
    with pytest.raises(SiteError):
        Site(name="x", base_url="https://a.example", auth="header", secret="longenough")


@pytest.mark.parametrize("name", ["", "__index__", "a b", "Ä", "x" * 65])
def test_invalid_names(name):
    with pytest.raises(SiteError):
        Site(name=name, base_url="https://a.example", auth="bearer", secret="longenough")


def test_trailing_slash_stripped():
    s = Site(name="x", base_url="https://a.example/api/", auth="bearer", secret="longenough")
    assert s.base_url == "https://a.example/api"


def test_public_view_shows_host_and_base_path_only():
    s = Site(name="x", base_url="https://a.example:8443/api", auth="bearer", secret="longenough")
    assert s.public_view()["base_url"] == "a.example:8443/api"


def test_read_post_paths_must_start_with_slash():
    with pytest.raises(SiteError):
        Site(name="x", base_url="https://a.example", auth="bearer", secret="longenough",
             read_post_paths=("search",))


@pytest.mark.parametrize(
    "proxy",
    [
        "http://u:p@proxy.example:8080",
        "http://user@proxy.example:8080",
        "ftp://proxy.example:8080",
        "proxy.example:8080",
        "http://",
    ],
)
def test_invalid_proxy_rejected_without_echo(proxy):
    with pytest.raises(SiteError) as e:
        Site(name="x", base_url="https://a.example", auth="bearer", secret="longenough", proxy=proxy)
    assert "proxy.example" not in str(e.value) and "u:p" not in str(e.value)


@pytest.mark.parametrize("proxy", ["http://p:8080", "https://p", "socks5://p:1080"])
def test_valid_proxy_accepted(proxy):
    Site(name="x", base_url="https://a.example", auth="bearer", secret="longenough", proxy=proxy)


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"name": "X"}, "name"),
        ({"auth": "magic"}, "auth"),
        ({"base_url": "http://evil.example"}, "url_scheme"),
        ({"base_url": "https://"}, "url_host"),
        ({"base_url": "https://a.example:99999"}, "url_invalid"),
        ({"base_url": "https://u:p@a.example"}, "url_credentials"),
        ({"base_url": "https://a.example/?q"}, "url_query"),
        ({"auth": "basic"}, "basic_user"),
        ({"auth": "header"}, "header_name"),
        ({"read_post_paths": ("x",)}, "read_post_paths"),
        ({"proxy": "http://p:99999"}, "proxy_invalid"),
        ({"proxy": "ftp://p"}, "proxy_scheme"),
        ({"proxy": "http://u:p@p"}, "proxy_credentials"),
    ],
)
def test_site_error_codes(kwargs, code):
    args = {"name": "x", "base_url": "https://a.example", "auth": "bearer", "secret": "longenough"} | kwargs
    with pytest.raises(SiteError) as e:
        Site(**args)
    assert e.value.code == code
