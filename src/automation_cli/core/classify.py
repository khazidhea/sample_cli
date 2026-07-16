from enum import Enum
from http import HTTPStatus
from types import MappingProxyType

from automation_cli.net.errors import TransportFailure

_MIN_SUCCESS = 200
_MIN_REDIRECT = 300
_MIN_CLIENT_ERROR = 400
_MIN_SERVER_ERROR = 500
_SUCCESS_RANGE = range(_MIN_SUCCESS, _MIN_REDIRECT)
_CLIENT_ERROR_RANGE = range(_MIN_CLIENT_ERROR, _MIN_SERVER_ERROR)


class Verdict(Enum):
    SUCCESS = 'success'
    TERMINAL = 'terminal'
    RETRYABLE = 'retryable'
    RATE_LIMITED = 'rate_limited'
    AMBIGUOUS = 'ambiguous'


_TRANSPORT_VERDICTS = MappingProxyType({
    TransportFailure.REFUSED: Verdict.RETRYABLE,
    TransportFailure.CONNECT_TIMEOUT: Verdict.RETRYABLE,
    TransportFailure.READ_TIMEOUT: Verdict.AMBIGUOUS,
    TransportFailure.RESET: Verdict.AMBIGUOUS,
})


def for_status(status: int) -> Verdict:
    """Classify an HTTP status: 4xx is wrong forever, 5xx may pass.

    500-is-retryable is a chosen policy, not a law of nature; the
    retry budget caps the cost of guessing wrong.
    """
    if status in _SUCCESS_RANGE:
        return Verdict.SUCCESS
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        return Verdict.RATE_LIMITED
    if status in _CLIENT_ERROR_RANGE:
        return Verdict.TERMINAL
    return Verdict.RETRYABLE


def for_transport(failure: TransportFailure) -> Verdict:
    return _TRANSPORT_VERDICTS[failure]
