"""
Short-lived cache for the dashboard's list of sharing users and their calls.

The dashboard asks for this list on every page and from the alert poller. Without a cache each
request reads every grant, every decision and every shared call log from Firestore. Entries live
CACHE_SECONDS and are dropped at once when a user changes sharing, an investigator decides a
request, or the backend saves a new call log. Access checks (opening a call, a case, an export)
never use this cache: they always read Firestore.
"""
import copy
import threading
import time

CACHE_SECONDS = 30.0

_lock = threading.Lock()
_entries: dict = {}
stats = {"hits": 0, "misses": 0}


def get(key):
    """A deep copy of the cached value, or None when it is missing or older than CACHE_SECONDS."""
    with _lock:
        hit = _entries.get(key)
        if hit is None or time.monotonic() - hit[0] > CACHE_SECONDS:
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
