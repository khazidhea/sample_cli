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


def _looks_refused(network_error: Exception) -> bool:
    is_connection_error = isinstance(
        network_error,
        niquests.exceptions.ConnectionError,
    )
    return is_connection_error and 'refused' in repr(network_error).lower()
