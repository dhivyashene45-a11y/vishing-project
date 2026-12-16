"""Cases, evidence hashes, custody/audit/consent chains, MFA sessions, report and export."""
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from fastapi.testclient import TestClient

import app.api.endpoints.investigator as inv
import app.api.endpoints.sharing as sharing
import app.core.firebase as fb
import app.core.investigator_session as sess
import main
from app.services import forensics as fx
from fake_firestore import FakeDb

client = TestClient(main.app)
USERS = {"alice": "alice@x.org", "bob": "bob@x.org", "inv": "vishingshield.forensics@gmail.com"}
T0 = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
VOIP_LOG = {
    "ownerUid": "alice", "userEmail": "alice@x.org", "channel": "voip", "status": "High", "isSpoofed": True,
    "confidenceScore": 0.97, "analysesCount": 12, "phone_number": "+60123456789", "callVerdict": "AI likely",
    "modelVersion": "wav2vec2-base-asv-ft-v4", "calibrationProfile": "voip", "threshold": 0.0986,
    "callStartedAt": T0, "callEndedAt": T0 + timedelta(seconds=40), "timestamp": T0 + timedelta(seconds=41),
    "alertTimeSeconds": 21.5, "preCallRisk": {"level": "medium", "reasons": ["The caller's number is not verified."]},
    "network": {"loss_pct_mean": 0.4, "loss_pct_max": 2}, "goodSpeechSeconds": 36,
    "riskTimeline": [{"t": 4 + 2 * i, "risk": 0.9, "window_margin": m, "snr_db": 25, "loss": 0}
                     for i, m in enumerate([5.1, 6.0, -1.0, 4.2, 5.5])],
}


@pytest.fixture(autouse=True)
def world(monkeypatch):
    db = FakeDb(call_logs={"a1": dict(VOIP_LOG), "b1": {"ownerUid": "bob", "userEmail": "bob@x.org", "status": "Normal",
                                                         "analysesCount": 3}},
                access_grants={}, investigator_decisions={})

    def decode(token):
        if not token.startswith("good:"):
            raise ValueError
        uid = token[5:]
        return {"uid": uid, "email": USERS[uid], "email_verified": True}
    monkeypatch.setattr(fb, "decode_token", decode)
    for mod in (main, inv, sharing):
        monkeypatch.setattr(mod, "get_db", lambda: db)
    monkeypatch.setattr(inv, "_account", lambda u: (USERS.get(u), u in USERS))
    monkeypatch.setenv("INVESTIGATOR_UIDS", "inv")
    monkeypatch.setenv("INVESTIGATOR_MFA", "off")
    return db


INV = {"Authorization": "Bearer good:inv"}


def share_and_accept(uid="alice"):
    assert client.post("/api/v1/sharing", json={"granted": True}, headers={"Authorization": f"Bearer good:{uid}"}).status_code == 200
    assert client.post(f"/api/v1/investigator/requests/{uid}/decision", json={"status": "accepted"}, headers=INV).status_code == 200


# ---------------------------------------------------------------- consent and decisions
def test_sharing_goes_through_the_backend_with_a_history(world):
    alice = {"Authorization": "Bearer good:alice"}
    assert client.get("/api/v1/sharing", headers=alice).json()["granted"] is False
    on = client.post("/api/v1/sharing", json={"granted": True}, headers=alice).json()
    assert on["granted"] and on["decision"] == "pending" and on["investigatorEmail"] == USERS["inv"]
    client.post("/api/v1/sharing", json={"granted": False}, headers=alice)
    hist = fx.consent_history(world, "alice")
    assert [e["granted"] for e in hist["events"]] == [True, False] and hist["chain"]["ok"]
    assert hist["events"][1]["scope"] == []


def test_sharing_again_after_a_rejection_is_a_new_request(world):
    alice = {"Authorization": "Bearer good:alice"}
    client.post("/api/v1/sharing", json={"granted": True}, headers=alice)
    client.post("/api/v1/investigator/requests/alice/decision", json={"status": "rejected"}, headers=INV)
    world.store["access_grants"]["alice"]["updatedAt"] -= timedelta(seconds=5)       # shared before the decision
    assert client.get("/api/v1/sharing", headers=alice).json()["decision"] == "rejected"
    client.post("/api/v1/sharing", json={"granted": True}, headers=alice)          # shares again
    assert client.get("/api/v1/sharing", headers=alice).json()["decision"] == "pending"
    assert client.get("/api/v1/investigator/requests", headers=INV).json()[0]["status"] == "pending"


def test_include_test_data_filter(world):
    """Test accounts (seed_test_data.py, test_seed) are shown by default and left out with include_test=false."""
    share_and_accept("alice")
    actor = {"uid": "seed_test_data", "email": "seed_test_data.py (test account)"}
    fx.record_consent(world, "bob", "bob@x.org", True, USERS["inv"], source=actor["email"], tags={"test_seed": True})
    world.store["investigator_decisions"]["bob"] = {"status": "accepted", "decidedBy": actor["email"],
                                                    "decidedAt": datetime.now(timezone.utc) + timedelta(seconds=1)}
    world.store["call_logs"]["b1"]["test_seed"] = True
    case = fx.open_case(world, actor, "bob", "bob@x.org", "b1", world.store["call_logs"]["b1"])
    world.collection("cases").document(case["case_id"]).update({"test_seed": True})
    assert fx.consent_history(world, "bob")["events"][0]["source"] == actor["email"]
    assert world.store["access_grants"]["bob"]["test_seed"] is True

    def ids(path, key="doc_id"):
        return sorted(x[key] for x in client.get(path, headers=INV).json())
    assert ids("/api/v1/investigator/requests") == ["alice", "bob"]
    assert ids("/api/v1/investigator/requests?include_test=false") == ["alice"]
    assert ids("/api/v1/investigator/calls") == ["a1", "b1"]
    assert ids("/api/v1/investigator/calls?include_test=false") == ["a1"]
    rows = {r["doc_id"]: r for r in client.get("/api/v1/investigator/calls", headers=INV).json()}
    assert rows["b1"]["test_seed"] is True and rows["a1"]["test_seed"] is False
    assert ids("/api/v1/investigator/cases", "case_id") == [case["case_id"]]
    assert ids("/api/v1/investigator/cases?include_test=false", "case_id") == []
    # the seed actor's custody entries; no audit entries written by the seed itself
    assert {e["by"] for e in fx.custody_entries(world, case["case_id"])["entries"]} == {actor["email"]}
    assert not any(e["investigator"] == actor["email"] for e in world.store.get("audit_log", {}).values())


def test_test_seed_calls_never_reach_evaluation(monkeypatch):
    from app.services import voip_eval
    monkeypatch.setattr(voip_eval, "read_label", lambda _cid: pytest.fail("test_seed call was read for evaluation"))
    voip_eval.save_result("vstest001", {"test_seed": True, "callerUid": "x", "calleeUid": "y"}, "y", None, {}, "High")


# ---------------------------------------------------------------- cases, evidence, custody
def test_sharing_with_an_old_investigator_address(world):
    """INVESTIGATOR_EMAIL changed: old grants stay as consented, are flagged, and only the user re-points them."""
    alice = {"Authorization": "Bearer good:alice"}
    world.store["access_grants"]["alice"] = {"granted": True, "investigatorEmail": "old@lab.org",
                                             "userEmail": "alice@x.org", "scope": fx.CONSENT_SCOPE}
    st = client.get("/api/v1/sharing", headers=alice).json()
    assert st["outdated"] is True and st["investigatorEmail"] == "old@lab.org"
    assert st["currentInvestigatorEmail"] == USERS["inv"] and st["decision"] == "none"
    assert client.get("/api/v1/investigator/requests", headers=INV).json() == []    # new address sees nothing
    client.post("/api/v1/sharing", json={"granted": False}, headers=alice)
    st = client.post("/api/v1/sharing", json={"granted": True}, headers=alice).json()
    assert st["outdated"] is False and st["investigatorEmail"] == USERS["inv"] and st["decision"] == "pending"
    assert [r["doc_id"] for r in client.get("/api/v1/investigator/requests", headers=INV).json()] == ["alice"]


def test_case_evidence_verify_and_custody(world):
    share_and_accept()
    detail = client.get("/api/v1/investigator/calls/a1", headers=INV).json()
    kinds = [e["kind"] for e in detail["analysis"]["timeline"]]
    assert kinds[:2] == ["pre-call risk", "call start"] and "alert" in kinds and "call end" in kinds
    assert detail["analysis"]["explanation"]["windows_ai_side"] == 4
    assert client.get("/api/v1/investigator/calls/b1", headers=INV).status_code == 404    # bob does not share

    case = client.post("/api/v1/investigator/cases", json={"call_log_id": "a1", "title": "Bank scam"}, headers=INV).json()
    cid = case["case_id"]
    assert cid.startswith("VS-") and case["status"] == "open" and case["investigator"] == USERS["inv"]
    ev = client.get(f"/api/v1/investigator/cases/{cid}", headers=INV).json()["evidence"][0]
    assert len(ev["sha256"]) == 64
    verify = lambda: client.post(f"/api/v1/investigator/cases/{cid}/evidence/{ev['id']}/verify", headers=INV).json()
    assert verify()["status"] == "match"
    world.store["call_logs"]["a1"]["confidenceScore"] = 0.1                          # someone edits the log
    assert verify()["status"] == "modified"

    assert client.post(f"/api/v1/investigator/cases/{cid}/notes", json={"text": "Called bank"}, headers=INV).status_code == 200
    assert client.post(f"/api/v1/investigator/cases/{cid}/status", json={"status": "closed"}, headers=INV).json()["status"] == "closed"
    data = client.get(f"/api/v1/investigator/cases/{cid}", headers=INV).json()
    actions = [e["action"] for e in data["custody"]["entries"]]
    assert actions[:2] == ["case opened", "evidence acquired"] and "hash verified" in actions
    assert data["custody"]["chain"]["ok"] and data["notes"][0]["text"] == "Called bank"

    # tampering with a custody entry breaks the chain at that entry
    first = sorted(world.store["custody"])[1]
    world.store["custody"][first]["by"] = "someone else"
    assert fx.custody_entries(world, cid)["chain"] == {"ok": False, "broken_at": 2, "entries": len(actions)}

    # no delete route exists for any forensic record
    assert client.delete(f"/api/v1/investigator/cases/{cid}", headers=INV).status_code == 405


def test_access_stops_when_consent_is_withdrawn(world):
    share_and_accept()
    cid = client.post("/api/v1/investigator/cases", json={"call_log_id": "a1"}, headers=INV).json()["case_id"]
    client.post("/api/v1/sharing", json={"granted": False}, headers={"Authorization": "Bearer good:alice"})
    assert client.get(f"/api/v1/investigator/cases/{cid}", headers=INV).status_code == 403
    assert client.get(f"/api/v1/investigator/cases/{cid}/report.pdf", headers=INV).status_code == 403
    assert any(e["action"] == "access refused" for e in fx.audit_entries(world)["entries"])


def test_report_and_export_have_hashes(world):
    share_and_accept()
    cid = client.post("/api/v1/investigator/cases", json={"call_log_id": "a1"}, headers=INV).json()["case_id"]
    r = client.get(f"/api/v1/investigator/cases/{cid}/report.pdf", headers=INV)
    assert r.status_code == 200 and r.content[:4] == b"%PDF" and len(r.headers["X-Report-SHA256"]) == 64
    custody = fx.custody_entries(world, cid)["entries"]
    assert custody[-1]["action"] == "report generated" and custody[-1]["item_hash"] == r.headers["X-Report-SHA256"]

    z = client.get(f"/api/v1/investigator/export?case_id={cid}", headers=INV)
    files = zipfile.ZipFile(io.BytesIO(z.content))
    manifest = json.loads(files.read("manifest.json"))
    import hashlib
    for name, info in manifest["files"].items():
        assert hashlib.sha256(files.read(name)).hexdigest() == info["sha256"]
    assert {"calls.csv", "calls.json", "custody.json"} <= set(manifest["files"])
    actions = [e["action"] for e in fx.audit_entries(world)["entries"]]
    assert "export report" in actions and "export data" in actions and fx.audit_entries(world)["chain"]["ok"]


def test_explanation_flags_a_verdict_that_rests_on_one_window():
    log = {"riskTimeline": [{"t": t, "window_margin": m} for t, m in [(4, 0.1), (6, -0.2), (8, 0.3)]]}
    ex = fx.explanation(log)
    assert ex["verdict_flips"] > 0 and "weak evidence" in ex["text"]
    assert fx.explanation({"riskTimeline": [{"t": 4}]}) is None


# ---------------------------------------------------------------- MFA
def test_mfa_session(world, monkeypatch):
    monkeypatch.setenv("INVESTIGATOR_MFA", "required")
    assert client.get("/api/v1/investigator/cases", headers=INV).status_code == 403     # Firebase token alone
    assert client.get("/api/v1/investigator/cases", headers={"Authorization": "Bearer vs1.bad.sig"}).status_code == 401
    token, _ = sess.issue("inv", USERS["inv"])
    assert client.get("/api/v1/investigator/cases", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    other, _ = sess.issue("alice", USERS["alice"])                                         # signed, but not an investigator
    assert client.get("/api/v1/investigator/cases", headers={"Authorization": f"Bearer {other}"}).status_code == 403


def test_totp_codes(world):
    assert sess.verify_code(world, "inv", "123456") == "not enrolled"
    secret = pyotp.random_base32()
    world.store["investigator_mfa"] = {"inv": {"secret": secret, "last_step": -1}}
    code = pyotp.TOTP(secret).now()
    assert sess.verify_code(world, "inv", "000000" if code != "000000" else "111111") == "wrong code"
    assert sess.verify_code(world, "inv", code) is None
    assert sess.verify_code(world, "inv", code) == "code already used"


def test_call_list_is_cached_but_access_changes_show_at_once(world):
    """The dashboard list is served from a 30 s cache; fresh=true, sharing and decisions bypass it."""
    share_and_accept("alice")
    calls = lambda q="": sorted(r["doc_id"] for r in client.get("/api/v1/investigator/calls" + q, headers=INV).json())
    assert calls() == ["a1"]
    world.store["call_logs"]["a2"] = dict(VOIP_LOG)          # written straight to Firestore (no invalidation)
    assert calls() == ["a1"]                                  # cached
    assert calls("?fresh=true") == ["a1", "a2"]               # manual refresh reads Firestore
    # Opening a call never uses the cache.
    assert client.get("/api/v1/investigator/calls/a2", headers=INV).status_code == 200
    # Withdrawing consent empties the list at once, not after 30 s.
    client.post("/api/v1/sharing", json={"granted": False}, headers={"Authorization": "Bearer good:alice"})
    assert calls() == []
    assert client.get("/api/v1/investigator/calls/a1", headers=INV).status_code == 404


# ---------------------------------------------------------------- Firestore reads (Spark quota)
def _count_reads(monkeypatch):
    """Counts documents read through the fake Firestore (queries: documents returned, at least 1)."""
    import fake_firestore
    n = {"call_logs": 0, "all": 0}
    stream = fake_firestore.Query.stream

    def counted(self, transaction=None):
        got = list(stream(self, transaction))
        n["all"] += max(len(got), 1)
        if self.name == "call_logs":
            n["call_logs"] += max(len(got), 1)
        return iter(got)
    monkeypatch.setattr(fake_firestore.Query, "stream", counted)
    return n


def _listener_change(kind, doc_id, data):
    from types import SimpleNamespace
    from fake_firestore import Snap
    return SimpleNamespace(type=SimpleNamespace(name=kind), document=Snap(doc_id, data))


def test_new_call_logs_reach_the_cached_list_without_reading_every_log(world, monkeypatch):
    from app.services import investigator_cache
    share_and_accept("alice")
    calls = lambda: [r["doc_id"] for r in client.get("/api/v1/investigator/calls", headers=INV).json()]
    assert calls() == ["a1"]
    reads = _count_reads(monkeypatch)
    later = VOIP_LOG | {"timestamp": T0 + timedelta(hours=1)}
    investigator_cache.changed("call_logs", [_listener_change("ADDED", "a2", later),
                                             _listener_change("ADDED", "b2", {"ownerUid": "bob"})])
    assert calls() == ["a2", "a1"]                       # newest first; bob does not share
    investigator_cache.changed("call_logs", [_listener_change("REMOVED", "a1", VOIP_LOG)])
    assert calls() == ["a2"]
    assert reads["call_logs"] == 0                       # applied in place, nothing read again


def test_opening_a_call_reads_that_log_only(world, monkeypatch):
    share_and_accept("alice")
    old = {k: v for k, v in VOIP_LOG.items() if k != "ownerUid"}     # saved before ownerUid existed
    world.store["call_logs"]["old1"] = old
    world.store["call_logs"]["b1"]["userEmail"] = "bob@x.org"
    reads = _count_reads(monkeypatch)
    assert client.get("/api/v1/investigator/calls/a1", headers=INV).status_code == 200
    assert client.get("/api/v1/investigator/calls/old1", headers=INV).status_code == 200   # matched by email
    assert client.get("/api/v1/investigator/calls/b1", headers=INV).status_code == 404     # bob does not share
    assert client.get("/api/v1/investigator/calls/nope", headers=INV).status_code == 404
    assert reads["call_logs"] == 0                       # no query over the call logs, only document reads


def test_case_list_is_cached_and_a_case_action_shows_at_once(world, monkeypatch):
    share_and_accept("alice")
    ids = lambda: [c["case_id"] for c in client.get("/api/v1/investigator/cases", headers=INV).json()]
    assert ids() == []
    world.store.setdefault("cases", {})["VS-2026-9999"] = {"title": "x", "user_uid": "alice", "status": "open",
                                                          "created_at": "2026-12-01T00:00:00Z"}
    reads = _count_reads(monkeypatch)
    assert ids() == []                                    # from memory (60 s)
    assert reads["all"] == 0
    cid = client.post("/api/v1/investigator/cases", json={"call_log_id": "a1"}, headers=INV).json()["case_id"]
    assert sorted(ids()) == sorted([cid, "VS-2026-9999"])  # the new case dropped the cached list
