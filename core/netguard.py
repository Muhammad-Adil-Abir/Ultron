"""Blocks network use inside a Python process.

Every ULTRON process installs a policy at start. Only the network gate may reach the internet, and
only the provider addresses on its list. The hook cannot be removed once installed. It covers Python
code, not compiled libraries, so the connection test in tests/security is the final proof.
"""

import ipaddress
import socket
import sys
import threading
from collections.abc import Callable, Iterable
from typing import Any


class NetworkBlocked(PermissionError):
    pass


_lock = threading.Lock()
_installed = False
_allowed_hosts: frozenset[str] | None = None  # None: loopback only
_allow_loopback = True
_resolved: set[str] = set()
blocked_attempts: list[str] = []


def is_loopback(host: str) -> bool:
    if host.lower() in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _listed(host: str) -> bool:
    """Exact names match themselves; an entry that starts with a dot matches any subdomain."""
    name = host.lower().rstrip(".")
    return any(name == item or (item.startswith(".") and name.endswith(item)) for item in _allowed_hosts or ())


def _deny(what: str) -> None:
    blocked_attempts.append(what)
    raise NetworkBlocked(f"network use blocked: {what}")


def _check_host(host: str) -> None:
    if is_loopback(host):
        if not _allow_loopback:
            _deny(host)
        return
    if _listed(host) or host in _resolved:
        return
    _deny(host)


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not event.startswith("socket."):
        return
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[1]
        if isinstance(address, tuple) and address:
            _check_host(str(address[0]))
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
        if host is not None:
            _check_host(host.decode() if isinstance(host, bytes) else str(host))


def _tracking_lookup(original: Callable[..., Any]) -> Callable[..., Any]:
    def lookup(host: Any, *args: Any, **kwargs: Any) -> Any:
        found = original(host, *args, **kwargs)
        name = host.decode() if isinstance(host, bytes) else str(host or "")
        if _listed(name):
            _resolved.update(str(item[4][0]) for item in found)
        return found

    return lookup


def install(*, loopback: bool = True, hosts: Iterable[str] = ()) -> None:
    """Install the policy for this process. A second call can only make it stricter."""
    global _installed, _allowed_hosts, _allow_loopback
    wanted = frozenset(h.lower().rstrip(".") for h in hosts)
    with _lock:
        if _installed:
            _allow_loopback = _allow_loopback and loopback
            _allowed_hosts = (_allowed_hosts or frozenset()) & wanted
            return
        _allow_loopback = loopback
        _allowed_hosts = wanted
        if wanted:
            socket.getaddrinfo = _tracking_lookup(socket.getaddrinfo)
        sys.addaudithook(_hook)
        _installed = True


def installed() -> bool:
    return _installed
