import asyncio
import zlib

import httpx
import pytest

from app import safe_fetch
from app.safe_fetch import FetchError, fetch_page

PUBLIC = "93.184.216.34"
PAGE = httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content="<p>crème</p>".encode())


@pytest.fixture()
def web(monkeypatch):
    """A fake internet: `names` resolves hosts and `pages` answers requests, both by host."""
    class Web:
        names = {"site.test": [PUBLIC]}
        pages = {}
        requests = []

    fake = Web()
    fake.requests = []

    async def resolve(host, port):
        return fake.names[host]

    async def answer(request):
        fake.requests.append(request)
        page = fake.pages[request.headers["host"] + request.url.path]
        if callable(page):
            return await page(request)
        # Rebuilt as an unread stream, the way a real connection hands it over.
        return httpx.Response(page.status_code, headers=page.headers, stream=httpx.ByteStream(page.content))

    monkeypatch.setattr(safe_fetch, "_resolve", resolve)
    monkeypatch.setattr(safe_fetch, "_transport", lambda: httpx.MockTransport(answer))
    return fake


def redirect(to):
    return httpx.Response(302, headers={"location": to})


def test_connects_to_the_address_that_was_checked(web):
    web.pages["site.test/soup"] = PAGE
    assert fetch_page("https://site.test/soup") == "<p>crème</p>"
    [request] = web.requests
    assert request.url.host == PUBLIC
    assert request.headers["host"] == "site.test"
    # The certificate is still checked against the name, not the address.
    assert request.extensions["sni_hostname"] == "site.test"
    assert "cookie" not in request.headers


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1",
    "::1", "::", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::",
])
def test_private_addresses_are_refused(web, address):
    web.names["site.test"] = [address]
    with pytest.raises(FetchError):
        fetch_page("https://site.test/")
    assert web.requests == []


def test_one_private_address_among_public_ones_is_refused(web):
    web.names["site.test"] = [PUBLIC, "10.0.0.5"]
    with pytest.raises(FetchError):
        fetch_page("https://site.test/")
    assert web.requests == []


def test_redirect_to_a_private_address_is_refused(web):
    web.names["inside.test"] = ["192.168.0.10"]
    web.pages["site.test/"] = redirect("http://inside.test/admin")
    with pytest.raises(FetchError):
        fetch_page("https://site.test/")
    assert len(web.requests) == 1


def test_three_redirects_are_followed_and_a_fourth_is_not(web):
    for number in range(4):
        web.pages[f"site.test/{number}"] = redirect(f"/{number + 1}")
    web.pages["site.test/4"] = PAGE
    assert "crème" in fetch_page("https://site.test/1")
    with pytest.raises(FetchError):
        fetch_page("https://site.test/0")


@pytest.mark.parametrize("url", [
    "ftp://site.test/", "file:///etc/passwd", "https://site.test:8443/", "http://site.test:443/", "javascript:alert(1)",
    "site", "", "https://", "https://user:pass@site.test/",
])
def test_odd_addresses_are_refused(web, url):
    with pytest.raises(FetchError):
        fetch_page(url)
    assert web.requests == []


def html(body, **headers):
    return httpx.Response(200, headers={"content-type": "text/html", **headers}, content=body)


def test_size_limit(web):
    web.pages["site.test/ok"] = html(b"a" * safe_fetch.MAX_BYTES)
    web.pages["site.test/big"] = html(b"a" * (safe_fetch.MAX_BYTES + 1))
    assert len(fetch_page("https://site.test/ok")) == safe_fetch.MAX_BYTES
    with pytest.raises(FetchError):
        fetch_page("https://site.test/big")


def test_compressed_pages_are_read_and_limited_by_their_real_size(web):
    def gzipped(data):
        packer = zlib.compressobj(wbits=31)
        raw = packer.compress(data) + packer.flush()

        async def page(request):
            return httpx.Response(
                200, headers={"content-type": "text/html", "content-encoding": "gzip"}, stream=httpx.ByteStream(raw))
        return page

    web.pages["site.test/ok"] = gzipped(b"<p>hi</p>")
    web.pages["site.test/bomb"] = gzipped(b"a" * (safe_fetch.MAX_BYTES * 20))
    assert fetch_page("https://site.test/ok") == "<p>hi</p>"
    with pytest.raises(FetchError):
        fetch_page("https://site.test/bomb")


def test_only_html_pages(web):
    web.pages["site.test/pdf"] = httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")
    web.pages["site.test/gone"] = httpx.Response(404, headers={"content-type": "text/html"}, content=b"no")
    for path in ("pdf", "gone"):
        with pytest.raises(FetchError):
            fetch_page(f"https://site.test/{path}")


def test_slow_server_is_given_up_on(web, monkeypatch):
    monkeypatch.setattr(safe_fetch, "TIMEOUT", 0.05)

    async def slow(request):
        await asyncio.sleep(5)

    web.pages["site.test/"] = slow
    with pytest.raises(FetchError, match="too long"):
        fetch_page("https://site.test/")


def test_unknown_host(web, monkeypatch):
    async def fail(host, port):
        raise OSError("no such host")

    monkeypatch.setattr(safe_fetch, "_resolve", fail)
    with pytest.raises(FetchError):
        fetch_page("https://nowhere.test/")
