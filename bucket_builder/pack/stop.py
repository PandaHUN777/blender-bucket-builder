# SPDX-License-Identifier: GPL-3.0-or-later
"""Stopping a packing job inside a long step (the owner, 2026-12-01: Esc must stop at once).

The job is a generator that yields after every part, so a stop used to wait for the step at hand:
the smallest boxes, the rows of round parts, one part's search over its orientations, a lattice.
Those took up to several seconds, after which the add-on killed the worker. Now whoever drives a
job says what "stop" means for the thread it runs in (`watching`), and the long loops call `check()`,
which raises `Stopped` once it is true. `Stopped` is a BaseException, so the `except Exception`
guards around optional stages don't swallow it; the driver catches it and keeps the best layout so
far.

`check()` is called only where the job's state is whole (before a part is put down, between whole
steps), so a stop never leaves half a placement behind. Outside a watched thread it does nothing,
and it costs a thread-local read and a call.
"""

import threading
from contextlib import contextmanager

_local = threading.local()


class Stopped(BaseException):
    """The job was told to stop while inside a step."""


def check():
    """Raise Stopped when the job running in this thread has been told to stop."""
    f = getattr(_local, 'flag', None)
    if f is not None and f():
        raise Stopped


def stopping():
    """Whether the job running in this thread has been told to stop (no exception)."""
    f = getattr(_local, 'flag', None)
    return bool(f is not None and f())


@contextmanager
def watching(flag):
    """Within the block, check() in this thread raises Stopped once flag() is true."""
    prev = getattr(_local, 'flag', None)
    _local.flag = flag
    try:
        yield
    finally:
        _local.flag = prev
