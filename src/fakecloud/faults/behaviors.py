from fastapi import HTTPException

from fakecloud.faults.script import FaultRule

_SERVER_ERROR = 500


def apply_pre_create(rule: FaultRule | None) -> None:
    """Faults that fire before the create is even attempted."""
    if rule is None:
        return
    if rule.fault == 'http_500':
        raise HTTPException(
            status_code=_SERVER_ERROR,
            detail='scripted internal error',
        )
