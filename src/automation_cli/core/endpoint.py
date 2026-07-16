from types import MappingProxyType
from urllib.parse import urlsplit

_DEFAULT_PORTS = MappingProxyType({'http': 80, 'https': 443})


def normalize(url: str) -> str:
    """Normalize an endpoint for identity comparison.

    Scheme and host are lowercased, the scheme's default port is
    dropped, the trailing slash is trimmed. ``localhost`` and
    ``127.0.0.1`` stay distinct on purpose: dedup identity is per
    service *name*, and resolving one to the other would let one
    state file wrongly shield jobs meant for a different endpoint.
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or '').lower()
    port = parts.port
    rendered_port = '' if port == _DEFAULT_PORTS.get(scheme) else port
    authority = f'{host}:{rendered_port}' if rendered_port else host
    path = parts.path.rstrip('/')
    return f'{scheme}://{authority}{path}'
