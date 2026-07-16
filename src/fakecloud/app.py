from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel

from fakecloud.store import Instance, Store


class CreateRequest(BaseModel):
    name: str
    type: str
    region: str
    image: str

    def fingerprint(self) -> str:
        return self.model_dump_json()


def _instance_body(instance: Instance) -> dict[str, str | bool]:
    return {
        'instance_id': instance.instance_id,
        'name': instance.name,
        'state': instance.state,
    }


def create_app(seed: int) -> FastAPI:
    app = FastAPI(title='fakecloud')
    store = Store(seed=seed)
    app.state.store = store

    @app.post('/v1/instances', status_code=201)
    async def create_instance(
        request: CreateRequest,
        idempotency_key: Annotated[str, Header()],
        response: Response,
    ) -> dict[str, str | bool]:
        record = store.lookup_key(idempotency_key)
        if record is not None:
            if record.fingerprint != request.fingerprint():
                raise HTTPException(
                    status_code=409,
                    detail='idempotency key reused with a different payload',
                )
            response.status_code = 200
            return {**_instance_body(record.instance), 'replayed': True}
        instance = store.create(
            request.name,
            key=idempotency_key,
            fingerprint=request.fingerprint(),
        )
        return _instance_body(instance)

    @app.get('/v1/instances')
    async def lookup_instance(key: str) -> dict[str, str | bool]:
        record = store.lookup_key(key)
        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f'no instance recorded for key {key}',
            )
        return _instance_body(record.instance)

    return app
