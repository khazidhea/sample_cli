import asyncio
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel

from fakecloud.chaos import Chaos
from fakecloud.faults import behaviors
from fakecloud.faults.script import FaultRule, FaultScript
from fakecloud.ratelimit import TokenBucket
from fakecloud.store import Instance, Store

_REPLAYED = HTTPStatus.OK

_KNOWN_TYPE_FAMILIES = frozenset((
    'c5', 'c6', 'm5', 'm6', 'r5', 'r6', 't3', 'p4',
))


class CreateRequest(BaseModel):
    name: str
    type: str
    region: str
    image: str

    def fingerprint(self) -> str:
        return self.model_dump_json()

    def type_family(self) -> str:
        return self.type.split('.')[0]


@dataclass
class ServiceParts:
    """Everything the routes consult, bundled once."""

    store: Store
    script: FaultScript
    bucket: TokenBucket | None = None
    latency: float = 0
    chaos: Chaos | None = None

    def next_fault(self, name: str) -> FaultRule | None:
        rule = self.script.next_fault(name)
        if rule is None and self.chaos is not None:
            return self.chaos.roll()
        return rule


def register_routes(app: FastAPI, parts: ServiceParts) -> None:
    @app.post('/v1/instances', status_code=HTTPStatus.CREATED)
    async def create_instance(
        request: CreateRequest,
        idempotency_key: Annotated[str, Header()],
        response: Response,
        raw_request: Request,
    ) -> dict[str, str | bool]:
        if parts.latency:
            await asyncio.sleep(parts.latency)
        _enforce_rate(parts.bucket)
        rule = parts.next_fault(request.name)
        await behaviors.before_create(rule)
        body = _create(parts.store, request, idempotency_key, response)
        await behaviors.after_create(rule, raw_request.scope)
        return body

    @app.get('/v1/instances')
    async def lookup_instance(key: str) -> dict[str, str | bool]:
        behaviors.apply_lookup(parts.script.next_lookup_fault(key))
        record = parts.store.lookup_key(key)
        still_exists = (
            record is not None
            and record.instance.instance_id in parts.store.instances
        )
        if not still_exists:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f'no instance recorded for key {key}',
            )
        return _instance_body(record.instance)


def _enforce_rate(bucket: TokenBucket | None) -> None:
    if bucket is None:
        return
    wait = bucket.try_take()
    if wait is not None:
        raise HTTPException(
            status_code=HTTPStatus.TOO_MANY_REQUESTS,
            detail='too fast',
            headers={'Retry-After': str(int(wait))},
        )


def _create(
    store: Store,
    request: CreateRequest,
    idempotency_key: str,
    response: Response,
) -> dict[str, str | bool]:
    if request.type_family() not in _KNOWN_TYPE_FAMILIES:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail=f'unknown instance type "{request.type}"',
        )
    record = store.lookup_key(idempotency_key)
    if record is not None:
        if record.fingerprint != request.fingerprint():
            raise HTTPException(
                status_code=HTTPStatus.CONFLICT,
                detail='idempotency key reused with a different payload',
            )
        response.status_code = _REPLAYED
        return {**_instance_body(record.instance), 'replayed': True}
    instance = store.create(
        request.name,
        key=idempotency_key,
        fingerprint=request.fingerprint(),
    )
    return _instance_body(instance)


def _instance_body(instance: Instance) -> dict[str, str | bool]:
    return {
        'instance_id': instance.instance_id,
        'name': instance.name,
        'state': instance.state,
    }
