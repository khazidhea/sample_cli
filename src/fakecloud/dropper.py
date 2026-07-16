DROP_FLAG = 'fakecloud.drop'


class DropAfterStart(Exception):
    """Raised after http.response.start to abort the connection."""


class ConnectionDropper:
    """Kill the connection after the create committed.

    A normal response cannot express "the work happened but the
    reply never arrived" — so when a route flags the scope, we let
    the response start and then raise. uvicorn aborts the socket
    mid-response and the client sees a transport error, not a 500.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        async def dropping_send(message) -> None:
            await send(message)
            should_drop = (
                scope.get(DROP_FLAG)
                and message['type'] == 'http.response.start'
            )
            if should_drop:
                raise DropAfterStart()

        await self.app(scope, receive, dropping_send)
