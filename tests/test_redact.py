import base64
import json
import urllib.parse

from web_vault.redact import REDACTED, redact, secret_variants
from web_vault.site import Site

SECRET = "cloud-SECRET-abcdef"
BLOB_SRC = f"me@example.com:{SECRET}".encode()


def test_all_variants_redacted(cloud_site):
    v = secret_variants(cloud_site)
    basic = base64.b64encode(BLOB_SRC).decode()
    text = f"a {SECRET} b {urllib.parse.quote(SECRET)} c Basic {basic}"
    out = redact(text, v)
    assert "cloud-SECRET" not in out and basic not in out
    assert out.count(REDACTED) == 3


def test_empty_variants_do_not_break_text():
    assert redact("hello", ["", "x" * 0]) == "hello"


def test_secret_with_special_chars():
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret="a+b/c=d&e%f")
    assert "a+b/c=d&e%f" not in redact("tok=a+b/c=d&e%f;", secret_variants(s))


def test_url_encoded_variants():
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret="p w/d&x")
    v = secret_variants(s)
    for form in (urllib.parse.quote("p w/d&x"), urllib.parse.quote_plus("p w/d&x")):
        assert REDACTED in redact(f"q={form}", v)
        assert form not in redact(f"q={form}", v)


def test_bearer_has_no_basic_blob(jira_site):
    blob = base64.b64encode(b"x:" + jira_site.secret.encode()).decode()
    assert blob not in secret_variants(jira_site)


def test_longest_first_and_unique(cloud_site):
    v = secret_variants(cloud_site)
    assert v == sorted(set(v), key=len, reverse=True)
    assert "" not in v


def test_urlsafe_base64_secret():
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret="a?b>c~d?e>f")
    tok = base64.urlsafe_b64encode(s.secret.encode()).decode()
    assert tok != base64.b64encode(s.secret.encode()).decode()
    assert tok not in redact(f"x {tok} y", secret_variants(s))


def test_urlsafe_base64_basic_blob():
    s = Site(name="g", base_url="https://g.example", auth="basic", username="u?>", secret="s~?>x")
    tok = base64.urlsafe_b64encode(b"u?>:s~?>x").decode()
    assert tok != base64.b64encode(b"u?>:s~?>x").decode()
    assert tok not in redact(f"x {tok} y", secret_variants(s))


def test_unpadded_base64_secret(jira_site):
    padded = base64.b64encode(jira_site.secret.encode()).decode()
    assert padded.endswith("=")
    tok = padded.rstrip("=")
    out = redact(f"x {tok} y", secret_variants(jira_site))
    assert tok not in out and REDACTED in out


def test_unpadded_base64_basic_blob(cloud_site):
    padded = base64.b64encode(BLOB_SRC).decode()
    padded_secret = base64.b64encode(SECRET.encode()).decode()
    assert padded.endswith("=") or padded_secret.endswith("=")
    for raw in (base64.b64encode(BLOB_SRC), base64.urlsafe_b64encode(BLOB_SRC)):
        tok = raw.decode().rstrip("=")
        assert tok not in redact(f"x {tok} y", secret_variants(cloud_site))


def test_quote_safe_empty_form():
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret="p w/d&x")
    form = urllib.parse.quote(s.secret, safe="")
    assert form == "p%20w%2Fd%26x"
    out = redact(f"Location: /x?t={form}", secret_variants(s))
    assert form not in out and REDACTED in out


def test_lowercase_percent_hex():
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret="p w/d&x")
    form = "p%20w%2fd%26x"
    out = redact(f"t={form}", secret_variants(s))
    assert form not in out and REDACTED in out


def test_json_escaped_forms():
    secret = 'pa"ss\\w/örd'
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret=secret)
    v = secret_variants(s)
    docs = [
        json.dumps({"t": secret}),
        json.dumps({"t": secret}, ensure_ascii=False),
        json.dumps({"t": secret}).replace("/", "\\/"),
    ]
    for doc in docs:
        out = redact(doc, v)
        assert REDACTED in out
        assert "ss" not in out and "rd" not in out and "u00f6" not in out
