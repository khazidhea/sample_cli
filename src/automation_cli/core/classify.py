from enum import Enum
from http import HTTPStatus
from types import MappingProxyType

from automation_cli.net.errors import TransportFailure


class Verdict(Enum):
    SUCCESS = 'success'
    TERMINAL = 'terminal'
    RETRYABLE = 'retryable'
    RATE_LIMITED = 'rate_limited'
    AMBIGUOUS = 'ambiguous'


_TRANSPORT_VERDICTS = MappingProxyType(
    {
        TransportFailure.REFUSED: Verdict.RETRYABLE,
        TransportFailure.CONNECT_TIMEOUT: Verdict.RETRYABLE,
        TransportFailure.READ_TIMEOUT: Verdict.AMBIGUOUS,
        TransportFailure.RESET: Verdict.AMBIGUOUS,
    }
)


def for_status(status: int) -> Verdict:
    """Classify an HTTP status: 4xx is wrong forever, 5xx may pass.

    500-is-retryable is a chosen policy, not a law of nature; the
    retry budget caps the cost of guessing wrong.
    """
    if HTTPStatus.OK <= status < HTTPStatus.MULTIPLE_CHOICES:
        return Verdict.SUCCESS
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        return Verdict.RATE_LIMITED
    if HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR:
        return Verdict.TERMINAL
    return Verdict.RETRYABLE


def for_transport(failure: TransportFailure) -> Verdict:
    return _TRANSPORT_VERDICTS[failure]
