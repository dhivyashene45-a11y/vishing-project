"""
Real-time investigator dashboard.

One Firestore listener (on_snapshot) per collection the dashboard shows, started once per backend
process when the first dashboard connects, and shared by every open dashboard. When a collection
changes, the hub:
  1. tells investigator_cache: new and changed call logs are applied to the cached call lists in
     place (no Firestore read); other collections drop only the cached lists they feed, and
  2. records the change for the dashboard's 20 s check (GET /api/v1/investigator/changes) and
     pushes it to Server-Sent Events subscribers (GET /api/v1/investigator/events).

The events carry only the collection name and how many documents were added, changed or removed:
no call data. The page then reloads its own content through the normal endpoints, which do the
access checks. So no page view polls Firestore, and an event can never show an investigator data
they are not allowed to see.

Append-only logs (audit_log, custody) are listened to from the moment the listener starts (their
"at" field), and call_logs from NEW_LOGS_MARGIN before it (their server "timestamp"; a log is written
once), so starting a listener does not read the whole history. The other collections are small and
listened to in full: Firestore delivers their current documents once at start (billed as reads),
then only the changes.

Records that only say someone looked at something (audit "view ...", custody "case viewed") are not
passed on: every dashboard page writes one, so passing them on made each open tab reload itself
(and read every shared call log) every 20 s, for ever.
"""
import asyncio
import logging
import threading
from collections import Counter, deque
from datetime import timedelta

from google.cloud.firestore_v1.base_query import FieldFilter

from ..core.timeutil import utc_iso, utc_now
from . import investigator_cache

logger = logging.getLogger("vishing-api.live")

# collection -> (topic the dashboard reacts to, field for "new entries only" or None for all)
COLLECTIONS = {
    "call_logs": ("calls", "timestamp"),
    "access_grants": ("requests", None),
    "investigator_decisions": ("requests", None),
    "phone_index": ("requests", None),          # verified-number badges on the user list
    "cases": ("cases", None),
    "scam_numbers": ("blocklist", None),
    "audit_log": ("audit", "at"),
    "custody": ("custody", "at"),
}


RECENT = 500      # changes kept in memory for GET /investigator/changes
NEW_LOGS_MARGIN = timedelta(minutes=10)    # call_logs: also logs written just before the listener started
TIMESTAMP_FIELDS = {"timestamp"}           # Firestore timestamps; other "new only" fields are UTC ISO strings


def _only_views(name: str, changes) -> bool:
    """All changes are 'someone looked' records (written by every dashboard page view)."""
    if name not in ("audit_log", "custody") or not changes:
        return False
    try:
        for c in changes:
            action = ((c.document.to_dict() or {}).get("action") or "")
            if not (action.startswith("view ") or action == "case viewed"):
                return False
        return True
    except Exception:
        return False


class Hub:
    def __init__(self, collections: dict = COLLECTIONS):
        self.collections = collections
        self._lock = threading.Lock()
        self._subscribers: set = set()          # (event loop, asyncio.Queue)
        self._watches: list = []
        self._ready: set = set()
        self._started = False
        self.seq = 0
        self._recent: deque = deque(maxlen=RECENT)   # (seq, topic): for the dashboard's 20 s check

    # ------------------------------------------------------------ listeners
    def start(self, db) -> None:
        """Starts the listeners once. Safe to call from every new dashboard connection."""
        with self._lock:
            if self._started:
                return
            self._started = True
        now = utc_now()
        for name, (_topic, new_only_field) in self.collections.items():
            try:
                query = db.collection(name)
                if new_only_field:
                    since = now - NEW_LOGS_MARGIN if new_only_field in TIMESTAMP_FIELDS else utc_iso(now)
                    query = query.where(filter=FieldFilter(new_only_field, ">=", since))
                self._watches.append(query.on_snapshot(
                    lambda docs, changes, read_time, name=name: self.on_snapshot(name, changes)))
            except Exception as exc:                # one collection failing must not stop the rest
                logger.warning("live: listener on %s not started: %s", name, exc)
        logger.info("live: %d Firestore listeners started", len(self._watches))

    def stop(self) -> None:
        with self._lock:
            watches, self._watches = self._watches, []
            self._started = False
            self._ready.clear()
        for w in watches:
            try:
                w.unsubscribe()
            except Exception:
                pass

    def live(self) -> bool:
        """All listeners are running and have delivered their first snapshot."""
        with self._lock:
            if not self._started or len(self._ready) < len(self.collections):
                return False
            watches = list(self._watches)
        return len(watches) == len(self.collections) and all(getattr(w, "is_active", True) for w in watches)

    def on_snapshot(self, name: str, changes) -> None:
        """Firestore calls this on its own thread. The first call is the current state, not a change."""
        with self._lock:
            first = name not in self._ready
            self._ready.add(name)
        if first:
            logger.info("live: %s listener ready", name)
            return
        if not changes:
            return
        investigator_cache.changed(name, changes)
        if _only_views(name, changes):
            return
        kinds = Counter(getattr(getattr(c, "type", None), "name", "MODIFIED").lower() for c in changes)
        self.publish({"topic": self.collections[name][0], "collection": name, "changes": dict(kinds)})

    # ------------------------------------------------------------ subscribers (open dashboards)
    def publish(self, event: dict) -> None:
        with self._lock:
            self.seq += 1
            event = event | {"seq": self.seq}
            self._recent.append((self.seq, event["topic"]))
            subscribers = list(self._subscribers)
        for loop, queue in subscribers:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, event)
            except RuntimeError:                    # that dashboard's event loop is closed
                pass

    def changes_since(self, since: int) -> dict:
        """Topics changed after [since] (a seq from an earlier answer), from memory only: no Firestore read.
        reset: the dashboard cannot know what it missed (first check, backend restarted, or more than
        RECENT changes ago) and should simply reload its page."""
        with self._lock:
            seq = self.seq
            oldest = self._recent[0][0] if self._recent else seq + 1
            topics = sorted({t for s, t in self._recent if s > since})
        reset = since < 0 or since > seq or (since < oldest - 1 and since < seq)
        return {"seq": seq, "topics": [] if since < 0 else topics, "reset": reset and since >= 0}

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._subscribers.add((asyncio.get_running_loop(), queue))
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers = {s for s in self._subscribers if s[1] is not queue}

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)


hub = Hub()
investigator_cache.is_live = hub.live
