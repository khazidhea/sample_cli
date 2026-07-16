from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel

from fakecloud.store import Instance, Store

_CONFLICT = 409
_NOT_FOUND = 404
_REPLAYED = 200


class CreateRequest(BaseModel):
    name: str
    type: str
    region: str
    image: str

    def fingerprint(self) -> str:
        return self.model_dump_json()


def register_routes(app: FastAPI, store: Store) -> None:
    @app.post('/v1/instances', status_code=201)
    async def create_instance(
        request: CreateRequest,
        idempotency_key: Annotated[str, Header()],
        response: Response,
    ) -> dict[str, str | bool]:
        return _create(store, request, idempotency_key, response)

    @app.get('/v1/instances')
    async def lookup_instance(key: str) -> dict[str, str | bool]:
        record = store.lookup_key(key)
        still_exists = (
            record is not None
            and record.instance.instance_id in store.instances
        )
        if not still_exists:
            raise HTTPException(
                status_code=_NOT_FOUND,
                detail=f'no instance recorded for key {key}',
            )
        return _instance_body(record.instance)


def _create(
    store: Store,
    request: CreateRequest,
    idempotency_key: str,
    response: Response,
) -> dict[str, str | bool]:
    record = store.lookup_key(idempotency_key)
    if record is not None:
        if record.fingerprint != request.fingerprint():
            raise HTTPException(
                status_code=_CONFLICT,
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
