"""
Real FastAPI app (main.py) on 127.0.0.1:8011 with in-memory Firestore and fake Firebase Auth: no real data,
no real mail. Used by dashboard_e2e.sh.

  python tests/e2e/fake_backend.py <mail file>

INVESTIGATOR_MFA=email: the login code is written to <mail file> instead of being emailed.
POST /e2e/quota/1 makes every Firestore call fail with RESOURCE_EXHAUSTED (as when the daily quota is used up);
/e2e/quota/0 switches it off. POST /e2e/live/<topic> pushes a dashboard event as a Firestore listener
would. These routes exist only in this test server.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))
os.chdir(BACKEND)
os.environ.update({"INVESTIGATOR_UIDS": "inv", "INVESTIGATOR_MFA": "email",
                   "INVESTIGATOR_EMAIL": "investigator@lab.test", "FIREBASE_WEB_API_KEY": "x"})

import uvicorn  # noqa: E402
from google.api_core.exceptions import ResourceExhausted  # noqa: E402

import app.api.endpoints.investigator as inv  # noqa: E402
import app.api.endpoints.otp as otp  # noqa: E402
import app.api.endpoints.sharing as sharing  # noqa: E402
import app.core.firebase as fb  # noqa: E402
import app.services.forensics as fx  # noqa: E402
import main  # noqa: E402
from fake_firestore import FakeDb  # noqa: E402

MAIL = Path(sys.argv[1])
T0 = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
USERS = {"alice": "alice@x.org", "tess": "testuser01@vs-test.invalid", "inv": "investigator@lab.test"}
db = FakeDb(call_logs={
    "voip_c1_alice": {
        "ownerUid": "alice", "userEmail": "alice@x.org", "channel": "voip", "status": "High", "isSpoofed": True,
        "confidenceScore": 0.97, "analysesCount": 12, "phone_number": "+60123456789", "callVerdict": "AI likely",
        "modelVersion": "wav2vec2-base-asv-ft-v4", "calibrationProfile": "voip", "threshold": 0.0986,
        "callStartedAt": T0, "callEndedAt": T0 + timedelta(seconds=40), "timestamp": T0 + timedelta(seconds=41),
        "alertTimeSeconds": 21.5, "preCallRisk": {"level": "medium", "reasons": ["The caller's number is not verified."]},
        "network": {"loss_pct_mean": 0.4, "loss_pct_max": 2, "mos_min": 410}, "goodSpeechSeconds": 36,
        "quietUpdates": 1, "poorAudioUpdates": 0, "callRiskScore": 0.99, "terminationReason": "AI likely: test",
        "alertRule": "median of the call, at least 20 s of good speech",
        "riskTimeline": [{"t": 4 + 2 * i, "risk": 0.5 + i / 30, "window_margin": m, "good_seconds": 4 + 2 * i,
                          "snr_db": 25, "loss": 0} for i, m in enumerate([5.1, 6.0, -1.0, 4.2, 5.5, 6.1, 3.3])]},
    "sim_1": {"ownerUid": "alice", "userEmail": "alice@x.org", "status": "Uncertain", "analysesCount": 5,
              "phone_number": "+60311112222", "timestamp": T0 - timedelta(days=1), "confidenceScore": 0.3},
    "voip_vstest001_tess": {"ownerUid": "tess", "userEmail": USERS["tess"], "channel": "voip", "status": "Low",
                            "callVerdict": "Human likely", "analysesCount": 10, "phone_number": "+447700900201",
                            "timestamp": T0 - timedelta(hours=3), "confidenceScore": 0.02, "test_seed": True},
}, access_grants={}, investigator_decisions={}, audit_log={})

# a test account shared and accepted the way seed_test_data.py does it (no audit entry)
fx.record_consent(db, "tess", USERS["tess"], True, "investigator@lab.test",
                  source="seed_test_data.py (test account)", tags={"test_seed": True})
db.store["investigator_decisions"]["tess"] = {"status": "accepted", "decidedBy": "seed_test_data.py (test account)",
                                              "decidedAt": datetime.now(timezone.utc) + timedelta(seconds=1)}  # after the consent

fb.decode_token = lambda t: {"uid": t[5:], "email": USERS[t[5:]], "email_verified": True}
# Every module that imported get_db uses the in-memory database: never the real Firestore.
for mod in [main, *[m for name, m in list(sys.modules.items())
                    if name.startswith("app.") and hasattr(m, "get_db")]]:
    mod.get_db = lambda: db
inv._account = lambda u: (USERS.get(u), u in USERS)
otp.run_in_transaction = lambda _db, work: work(_db.transaction())
inv.mailer.mail_ready = lambda: True
inv.mailer.send_mail = lambda to, subject, text: MAIL.write_text(to + " | " + text, encoding="utf-8")
inv.requests.post = lambda *a, json=None, **k: SimpleNamespace(
    status_code=200 if json["password"] == "right" else 400,
    json=lambda: {"localId": "inv", "idToken": "good:inv", "email": json["email"], "expiresIn": "3600"}
    if json["password"] == "right" else {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}})

_collection = db.collection
QUOTA = {"on": False}


def collection(name):
    if QUOTA["on"]:
        raise ResourceExhausted("Quota exceeded.")
    return _collection(name)


db.collection = collection


@main.app.post("/e2e/quota/{on}")
def quota(on: int):
    QUOTA["on"] = bool(on)
    return {"quota_exhausted": QUOTA["on"]}


@main.app.post("/e2e/live/{topic}")
def live_change(topic: str, delay: float = 1.0):
    """What a Firestore listener does on a change (the in-memory database has no listeners):
    pushes one event to every open dashboard after [delay] seconds."""
    import threading
    from app.services.live_updates import hub
    threading.Timer(delay, hub.publish, [{"topic": topic, "collection": "e2e", "changes": {"added": 1}}]).start()
    return {"scheduled": topic}


uvicorn.run(main.app, host="127.0.0.1", port=8011, log_level="warning")
