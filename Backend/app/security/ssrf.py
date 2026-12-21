import ipaddress
import socket
from urllib.parse import urlparse
ALLOWED_HOST_SUFFIXES = ("sec.gov", "federalregister.gov", "govinfo.gov", "openrouter.ai", "huggingface.co")
def _is_private(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    return any((lambda ip: ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved)(ipaddress.ip_address(i[4][0])) for i in infos)
def is_url_allowed(url: str, extra_suffixes: tuple[str, ...] = ()) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    if not any(host == s or host.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES + extra_suffixes):
        return False
    return not _is_private(host)
def assert_url_allowed(url: str) -> None:
    if not is_url_allowed(url):
        raise ValueError(f"URL is not allowed: {url}")
