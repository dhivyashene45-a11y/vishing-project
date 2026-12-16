"""
Short-lived cache for what the dashboard (and the phones' blocklist sync) ask for over and over.

A key is a tuple whose first item names the list it holds:
  ("overview", ...)   sharing users and their calls (dashboard pages, alert poller)
  ("cases", ...)      the case list
  ("blocklist", ...)  active blocklist numbers (dashboard page and GET /numbers/flagged)
Other keys (tests) are treated as depending on every collection.

Entries live CACHE_SECONDS (or their own ttl), and are dropped at once when the backend itself
changes what they show (sharing, a decision, a case action, a block). While the Firestore listeners
of live_updates run, a change in a collection only touches the lists that collection feeds (FEEDS):
call_logs changes are applied to the cached call lists in place (no re-read), other changes drop
the affected lists. So the overview can live LIVE_CACHE_SECONDS. Access checks (opening a call,
a case, an export) never use this cache: they always read Firestore.
"""
import copy
import threading
import time

CACHE_SECONDS = 30.0
LIVE_CACHE_SECONDS = 3600.0      # safety limit while the listeners keep the cache correct

# collection -> lists (key kinds) it feeds. audit_log and custody feed no cached list.
FEEDS = {"call_logs": {"overview"}, "access_grants": {"overview", "cases"},
         "investigator_decisions": {"overview", "cases"}, "phone_index": {"overview"},
         "cases": {"cases"}, "scam_numbers": {"blocklist"}, "audit_log": set(), "custody": set()}
KINDS = {"overview", "cases", "blocklist"}

# set by live_updates: True while its listeners run
is_live = lambda: False  # noqa: E731

_lock = threading.Lock()
_entries: dict = {}
_patchers: dict = {}             # collection -> fn(key, value, changes) -> updated value, or None to drop
_version = 0                     # +1 on every listener change: a list read during a change is not kept
stats = {"hits": 0, "misses": 0, "patched": 0}


def _kind(key):
    return key[0] if isinstance(key, tuple) and key and key[0] in KINDS else None


def get(key, ttl: float | None = None):
    """A deep copy of the cached value, or None when it is missing or too old.
    ttl: this list's own limit (seconds); default CACHE_SECONDS, or LIVE_CACHE_SECONDS while live."""
    with _lock:
        hit = _entries.get(key)
        limit = ttl if ttl is not None else LIVE_CACHE_SECONDS if is_live() else CACHE_SECONDS
        if hit is None or time.monotonic() - hit[0] > limit:
            _entries.pop(key, None)
            stats["misses"] += 1
            return None
        stats["hits"] += 1
        return copy.deepcopy(hit[1])


def version() -> int:
    with _lock:
        return _version


def put(key, value, if_version: int | None = None):
    """if_version: from version() before the Firestore read; if a listener change came in during
    the read, the value is returned but not kept (it may miss that change)."""
    with _lock:
        if if_version is None or if_version == _version:
            _entries[key] = (time.monotonic(), copy.deepcopy(value))
    return value


def register(collection: str, fn) -> None:
    """fn(key, value, changes) updates a cached value in place for listener changes in [collection];
    it returns the value, or None when it cannot (the entry is then dropped)."""
    _patchers[collection] = fn


def changed(collection: str, changes) -> None:
    """A Firestore listener saw [changes] in [collection]."""
    global _version
    feeds = FEEDS.get(collection)                 # None: unknown collection, affects everything
    fn = _patchers.get(collection)
    with _lock:
        _version += 1
        for key, (t, value) in list(_entries.items()):
            kind = _kind(key)
            if feeds is not None and kind is not None and kind not in feeds:
                continue
            new = None
            if fn is not None and kind is not None:
                try:
                    new = fn(key, value, changes)
                except Exception:                 # cannot apply: read it again next time
                    new = None
            if new is None:
                _entries.pop(key, None)
            else:
                _entries[key] = (t, new)
                stats["patched"] += 1


def drop(kind: str) -> None:
    """Drops one list (after the backend itself changed it)."""
    with _lock:
        for key in [k for k in _entries if _kind(k) == kind]:
            _entries.pop(key, None)


def clear():
    with _lock:
        _entries.clear()
