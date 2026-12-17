"""Cooperative cancellation for one streamed turn, including its final database transaction."""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event, Lock

from . import budget


class TurnStopped(Exception):
    pass


active = ContextVar("active_chat_turn", default=None)


class TurnControl:
    def __init__(self):
        self.stopped = Event()
        self.lock = Lock()
        self.committed = False

    def stop(self):
        with self.lock:
            if not self.committed:
                self.stopped.set()
            return self.stopped.is_set()


def check():
    control = active.get()
    if control and control.stopped.is_set():
        raise TurnStopped()
    budget.check()


@contextmanager
def commit():
    """Acknowledge stop before the write, or report that it already finished."""
    control = active.get()
    if not control:
        check()
        yield
        return
    with control.lock:
        check()
        yield
        control.committed = True
