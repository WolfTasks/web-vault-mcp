import httpx
import pytest

from web_vault.site import Site
from web_vault.urls import PathRejected, build_url, is_read_post_allowed, same_origin


@pytest.mark.parametrize(
    "path",
    [
        "https://evil.example/x",
        "//evil.example/x",
        "\\\\evil\\x",
        "/a\\b",
        "http:/x",
        "javascript:alert(1)",
        "/../../etc",
        "/%2e%2e/x",
        "/rest/%2F..%2F..",
        "/a%5Cb",
        "/%252e%252e/x",
        "/a/./b",
        "/..;/jira/rest",
        "/.;/x",
        "/%2e%2e;/x",
        "/rest/..;/..;/x",
        "/a#frag",
        "/a\nb",
        "",
        "rest/api",
    ],
)
def test_rejected_paths(jira_site, path):
    with pytest.raises(PathRejected):
        build_url(jira_site, path)


def test_base_path_is_kept_and_cannot_be_escaped():
    s = Site(name="c", base_url="https://firma.example/confluence", auth="bearer", secret="longenough")
    assert str(build_url(s, "/rest/api/content")) == "https://firma.example/confluence/rest/api/content"
    with pytest.raises(PathRejected):
        build_url(s, "/../jira/rest")


def test_query_in_path_is_merged_and_encoded(jira_site):
    u = build_url(jira_site, "/rest/api/2/search?jql=project=ABC", {"fields": "summary", "q": "Größe"})
    assert u.host == "jira.example.com"
    assert u.params["jql"] == "project=ABC"
    assert u.params["q"] == "Größe"
    assert u.params["fields"] == "summary"


def test_query_values_are_appended_not_overridden(jira_site):
    u = build_url(jira_site, "/x?a=1", {"a": ["2", "3"]})
    assert u.params.get_list("a") == ["1", "2", "3"]


def test_non_ascii_path_is_encoded(jira_site):
    u = build_url(jira_site, "/wiki/Größe")
    assert u.host == "jira.example.com"
    assert "Gr%C3%B6%C3%9Fe" in str(u)


def test_same_origin():
    assert same_origin(httpx.URL("https://A.example/x"), httpx.URL("https://a.example:443/y"))
    assert not same_origin(httpx.URL("https://a.example"), httpx.URL("http://a.example"))
    assert not same_origin(httpx.URL("https://a.example"), httpx.URL("https://login.microsoftonline.com"))
    assert not same_origin(httpx.URL("https://a.example"), httpx.URL("https://a.example:8443"))


def test_read_post_paths():
    s = Site(
        name="j",
        base_url="https://j.example",
        auth="bearer",
        secret="longenough",
        read_post_paths=("/rest/api/2/search",),
    )
    assert is_read_post_allowed(s, "/rest/api/2/search")
    assert is_read_post_allowed(s, "/rest/api/2/search?x=1")
    assert not is_read_post_allowed(s, "/rest/api/2/search/../issue")
    assert not is_read_post_allowed(s, "/rest/api/2/issue")
    assert not is_read_post_allowed(s, "https://evil.example/rest/api/2/search")
