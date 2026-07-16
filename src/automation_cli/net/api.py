from dataclasses import dataclass, field

import niquests

from automation_cli.net.errors import TransportFailure, map_exception


@dataclass(frozen=True)
class Reply:
    """What one exchange produced: a status or a transport failure."""

    status: int | None = None
    body: dict = field(default_factory=dict)
    retry_after: float | None = None
    failure: TransportFailure | None = None

    def describe(self) -> str:
        if self.failure is not None:
            return self.failure.value
        return f'http_{self.status}'


async def create_instance(
    http: niquests.AsyncSession,
    endpoint: str,
    payload: dict,
    key: str,
    request_timeout: float,
) -> Reply:
    try:
        response = await http.post(
            f'{endpoint}/v1/instances',
            json=payload,
            headers={'Idempotency-Key': key},
            timeout=request_timeout,
        )
    except Exception as network_error:
        return Reply(failure=map_exception(network_error))
    return _reply_from(response)


async def lookup_by_key(
    http: niquests.AsyncSession,
    endpoint: str,
    key: str,
    request_timeout: float,
) -> Reply:
    try:
        response = await http.get(
            f'{endpoint}/v1/instances',
            params={'key': key},
            timeout=request_timeout,
        )
    except Exception as network_error:
        return Reply(failure=map_exception(network_error))
    return _reply_from(response)


def _reply_from(response) -> Reply:
    retry_after = response.headers.get('Retry-After')
    return Reply(
        status=response.status_code,
        body=response.json(),
        retry_after=float(retry_after) if retry_after else None,
    )
