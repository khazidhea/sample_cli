import random

import niquests

from automation_cli.cli.options import SubmitOpts
from automation_cli.core import ulid

_CREATED = 201


async def run_submit(opts: SubmitOpts) -> dict[str, int]:
    """Submit the run's jobs; return the summary counters."""
    summary = {'succeeded': 0, 'skipped': 0, 'failed': 0}
    if opts.inline is None:
        return summary
    key = ulid.mint(random.Random())
    endpoint = opts.common.endpoint
    async with niquests.AsyncSession() as session:
        response = await session.post(
            f'{endpoint}/v1/instances',
            json=opts.inline.payload(),
            headers={'Idempotency-Key': key},
        )
    outcome = 'succeeded' if response.status_code == _CREATED else 'failed'
    summary[outcome] += 1
    return summary
