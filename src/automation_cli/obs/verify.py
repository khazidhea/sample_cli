from http import HTTPStatus

import niquests

from automation_cli.net import api
from automation_cli.state.models import Job

_FOUND = HTTPStatus.OK
_LOOKUP_TIMEOUT = 10.0


async def server_agrees(
    http: niquests.AsyncSession,
    endpoint: str,
    job: Job,
) -> bool:
    """One GET by idempotency key; report agreement, never 'fix'."""
    reply = await api.lookup_by_key(
        http,
        endpoint,
        job.key,
        request_timeout=_LOOKUP_TIMEOUT,
    )
    if reply.status != _FOUND:
        return False
    return reply.body.get('instance_id') == job.instance_id
