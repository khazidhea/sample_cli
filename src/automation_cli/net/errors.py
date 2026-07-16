from enum import Enum

import niquests


class TransportFailure(Enum):
    """Where in the exchange the transport gave up.

    The split matters: before the request was sent, nothing was
    processed and a plain retry is safe; after, the outcome is
    unknown and only a reconcile can answer.
    """

    REFUSED = 'refused'
    CONNECT_TIMEOUT = 'connect_timeout'
    READ_TIMEOUT = 'read_timeout'
    RESET = 'reset'


def map_exception(network_error: Exception) -> TransportFailure:
    """Map a niquests exception to where the exchange died."""
    if isinstance(network_error, niquests.exceptions.ConnectTimeout):
        return TransportFailure.CONNECT_TIMEOUT
    if isinstance(network_error, niquests.exceptions.ReadTimeout):
        return TransportFailure.READ_TIMEOUT
    if _looks_refused(network_error):
        return TransportFailure.REFUSED
    return TransportFailure.RESET


_NEVER_CONNECTED_MARKS = (
    'refused',
    'errno 111',
    'failed to establish a new connection',
    'name or service not known',
)


def _looks_refused(network_error: Exception) -> bool:
    """True when the connection was never established at all.

    urllib3 wraps the refusal in a NewConnectionError whose text
    names the cause; no connection means nothing was sent, so the
    failure is safely retryable.
    """
    is_connection_error = isinstance(
        network_error,
        niquests.exceptions.ConnectionError,
    )
    if not is_connection_error:
        return False
    text = repr(network_error).lower()
    return any(mark in text for mark in _NEVER_CONNECTED_MARKS)
