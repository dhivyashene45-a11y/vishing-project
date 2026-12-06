"""
Investigator MFA (TOTP) and the dashboard session.

Login: Firebase checks the password, the backend checks that the UID is a listed investigator
and checks a 6-digit code from an authenticator app (secret in investigator_mfa/{uid}, which
no client can read). Only then does the backend issue its own signed session token. The
investigator API accepts only that token, so a Firebase ID token alone (password without the
code) cannot read any data.

INVESTIGATOR_MFA=off switches this off (tests, or before setup_investigator_mfa.py was run).
INVESTIGATOR_SESSION_KEY: signing key. If it is not set, a random key is made at start-up,
so sessions end when the backend restarts.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

PREFIX = "vs1."
SESSION_SECONDS = 8 * 3600
MAX_FAILS, FAIL_WINDOW = 5, 15 * 60
_random_key = secrets.token_bytes(32)
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()


def mfa_required() -> bool:
    return os.environ.get("INVESTIGATOR_MFA", "required").strip().lower() != "off"


def _key() -> bytes:
    k = os.environ.get("INVESTIGATOR_SESSION_KEY", "")
    return k.encode() if len(k) >= 32 else _random_key


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def issue(uid: str, email: str) -> tuple[str, int]:
    body = _b64(json.dumps({"uid": uid, "email": email, "exp": int(time.time()) + SESSION_SECONDS,
                            "mfa": True}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())
    return f"{PREFIX}{body}.{sig}", SESSION_SECONDS


def check(token: str) -> dict | None:
    if not token.startswith(PREFIX) or token.count(".") != 2:
        return None
    body, sig = token[len(PREFIX):].split(".")
    good = _b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, good):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return None
    return data if data.get("exp", 0) > time.time() else None


def too_many_fails(uid: str) -> bool:
    with _lock:
        recent = [t for t in _fails.get(uid, []) if time.time() - t < FAIL_WINDOW]
        _fails[uid] = recent
        return len(recent) >= MAX_FAILS


def failed(uid: str) -> None:
    with _lock:
        _fails.setdefault(uid, []).append(time.time())


def verify_code(db, uid: str, code: str) -> str | None:
    """None = good. Otherwise the reason. A code can be used only once."""
    import pyotp

    snap = db.collection("investigator_mfa").document(uid).get()
    data = (snap.to_dict() or {}) if snap.exists else {}
    if not data.get("secret"):
        return "not enrolled"
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    totp = pyotp.TOTP(data["secret"])
    now = int(time.time())
    for drift in (0, -30, 30):
        if hmac.compare_digest(totp.at(now + drift), code):
            step = (now + drift) // 30
            if step <= int(data.get("last_step", -1)):
                return "code already used"
            db.collection("investigator_mfa").document(uid).update({"last_step": step})
            return None
    return "wrong code"
