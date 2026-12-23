"""Guarded fetching of user-supplied URLs. Standard library only.

Rules: http/https only, ports 80/443 only, no credentials in the URL, every address the host resolves to must be
public, the connection is pinned to the address that was checked (so DNS cannot change between check and connect),
every redirect is checked again, at most 3 redirects, 8 s timeout per request, 1.5 MB read cap, 6 requests per budget.
"""
import http.client
import ipaddress
import os
import socket
import ssl
import threading
import time
from urllib.parse import urljoin, urlsplit

USER_AGENT = "CloudNSite-AEO-Check/0.1 (+https://cloudnsite.com)"
TIMEOUT = 8
TOTAL_SECONDS = 15       # whole get(), so a server that drips bytes cannot hold a worker
MAX_BYTES = 1_500_000
MAX_REDIRECTS = 3
MAX_FETCHES = 6


class Refused(Exception):
    """The URL is not allowed to be fetched."""


class FetchError(Exception):
    pass


# The hosting server's own public addresses (env AEO_BLOCKED_IPS, comma separated): a hosted checker must never
# fetch its own host, which would expose routes that are only meant to be reached locally or through a proxy.
BLOCKED_IPS = {s.strip() for s in os.environ.get("AEO_BLOCKED_IPS", "").split(",") if s.strip()}


def ip_allowed(ip):
    """True only for a public, globally routable address (IPv4 or IPv6)."""
    if isinstance(ip, str):
        ip = ipaddress.ip_address(ip.split("%")[0])
    if str(ip) in BLOCKED_IPS:
        return False
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            return ip_allowed(ip.ipv4_mapped)
        if ip.sixtofour is not None and not ip_allowed(ip.sixtofour):
            return False
        if ip.teredo is not None:
            return False
    if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or getattr(ip, "is_site_local", False)):
        return False
    if not ip.is_global:
        return False
    # cloud metadata endpoints (also covered above, kept explicit)
    if str(ip) in ("169.254.169.254", "169.254.170.2", "fd00:ec2::254", "100.100.100.200"):
        return False
    return True


def check_url(url):
    """Validate a URL and return (scheme, host, port, path_with_query, resolved_public_ips). Raises Refused."""
    if not isinstance(url, str) or not url.strip():
        raise Refused("a web address is required")
    url = url.strip()
    if len(url) > 2048:
        raise Refused("web address is too long")
    if "://" not in url:
        url = "https://" + url
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError:
        raise Refused("that is not a valid web address")
    if p.scheme not in ("http", "https"):
        raise Refused("only http and https addresses are allowed")
    if p.username is not None or p.password is not None:
        raise Refused("addresses with a username or password are not allowed")
    host = (p.hostname or "").rstrip(".")
    if not host:
        raise Refused("that web address has no host name")
    default = 443 if p.scheme == "https" else 80
    port = port or default
    if port not in (80, 443):
        raise Refused("only ports 80 and 443 are allowed")
    try:  # a literal IP address
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            raise Refused("could not find that host name")
        ips = []
        for info in infos:
            try:
                ips.append(ipaddress.ip_address(info[4][0].split("%")[0]))
            except ValueError:
                continue
        if not ips:
            raise Refused("could not find that host name")
    for ip in ips:
        if not ip_allowed(ip):
            raise Refused("that address points to a private or reserved network and was not fetched")
    path = (p.path or "/") + ("?" + p.query if p.query else "")
    return p.scheme, host, port, path, [str(i) for i in ips]


def _conn(scheme, host, port, ip):
    class Pinned(http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection):
        def connect(self):
            sock = socket.create_connection((ip, port), TIMEOUT)
            if scheme == "https":
                ctx = ssl.create_default_context()
                sock = ctx.wrap_socket(sock, server_hostname=host)
            self.sock = sock
    return Pinned(host, port, timeout=TIMEOUT)


class Fetcher:
    """One budget of at most MAX_FETCHES requests (redirect hops count)."""

    def __init__(self, max_fetches=MAX_FETCHES, seconds=None):
        self.stop = time.monotonic() + seconds if seconds else None
        self.left = max_fetches
        self._lock = threading.Lock()

    def get(self, url):
        """Return dict(url, status, content_type, body (str), truncated). Raises Refused or FetchError."""
        end = min(time.monotonic() + TOTAL_SECONDS, self.stop or float("inf"))
        for _ in range(MAX_REDIRECTS + 1):
            if time.monotonic() > end:
                raise FetchError("took too long")
            scheme, host, port, path, ips = check_url(url)
            with self._lock:
                if self.left <= 0:
                    raise FetchError("request limit reached for this check")
                self.left -= 1
            c = _conn(scheme, host, port, ips[0])
            try:
                c.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain,application/xml,*/*;q=0.5",
                                                "Accept-Encoding": "identity", "Connection": "close"})
                r = c.getresponse()
                if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                    url = urljoin("%s://%s%s" % (scheme, host if port in (80, 443) else "%s:%d" % (host, port), path),
                                  r.getheader("Location"))
                    r.read(0)
                    if _ == MAX_REDIRECTS:
                        raise FetchError("too many redirects")
                    continue
                chunks, n = [], 0
                while n < MAX_BYTES:
                    if time.monotonic() > end:
                        raise FetchError("took too long")
                    b = r.read1(min(65536, MAX_BYTES - n))
                    if not b:
                        break
                    chunks.append(b)
                    n += len(b)
                truncated = n >= MAX_BYTES and bool(r.read(1))
                raw = b"".join(chunks)
                ctype = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
                return {"url": "%s://%s%s" % (scheme, host if port in (80, 443) else "%s:%d" % (host, port), path),
                        "status": r.status, "content_type": ctype,
                        "body": raw.decode("utf-8", "replace"), "truncated": truncated}
            except (OSError, http.client.HTTPException, ssl.SSLError) as e:
                raise FetchError("could not fetch (%s)" % type(e).__name__)
            finally:
                c.close()
        raise FetchError("too many redirects")
