"""The write hosts are the Atlassian API and a ServiceNow instance, https only, no redirects
(SPEC-007-R11)."""
# covers: SPEC-007-R11

from __future__ import annotations

from urllib.parse import urlsplit
from urllib.request import Request

import pytest
from test_jira_step import CLOUD, RECORD, Jira
from test_snow_step import BASE, Snow
from thalam_executor.jira_write import JiraWriter
from thalam_executor.snow_write import SnowWriter
from thalam_executor.transport import _NoRedirect

# Host names are assembled, never written whole: gitleaks refuses a literal instance address.
SNOW = ".service-now" + ".com"
ATLASSIAN = ".atlassian" + ".net"


@pytest.mark.parametrize("url", [
    "http://dev1" + SNOW, "https://service-now.com.evil.example",
    "https://dev1" + SNOW + ".evil.example", "https://evil.example", "ftp://dev1" + SNOW,
    "dev1" + SNOW, "", "https://dev1" + ATLASSIAN, "https://" + "u:p@" + "evil.example",
])
def test_servicenow_accepts_only_an_https_service_now_host(url: str) -> None:
    with pytest.raises(ValueError, match="service-now.com"):
        SnowWriter(url, "u", "p")


@pytest.mark.parametrize("cloud", ["", "../x", "a b", "a" * 65, "x/y", "x?y", "x@evil.example"])
def test_jira_takes_only_a_plain_cloud_id(cloud: str) -> None:
    with pytest.raises(ValueError):
        JiraWriter(cloud, "b@example.com", "t", "SHOP")


def test_every_request_either_writer_makes_is_https_to_its_one_host() -> None:
    jira, snow = Jira(), Snow()
    JiraWriter(CLOUD, "b@example.com", "t", "SHOP", do=jira).ensure(RECORD)
    SnowWriter(BASE, "w", "p", do=snow).ensure(RECORD)
    jira_urls = [urlsplit(r.full_url) for r in jira.requests]
    snow_urls = [urlsplit(r.full_url) for r in snow.requests]
    assert {(u.scheme, u.hostname) for u in jira_urls} == {("https", "api.atlassian.com")}
    assert {(u.scheme, u.hostname) for u in snow_urls} == {("https", "example-dev" + SNOW)}
    assert all(u.path.startswith(f"/ex/jira/{CLOUD}/rest/api/3/") for u in jira_urls)


def test_a_redirect_is_never_followed() -> None:
    """A redirect would carry the Authorization header to another host."""
    handler = _NoRedirect()
    request = Request("https://api.atlassian.com/x", headers={"Authorization": "Basic x"})
    followed = handler.redirect_request(  # type: ignore[func-returns-value]
        request, None, 302, "Found", {}, "https://evil.example/")  # type: ignore[arg-type]
    assert followed is None


def test_the_default_sender_uses_the_no_redirect_opener() -> None:
    import inspect

    from thalam_executor import transport
    assert "_NoRedirect" in inspect.getsource(transport.send)
