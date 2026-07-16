import asyncio
from collections.abc import MutableMapping
from http import HTTPStatus

from fastapi import HTTPException

from fakecloud.dropper import DROP_FLAG
from fakecloud.faults.script import FaultRule

_STALL_SECONDS = 600


async def before_create(rule: FaultRule | None) -> None:
    """Faults that fire before the create is even attempted."""
    if rule is None:
        return
    if rule.fault == 'http_500':
        raise HTTPException(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            detail='scripted internal error',
        )
    if rule.fault == 'stall_before_create':
        await asyncio.sleep(_STALL_SECONDS)


def apply_lookup(rule: FaultRule | None) -> None:
    """Degrade the answer channel: scripted status on GET-by-key."""
    if rule is None:
        return
    if rule.fault.startswith('http_'):
        raise HTTPException(
            status_code=int(rule.fault.removeprefix('http_')),
            detail='scripted lookup degradation',
        )


async def after_create(
    rule: FaultRule | None,
    scope: MutableMapping,
) -> None:
    """Faults that fire once the create has already committed."""
    if rule is None:
        return
    if rule.fault == 'fail_after_create':
        raise HTTPException(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            detail='scripted failure after create',
        )
    if rule.fault == 'drop_response_after_create':
        scope[DROP_FLAG] = True
    if rule.fault == 'delay_response_after_create':
        await asyncio.sleep(rule.delay_ms / 1000)
