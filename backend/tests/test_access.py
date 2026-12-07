"""Who can see what: own logs, investigator access, login codes, no server file reading."""
import re

import pytest
from fastapi.testclient import TestClient

import app.api.endpoints.investigator as inv
import app.api.endpoints.otp as otp
import app.core.firebase as fb
import main
from app.services import investigator_cache
from app.services.call_logs import to_row
from fake_firestore import FakeDb, Tx

client = TestClient(main.app)
USERS = {"alice": "alice@x.org", "bob": "bob@x.org", "inv": "inv@x.org"}
UNVERIFIED = {"mallory": "alice@x.org"}
INV = {"Authorization": "Bearer good:inv"}


def as_user(uid):
    return {"Authorization": f"Bearer good:{uid}"}


@pytest.fixture(autouse=True)
def world(monkeypatch):
    db = FakeDb(
        call_logs={
            "a-new": {"ownerUid": "alice", "userEmail": "alice@x.org", "status": "High", "isSpoofed": True,
                      "confidenceScore": 0.9, "analysesCount": 4},
            "a-old": {"userEmail": "alice@x.org", "status": "Normal", "analysesCount": 3, "confidenceScore": 0.2},
            "b-new": {"ownerUid": "bob", "userEmail": "bob@x.org", "status": "Normal"},
            "orphan": {"userEmail": "", "status": "High"},
        },
        access_grants={}, investigator_decisions={}, email_otps={})

    def decode(token):
        uid = token[5:]
        if not token.startswith("good:"):
            raise ValueError
        if uid in UNVERIFIED:
            return {"uid": uid, "email": UNVERIFIED[uid], "email_verified": False}
        return {"uid": uid, "email": USERS[uid], "email_verified": True}
    monkeypatch.setattr(fb, "decode_token", decode)
    for mod in (main, inv, otp):
        monkeypatch.setattr(mod, "get_db", lambda: db)
    monkeypatch.setattr(inv, "_account", lambda u: (USERS[u], True) if u in USERS else (UNVERIFIED.get(u), False))
    monkeypatch.setattr(otp, "run_in_transaction", lambda _db, work: work(Tx()))
    monkeypatch.setenv("INVESTIGATOR_UIDS", "inv")
    monkeypatch.setenv("INVESTIGATOR_MFA", "off")        # MFA itself: tests/test_forensics.py
    return db


def grant(db, uid, granted=True, to="inv@x.org"):
    """Stands in for fx.record_consent, which also empties the dashboard cache."""
    db.store["access_grants"][uid] = {"granted": granted, "investigatorEmail": to, "userEmail": USERS.get(uid)}
    investigator_cache.clear()


def ids(resp):
    return sorted(x["doc_id"] for x in resp.json())


# ---------------------------------------------------------------- own logs
def test_call_logs_only_own():
    assert client.get("/api/v1/call-logs").status_code == 401
    assert ids(client.get("/api/v1/call-logs", headers=as_user("alice"))) == ["a-new", "a-old"]
    # the old ?user_email= trick no longer does anything
    assert ids(client.get("/api/v1/call-logs?user_email=alice@x.org", headers=as_user("bob"))) == ["b-new"]


def test_unverified_email_cannot_claim_old_logs():
    assert ids(client.get("/api/v1/call-logs", headers=as_user("mallory"))) == []


def test_audio_path_is_gone(tmp_path):
    f = tmp_path / "secret.wav"
    f.write_bytes(b"x")
    assert client.post("/api/v1/calls/analyze", data={"audio_path": str(f)}).status_code == 422


# ---------------------------------------------------------------- investigator
@pytest.mark.parametrize("path", ["requests", "calls", "model"])
def test_only_investigators(path):
    assert client.get(f"/api/v1/investigator/{path}").status_code == 401
    assert client.get(f"/api/v1/investigator/{path}", headers=as_user("alice")).status_code == 403


def test_grant_and_acceptance_are_both_needed(world):
    calls = lambda: ids(client.get("/api/v1/investigator/calls", headers=INV))
    decide = lambda uid: client.post(f"/api/v1/investigator/requests/{uid}/decision",
                                     json={"status": "accepted"}, headers=INV).status_code
    assert calls() == [] and decide("alice") == 404          # the user has not granted
    grant(world, "alice")
    assert calls() == []                                      # granted, not accepted yet
    req = client.get("/api/v1/investigator/requests", headers=INV).json()
    assert req[0]["status"] == "pending" and req[0]["totalCalls"] == 0
    assert decide("alice") == 200
    assert calls() == ["a-new", "a-old"]                      # never bob's, never the orphan log
    grant(world, "alice", granted=False)
    assert calls() == []                                      # withdrawn: access ends at once


def test_grant_to_someone_else_is_ignored(world):
    grant(world, "alice", to="other@x.org")
    world.store["investigator_decisions"]["alice"] = {"status": "accepted"}
    assert ids(client.get("/api/v1/investigator/calls", headers=INV)) == []


def test_unverified_account_cannot_share_someone_elses_logs(world):
    grant(world, "mallory")
    world.store["investigator_decisions"]["mallory"] = {"status": "accepted"}
    assert ids(client.get("/api/v1/investigator/calls", headers=INV)) == []


@pytest.mark.parametrize("log,verdict,risk", [
    ({"status": "High", "isSpoofed": True, "confidenceScore": 0.9}, "SPOOF", 90.0),
    ({"status": "Normal", "confidenceScore": 0.6, "analysesCount": 5}, "AUTHENTIC", 60.0),
    ({"status": "Normal", "confidenceScore": 0.0}, "NOT ANALYSED", None),
    ({"status": "High", "isSpoofed": True, "confidenceScore": 0.95,
      "terminationReason": "Blocked by user blacklist rule"}, "BLOCKED", None),
    ({"isSpoofed": True, "confidenceScore": 0.91, "audioAnalysis": {}}, "SIMULATED", None),
    ({"status": "High"}, "SPOOF", None),
])
def test_rows_are_honest(log, verdict, risk):
    row = to_row({"doc_id": "abc", **log})
    assert (row["verdict"], row["risk"], row["audio_hash"], row["duration"]) == (verdict, risk, None, None)
    assert row["is_spoofed"] == (verdict == "SPOOF")


# ---------------------------------------------------------------- login codes
@pytest.fixture
def mail(monkeypatch):
    sent, verified = [], []
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    monkeypatch.setattr(otp.mailer, "send_mail", lambda to, _s, text: sent.append((to, text)))
    monkeypatch.setattr(otp, "mark_verified", verified.append)
    return sent, verified


def send(uid):
    return client.post("/api/v1/otp/send", headers=as_user(uid))


def verify(uid, code):
    return client.post("/api/v1/otp/verify", json={"otp": code}, headers=as_user(uid)).status_code


def test_otp_flow(mail, world):
    sent, verified = mail
    assert client.post("/api/v1/otp/send").status_code == 401
    r = send("alice")
    assert r.json() == {"success": True}                      # the code is not in the answer
    to, text = sent[0]
    code = re.search(r"[0-9]{6}", text).group()
    assert to == "alice@x.org" and code not in str(world.store["email_otps"])
    assert send("alice").status_code == 429
    assert verify("bob", code) == 400                         # someone else's code
    assert verify("alice", code) == 200 and verified == ["alice"]
    assert verify("alice", code) == 400                       # works once
    assert send("alice").status_code == 429                   # still has to wait


def test_otp_locks_after_five_wrong_tries(mail):
    sent, verified = mail
    send("alice")
    code = re.search(r"[0-9]{6}", sent[0][1]).group()
    wrong = "000000" if code != "000000" else "111111"
    assert [verify("alice", wrong) for _ in range(5)] == [400] * 5
    assert verify("alice", code) == 429 and verified == []


def test_otp_expires(mail, world):
    sent, _ = mail
    send("alice")
    world.store["email_otps"]["alice"]["expiresAt"] = 0
    assert verify("alice", re.search(r"[0-9]{6}", sent[0][1]).group()) == 400


def test_otp_without_mail_setup(monkeypatch):
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    assert send("alice").status_code == 503
