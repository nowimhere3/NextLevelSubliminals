"""Optional, per-render checkpoints. CLI renders have no observer."""

from contextvars import ContextVar


observer = ContextVar("render_observer", default=None)


def report(stage=None, done=0, total=0):
    callback = observer.get()
    if callback is not None:
        callback(stage, done, total)
