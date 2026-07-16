from enum import Enum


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
