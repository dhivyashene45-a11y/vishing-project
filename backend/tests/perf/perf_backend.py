"""
The real backend (main.py) on 127.0.0.1:8012 with the real Firestore client talking to the local
Firestore EMULATOR (never the real database), for dashboard_timing.py.

  python tests/perf/perf_backend.py <emulator host:port>

Seeds synthetic data: 12 users who share with the investigator (8 accepted, 2 pending, 1 declined,
1 not sharing any more), 25 call logs each. Firebase Auth is replaced by a local table, like in the
e2e test, so Auth time is NOT part of these numbers (its round trips are still counted).
POST /perf/cache/clear empties the backend's dashboard cache (a "cold" page view).
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

EMULATOR = sys.argv[1]
BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)
# The emulator only: these must be set before any Google client is created.
os.environ["FIRESTORE_EMULATOR_HOST"] = EMULATOR
os.environ["GCLOUD_PROJECT"] = "demo-vs-perf"
os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
os.environ.update({"INVESTIGATOR_UIDS": "inv", "INVESTIGATOR_MFA": "off",
                   "INVESTIGATOR_EMAIL": "investigator@lab.test", "FIREBASE_WEB_API_KEY": "x"})

import uvicorn  # noqa: E402
from google.auth.credentials import AnonymousCredentials  # noqa: E402
from google.cloud import firestore  # noqa: E402

import app.api.endpoints.investigator as inv  # noqa: E402
import app.core.firebase as fb  # noqa: E402
import main  # noqa: E402
from app.core import timing  # noqa: E402
from app.services import investigator_cache  # noqa: E402

os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)     # main.py sets it; not used here
db = firestore.Client(project="demo-vs-perf", credentials=AnonymousCredentials())
assert db._emulator_host == EMULATOR, "not on the emulator: stop"

INV_EMAIL = "investigator@lab.test"
USERS = {"inv": INV_EMAIL, **{f"u{i:02d}": f"user{i:02d}@perf.invalid" for i in range(1, 13)}}
T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def seed():
    batch, n = db.batch(), 0
    for i in range(1, 13):
        uid = f"u{i:02d}"
        batch.set(db.collection("access_grants").document(uid), {
            "granted": i != 12, "investigatorEmail": INV_EMAIL, "updatedAt": T0, "scope": "call logs"})
        status = "accepted" if i <= 8 else "pending" if i <= 10 else "declined"
        if status != "pending":
            batch.set(db.collection("investigator_decisions").document(uid),
                      {"status": status, "decidedBy": "inv", "decidedAt": T0 + timedelta(hours=1)})
        for k in range(25):
            ai = k % 5 == 0
            batch.set(db.collection("call_logs").document(f"{uid}_{k:02d}"), {
                "ownerUid": uid, "userEmail": USERS[uid], "phone_number": f"+60123{i:02d}{k:04d}",
                "status": "High" if ai else "Low", "isSpoofed": ai, "confidenceScore": 0.9 if ai else 0.1,
                "callVerdict": "AI likely" if ai else "Human likely", "analysesCount": 10,
                "channel": "voip", "timestamp": T0 - timedelta(hours=k)})
            n += 1
            if n % 400 == 0:
                batch.commit()
                batch = db.batch()
    batch.commit()


seed()
fb._ensure_app = lambda: None
fb.decode_token = lambda t: {"uid": t[5:], "email": USERS[t[5:]], "email_verified": True}
for mod in [main, *[m for name, m in list(sys.modules.items()) if name.startswith("app.") and hasattr(m, "get_db")]]:
    mod.get_db = lambda: db


def fake_get_user(uid):
    if uid not in USERS:
        raise ValueError("no such user")
    return SimpleNamespace(uid=uid, email=USERS[uid], email_verified=True)


def fake_get_users(identifiers):
    found = [fake_get_user(x.uid) for x in identifiers if x.uid in USERS]
    return SimpleNamespace(users=found, not_found=[x for x in identifiers if x.uid not in USERS])


# No real Firebase Auth: a local table, still counted as Auth round trips by app/core/timing.py.
inv.auth.get_user = timing._timed("auth", fake_get_user)
inv.auth.get_users = timing._timed("auth", fake_get_users)
inv.requests.post = lambda *a, json=None, **k: SimpleNamespace(
    status_code=200, json=lambda: {"localId": "inv", "idToken": "good:inv", "email": INV_EMAIL, "expiresIn": "3600"})


@main.app.post("/perf/cache/clear")
def cache_clear():
    investigator_cache.clear()
    return {"cleared": True}


uvicorn.run(main.app, host="127.0.0.1", port=8012, log_level="warning")
