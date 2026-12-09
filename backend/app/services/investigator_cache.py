"""
Short-lived cache for the dashboard's list of sharing users and their calls.

The dashboard asks for this list on every page and from the alert poller. Without a cache each
request reads every grant, every decision and every shared call log from Firestore. Entries live
CACHE_SECONDS and are dropped at once when a user changes sharing, an investigator decides a
request, or the backend saves a new call log. While the Firestore listeners of live_updates run,
every change to those collections (also writes from the phones) drops the cache, so entries can
live LIVE_CACHE_SECONDS instead. Access checks (opening a call, a case, an export)
never use this cache: they always read Firestore.
"""
import copy
import threading
import time

CACHE_SECONDS = 30.0
LIVE_CACHE_SECONDS = 300.0       # safety limit while the listeners keep the cache correct

# set by live_updates: True while its listeners run
is_live = lambda: False  # noqa: E731

_lock = threading.Lock()
_entries: dict = {}
stats = {"hits": 0, "misses": 0}


def get(key):
    """A deep copy of the cached value, or None when it is missing or older than CACHE_SECONDS."""
    with _lock:
        hit = _entries.get(key)
        ttl = LIVE_CACHE_SECONDS if is_live() else CACHE_SECONDS
        if hit is None or time.monotonic() - hit[0] > ttl:
            _entries.pop(key, None)
            stats["misses"] += 1
            return None
        stats["hits"] += 1
        return copy.deepcopy(hit[1])


def put(key, value):
    with _lock:
        _entries[key] = (time.monotonic(), copy.deepcopy(value))
    return value


def clear():
    with _lock:
        _entries.clear()
