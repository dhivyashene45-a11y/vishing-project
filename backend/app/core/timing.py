"""
Where a request's time goes: the whole request in the backend, the part spent waiting for
Firestore, and the part spent waiting for Firebase Auth (user lookups), with the number of round
trips. Sent back as a Server-Timing header, which the dashboard's PHP reads and shows per page:

    Server-Timing: app;dur=412.3, firestore;dur=355.0;desc="14", auth;dur=40.2;desc="3"

Only the outermost Firestore call is counted (Query.get() runs Query.stream() inside). Reading the
results of a stream counts as Firestore time, because the documents arrive while it is read.
"""
import contextlib
import contextvars
import functools
import threading
import time

_current: contextvars.ContextVar = contextvars.ContextVar("vs_timing", default=None)
_depth = threading.local()


def start() -> dict:
    t = {"start": time.perf_counter(), "firestore": 0.0, "firestore_n": 0, "auth": 0.0, "auth_n": 0,
         "lock": threading.Lock()}
    _current.set(t)
    return t


def header(t: dict) -> str:
    app_ms = (time.perf_counter() - t["start"]) * 1000
    return (f'app;dur={app_ms:.1f}, firestore;dur={t["firestore"] * 1000:.1f};desc="{t["firestore_n"]}", '
            f'auth;dur={t["auth"] * 1000:.1f};desc="{t["auth_n"]}"')


def _add(kind: str, seconds: float, count: int) -> None:
    t = _current.get()
    if t is None:
        return
    with t["lock"]:
        if t.get("parallel"):
            seconds = 0.0                   # counted once, as the wall time of the parallel block
        t[kind] += seconds
        t[kind + "_n"] += count


@contextlib.contextmanager
def parallel():
    """Firestore calls run side by side in threads: their time is the block's wall time, not the
    sum of the calls (which would be more than the request took)."""
    t = _current.get()
    if t is None:
        yield
        return
    t["parallel"] = True
    t0 = time.perf_counter()
    try:
        yield
    finally:
        t["parallel"] = False
        with t["lock"]:
            t["firestore"] += time.perf_counter() - t0


def _timed(kind: str, fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if getattr(_depth, "n", 0):
            return fn(*args, **kwargs)
        _depth.n = 1
        t0 = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            _depth.n = 0
            _add(kind, time.perf_counter() - t0, 1)
    return wrapper


def _timed_stream(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if getattr(_depth, "n", 0):
            yield from fn(*args, **kwargs)
            return
        spent, it = 0.0, None
        try:
            while True:
                _depth.n = 1
                t0 = time.perf_counter()
                try:
                    if it is None:
                        it = iter(fn(*args, **kwargs))
                    item = next(it)
                except StopIteration:
                    return
                finally:
                    _depth.n = 0
                    spent += time.perf_counter() - t0
                yield item
        finally:
            _add("firestore", spent, 1)
    return wrapper


_installed = False


def install() -> None:
    """Wraps the Firestore and Firebase Auth client calls once. Safe if a module is missing."""
    global _installed
    if _installed:
        return
    _installed = True
    try:
        from google.cloud.firestore_v1 import aggregation, batch, client, collection, document, query
        for cls, names in ((document.DocumentReference, ("get", "set", "update", "delete", "create")),
                           (collection.CollectionReference, ("get", "add")),
                           (query.Query, ("get",)),
                           (batch.WriteBatch, ("commit",)),
                           (aggregation.AggregationQuery, ("get",))):
            for name in names:
                if name in cls.__dict__:
                    setattr(cls, name, _timed("firestore", cls.__dict__[name]))
        for cls, name in ((query.Query, "stream"), (collection.CollectionReference, "stream"),
                          (client.Client, "get_all")):          # these return generators
            if name in cls.__dict__:
                setattr(cls, name, _timed_stream(cls.__dict__[name]))
    except Exception:                       # timing must never break the app
        pass
    try:
        from firebase_admin import auth
        for name in ("get_user", "get_users"):
            setattr(auth, name, _timed("auth", getattr(auth, name)))
    except Exception:
        pass
