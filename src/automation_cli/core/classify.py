from enum import Enum
from types import MappingProxyType

from automation_cli.net.errors import TransportFailure

_RATE_LIMITED_STATUS = 429
_SUCCESS_RANGE = range(200, 300)
_CLIENT_ERROR_RANGE = range(400, 500)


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
    if status == _RATE_LIMITED_STATUS:
        return Verdict.RATE_LIMITED
    if status in _CLIENT_ERROR_RANGE:
        return Verdict.TERMINAL
    return Verdict.RETRYABLE


def for_transport(failure: TransportFailure) -> Verdict:
    return _TRANSPORT_VERDICTS[failure]
