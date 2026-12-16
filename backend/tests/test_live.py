"""Real-time dashboard: Firestore listener events, cache clearing, and the SSE stream."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api.endpoints.live as live_ep
import app.core.firebase as fb
import main
from app.services import investigator_cache, live_updates


def change(kind, data=None, doc_id="d1"):
    return SimpleNamespace(type=SimpleNamespace(name=kind),
                           document=SimpleNamespace(id=doc_id, to_dict=lambda: dict(data or {})))


class FakeWatch:
    is_active = True

    def unsubscribe(self):
        self.is_active = False


class FakeQuery:
    def __init__(self, name, log):
        self.name, self.log = name, log

    def where(self, filter=None):
        self.log.append((self.name, "where", filter.field_path, filter.op_string))
        return self

    def on_snapshot(self, callback):
        self.log.append((self.name, "listen"))
        return FakeWatch()


class FakeDb:
    def __init__(self):
        self.log = []

    def collection(self, name):
        return FakeQuery(name, self.log)


def test_one_listener_per_collection_and_logs_only_new_entries():
    hub, db = live_updates.Hub(), FakeDb()
    hub.start(db)
    hub.start(db)                                           # second dashboard: no new listeners
    listened = [x[0] for x in db.log if x[1] == "listen"]
    assert sorted(listened) == sorted(live_updates.COLLECTIONS)
    assert ("audit_log", "where", "at", ">=") in db.log and ("custody", "where", "at", ">=") in db.log
    # call logs from just before the start (server timestamp), not the whole collection
    assert ("call_logs", "where", "timestamp", ">=") in db.log
    assert not hub.live()                                   # no first snapshots yet
    for name in live_updates.COLLECTIONS:
        hub.on_snapshot(name, [])
    assert hub.live()
    hub.stop()
    assert not hub.live()


def test_change_clears_the_cache_and_reaches_every_dashboard():
    hub = live_updates.Hub()

    async def run():
        q1, q2 = hub.subscribe(), hub.subscribe()
        hub.on_snapshot("call_logs", [change("ADDED")])     # first snapshot: current state, no event
        investigator_cache.put("k", 1)
        hub.on_snapshot("call_logs", [change("ADDED"), change("MODIFIED"), change("ADDED")])
        e1 = await asyncio.wait_for(q1.get(), 1)
        e2 = await asyncio.wait_for(q2.get(), 1)
        hub.unsubscribe(q1)
        hub.on_snapshot("call_logs", [change("REMOVED")])
        return e1, e2, q1.qsize(), await asyncio.wait_for(q2.get(), 1)

    e1, e2, left, e3 = asyncio.run(run())
    assert e1 == e2 == {"topic": "calls", "collection": "call_logs", "changes": {"added": 2, "modified": 1}, "seq": 1}
    assert investigator_cache.get("k") is None
    assert left == 0 and e3["changes"] == {"removed": 1}


def test_events_carry_no_document_data():
    hub = live_updates.Hub()
    secret = SimpleNamespace(type=SimpleNamespace(name="ADDED"),
                             document=SimpleNamespace(to_dict=lambda: {"phone_number": "+60123456789"}))

    async def run():
        q = hub.subscribe()
        hub.on_snapshot("call_logs", [])
        hub.on_snapshot("call_logs", [secret])
        return await asyncio.wait_for(q.get(), 1)

    assert "+60123456789" not in json.dumps(asyncio.run(run()))


def test_cache_lives_longer_only_while_the_listeners_run(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(investigator_cache.time, "monotonic", lambda: t[0])
    investigator_cache.put("k", 1)
    t[0] += 60
    monkeypatch.setattr(investigator_cache, "is_live", lambda: True)
    assert investigator_cache.get("k") == 1
    monkeypatch.setattr(investigator_cache, "is_live", lambda: False)
    assert investigator_cache.get("k") is None


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(fb, "decode_token", lambda t: {"uid": t[5:], "email": "inv@x.org", "email_verified": True})
    monkeypatch.setenv("INVESTIGATOR_UIDS", "inv")
    monkeypatch.setenv("INVESTIGATOR_MFA", "off")
    monkeypatch.setattr(live_ep, "get_db", lambda: FakeDb())
    hub = live_updates.Hub()
    monkeypatch.setattr(live_ep, "hub", hub)
    monkeypatch.setattr(live_ep, "MAX_SECONDS", 0.6)
    monkeypatch.setattr(live_ep, "PING_SECONDS", 0.2)
    return TestClient(main.app), hub


def test_sse_stream_needs_an_investigator(client):
    c, _ = client
    assert c.get("/api/v1/investigator/events").status_code == 401
    assert c.get("/api/v1/investigator/events", headers={"Authorization": "Bearer good:alice"}).status_code == 403


def test_sse_stream_says_hello_and_pings(client):
    c, hub = client
    with c.stream("GET", "/api/v1/investigator/events", headers={"Authorization": "Bearer good:inv"}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        text = "".join(r.iter_text())
    assert text.startswith("retry: 5000")
    assert 'event: hello\ndata: {"live": false}' in text
    assert "event: ping" in text
    assert hub.subscriber_count() == 0                      # unsubscribed when the stream ended


def test_changes_since_comes_from_memory():
    hub = live_updates.Hub()
    first = hub.changes_since(-1)                           # first check: only the current position
    assert first == {"seq": 0, "topics": [], "reset": False}
    hub.publish({"topic": "calls"})
    hub.publish({"topic": "blocklist"})
    hub.publish({"topic": "calls"})
    assert hub.changes_since(0) == {"seq": 3, "topics": ["blocklist", "calls"], "reset": False}
    assert hub.changes_since(2) == {"seq": 3, "topics": ["calls"], "reset": False}
    assert hub.changes_since(3) == {"seq": 3, "topics": [], "reset": False}
    assert hub.changes_since(9)["reset"] is True            # backend restarted: seq went back


def test_changes_since_too_old_asks_for_a_reload(monkeypatch):
    monkeypatch.setattr(live_updates, "RECENT", 2)
    hub = live_updates.Hub()
    for _ in range(5):
        hub.publish({"topic": "audit"})
    assert hub.changes_since(1)["reset"] is True            # changes 2-3 are no longer in memory
    assert hub.changes_since(3) == {"seq": 5, "topics": ["audit"], "reset": False}


def test_changes_endpoint_needs_an_investigator_and_reads_no_documents(client):
    c, hub = client
    assert c.get("/api/v1/investigator/changes").status_code == 401
    assert c.get("/api/v1/investigator/changes", headers={"Authorization": "Bearer good:alice"}).status_code == 403
    hub.publish({"topic": "calls", "collection": "call_logs", "changes": {"added": 1}})
    r = c.get("/api/v1/investigator/changes?since=0", headers={"Authorization": "Bearer good:inv"})
    assert r.status_code == 200
    assert r.json() == {"seq": 1, "topics": ["calls"], "reset": False, "live": False}


def test_view_records_do_not_make_open_tabs_reload():
    """Every page view writes an audit (or custody) record. Passing those on made each open tab
    reload itself every 20 s and read every shared call log again."""
    hub = live_updates.Hub()
    hub.on_snapshot("audit_log", [])                                    # first snapshot
    hub.on_snapshot("custody", [])
    investigator_cache.put(("overview", "x"), 1)
    hub.on_snapshot("audit_log", [change("ADDED", {"action": "view call list"}),
                                  change("ADDED", {"action": "view case"}, "d2")])
    hub.on_snapshot("custody", [change("ADDED", {"action": "case viewed"})])
    assert hub.changes_since(0) == {"seq": 0, "topics": [], "reset": False}
    assert investigator_cache.get(("overview", "x")) == 1              # audit/custody feed no list
    hub.on_snapshot("audit_log", [change("ADDED", {"action": "number blocked"})])
    assert hub.changes_since(0)["topics"] == ["audit"]                  # a real action is passed on


def test_a_change_drops_only_the_lists_it_feeds():
    investigator_cache.put(("overview", "x"), 1)
    investigator_cache.put(("cases", "x"), 2)
    investigator_cache.put(("blocklist", "x"), 3)
    investigator_cache.changed("scam_numbers", [change("MODIFIED")])
    assert investigator_cache.get(("blocklist", "x")) is None
    assert investigator_cache.get(("overview", "x")) == 1 and investigator_cache.get(("cases", "x")) == 2
    investigator_cache.changed("access_grants", [change("MODIFIED")])
    assert investigator_cache.get(("overview", "x")) is None and investigator_cache.get(("cases", "x")) is None


def test_a_list_read_during_a_change_is_not_kept():
    v = investigator_cache.version()
    investigator_cache.changed("call_logs", [change("ADDED")])          # arrives while the list is read
    assert investigator_cache.put(("overview", "y"), [1], if_version=v) == [1]
    assert investigator_cache.get(("overview", "y")) is None
