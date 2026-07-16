from fastapi import FastAPI
from pydantic import BaseModel

from fakecloud.store import Store


class CreateRequest(BaseModel):
    name: str
    type: str
    region: str
    image: str


def create_app(seed: int) -> FastAPI:
    app = FastAPI(title='fakecloud')
    store = Store(seed=seed)
    app.state.store = store

    @app.post('/v1/instances', status_code=201)
    async def create_instance(request: CreateRequest) -> dict[str, str]:
        instance = store.create(request.name)
        return {
            'instance_id': instance.instance_id,
            'name': instance.name,
            'state': instance.state,
        }

    return app
