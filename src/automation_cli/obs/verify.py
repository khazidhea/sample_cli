import niquests

from automation_cli.state.models import Job

_FOUND = 200


async def server_agrees(endpoint: str, job: Job) -> bool:
    """One GET by idempotency key; report agreement, never 'fix'."""
    async with niquests.AsyncSession() as session:
        response = await session.get(
            f'{endpoint}/v1/instances',
            params={'key': job.key},
        )
    if response.status_code != _FOUND:
        return False
    body = response.json()
    return body.get('instance_id') == job.instance_id
