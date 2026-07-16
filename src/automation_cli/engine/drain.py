import asyncio
import signal

from automation_cli.obs import vocab
from automation_cli.obs.stream import EventStream

_HANDLED_SIGNALS = (signal.SIGINT, signal.SIGTERM)


class DrainController:
    """First signal drains; a second aborts. Either way exit 3.

    On SIGINT/SIGTERM the process keeps running in shutdown mode:
    no new submissions start, requests already on the wire get
    --drain-grace to come back, then state is flushed.
    """

    def __init__(self, stream: EventStream, grace: float) -> None:
        self.stream = stream
        self.grace = grace
        self.draining = asyncio.Event()
        self.aborted = asyncio.Event()
        self.in_flight = 0

    def install(self) -> None:
        loop = asyncio.get_running_loop()
        for signum in _HANDLED_SIGNALS:
            try:
                loop.add_signal_handler(signum, self.on_signal, signum)
            except (ValueError, NotImplementedError, RuntimeError):
                return

    def uninstall(self) -> None:
        loop = asyncio.get_running_loop()
        for signum in _HANDLED_SIGNALS:
            try:
                loop.remove_signal_handler(signum)
            except (ValueError, NotImplementedError, RuntimeError):
                return

    def on_signal(self, signum: int) -> None:
        if self.draining.is_set():
            self.aborted.set()
            return
        self.draining.set()
        self.stream.emit(
            vocab.NARRATE_SHUTDOWN_SIGNAL,
            level='warn',
            signal=signal.Signals(signum).name,
            in_flight=self.in_flight,
        )
        self.stream.emit(
            vocab.NARRATE_SHUTDOWN_DRAIN,
            note=(
                f'waiting up to {self.grace}s for in-flight requests'
            ),
        )
