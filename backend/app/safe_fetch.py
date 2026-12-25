"""Fetch a web page someone typed in, without letting the address reach anything private.

The server sits inside a network that visitors don't. Every address is resolved and checked
here, and the connection goes to the exact address that was checked, so a name can't point
somewhere else a moment later.
"""

import asyncio
import ipaddress
import socket
import zlib

import httpx

TIMEOUT = 10  # seconds, for everything together
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
PORTS = {"http": 80, "https": 443}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; RecipeImporter/1.0)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Encoding": "gzip",
}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class FetchError(Exception):
    """Its message is written for the person who pasted the link."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in _NAT64):
        return False  # an IPv4 address in disguise
    return ip.is_global and not ip.is_multicast


async def _resolve(host: str, port: int) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in found]


def _transport() -> httpx.AsyncBaseTransport:
    return httpx.AsyncHTTPTransport()


async def _checked_address(url: httpx.URL) -> str:
    if url.scheme not in PORTS or not url.host or url.userinfo or url.port not in (None, PORTS[url.scheme]):
        raise FetchError("That doesn't look like a link to a web page")
    try:
        addresses = await _resolve(url.host, PORTS[url.scheme])
    except (OSError, UnicodeError):
        addresses = []
    if not addresses or not all(map(_is_public, addresses)):
        raise FetchError("That site couldn't be found")
    return addresses[0]


async def _read(response: httpx.Response) -> str:
    if response.status_code != 200:
        raise FetchError("That page couldn't be opened. The site may not allow it.")
    if response.headers.get("content-type", "").split(";")[0].strip().lower() not in ("text/html", "application/xhtml+xml"):
        raise FetchError("That link isn't a web page")
    raw = bytearray()
    async for chunk in response.aiter_raw():
        raw += chunk
        if len(raw) > MAX_BYTES:
            raise FetchError("That page is too big to read")
    body = bytes(raw)
    encoding = response.headers.get("content-encoding", "identity").lower()
    if encoding == "gzip":
        # Unpacked up to the limit only: a small file can unpack to gigabytes.
        body = zlib.decompressobj(wbits=31).decompress(body, MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise FetchError("That page is too big to read")
    elif encoding != "identity":
        raise FetchError("That page couldn't be read")
    try:
        return body.decode(response.charset_encoding or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


async def _fetch(address: str) -> str:
    url = httpx.URL(address.strip())
    # trust_env off, so a proxy setting can't bypass the address check.
    async with httpx.AsyncClient(transport=_transport(), trust_env=False, timeout=TIMEOUT) as client:
        for _ in range(MAX_REDIRECTS + 1):
            ip = await _checked_address(url)
            host = url.raw_host.decode("ascii")
            request = httpx.Request(
                "GET",
                url.copy_with(host=ip, fragment=None),
                headers={**HEADERS, "Host": host},
                extensions={"sni_hostname": host, "timeout": httpx.Timeout(TIMEOUT).as_dict()},
            )
            response = await client.send(request, stream=True, follow_redirects=False)
            try:
                if not response.has_redirect_location:
                    return await _read(response)
                url = url.join(response.headers["location"])
            finally:
                await response.aclose()
    raise FetchError("That link redirects too many times")


def fetch_page(url: str) -> str:
    async def with_deadline() -> str:
        return await asyncio.wait_for(_fetch(url), TIMEOUT)

    try:
        return asyncio.run(with_deadline())
    except TimeoutError:
        raise FetchError("That site took too long to answer")
    except httpx.InvalidURL:
        raise FetchError("That doesn't look like a link to a web page")
    except httpx.TimeoutException:
        raise FetchError("That site took too long to answer")
    except (httpx.HTTPError, zlib.error):
        raise FetchError("That page couldn't be opened")
