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


# ---------------------------------------------------------------- cases, evidence, custody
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
