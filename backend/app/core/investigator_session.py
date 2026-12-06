"""
Investigator MFA and the dashboard session.

Login: Firebase checks the password, the backend checks that the UID is a listed investigator
and then checks a second factor. Only then does the backend issue its own signed session token.
The investigator API accepts only that token, so a Firebase ID token alone (password without the
second factor) cannot read any data.

INVESTIGATOR_MFA (backend/.env):
  totp   6-digit code from an authenticator app (secret in investigator_mfa/{uid}, made by
         setup_investigator_mfa.py). "required" is the old name for this and still works.
  email  6-digit code emailed to INVESTIGATOR_EMAIL with the backend mailer (SMTP_* settings).
         Valid 5 minutes, at most 5 tries, only a salted hash is stored
         (investigator_email_codes/{uid}, backend-only).
  off    no second factor (tests only).
Any other value is treated as totp, so a typo never switches MFA off.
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
import logging
import threading
import time

PREFIX = "vs1."                 # session token
CHALLENGE_PREFIX = "vsc1."      # password checked, email code still needed (not a session)
SESSION_SECONDS = 8 * 3600
EMAIL_CODE_SECONDS, EMAIL_RESEND_SECONDS, EMAIL_MAX_TRIES = 300, 60, 5
EMAIL_CODES = "investigator_email_codes"
logger = logging.getLogger("vishing.investigator")
MAX_FAILS, FAIL_WINDOW = 5, 15 * 60
_random_key = secrets.token_bytes(32)
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()


def investigator_email() -> str:
    """The investigator mailbox: users share with it, and email login codes go to it."""
    return os.environ.get("INVESTIGATOR_EMAIL", "investigator@vishingforensics.org").strip().lower()


def mfa_mode() -> str:
    """off, totp or email."""
    value = os.environ.get("INVESTIGATOR_MFA", "totp").strip().lower()
    if value in ("off", "email", "totp"):
        return value
    if value not in ("required", ""):
        logger.warning("INVESTIGATOR_MFA=%r is not off/totp/email; using totp", value)
    return "totp"


def mfa_required() -> bool:
    return mfa_mode() != "off"


def _key() -> bytes:
    k = os.environ.get("INVESTIGATOR_SESSION_KEY", "")
    return k.encode() if len(k) >= 32 else _random_key


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _sign(prefix: str, payload: dict) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_key(), f"{prefix}{body}".encode(), hashlib.sha256).digest())
    return f"{prefix}{body}.{sig}"


def _open(prefix: str, token: str) -> dict | None:
    if not token.startswith(prefix) or token.count(".") != 2:
        return None
    body, sig = token[len(prefix):].split(".")
    good = _b64(hmac.new(_key(), f"{prefix}{body}".encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, good):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get("exp", 0) > time.time() else None


def issue(uid: str, email: str) -> tuple[str, int]:
    token = _sign(PREFIX, {"uid": uid, "email": email, "exp": int(time.time()) + SESSION_SECONDS, "mfa": True})
    return token, SESSION_SECONDS


def check(token: str) -> dict | None:
    data = _open(PREFIX, token)
    return data if data and data.get("mfa") is True else None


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


# --------------------------------------------------------------------------- email codes
class EmailCodeError(Exception):
    """reason: wait (asked again within a minute) or send failed."""


def mask_email(email: str) -> str:
    name, _, domain = (email or "").partition("@")
    return f"{name[:2]}***@{domain}" if domain else "***"


def _code_hash(salt: str, code: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()


def send_email_code(db, uid: str, email: str, to: str) -> str:
    """Emails a new 6-digit code to `to` and returns the challenge token for the second step.
    Raises EmailCodeError('wait') or EmailCodeError('send failed')."""
    from ..api.endpoints import otp            # shared transaction helper (patched in tests)
    from ..services import mailer

    ref = db.collection(EMAIL_CODES).document(uid)
    code, salt, nonce, now = (f"{secrets.randbelow(1_000_000):06d}", secrets.token_hex(16),
                              secrets.token_urlsafe(12), time.time())

    def save(tx):
        old = ref.get(transaction=tx).to_dict() or {}
        if now - old.get("sentAt", 0) < EMAIL_RESEND_SECONDS:
            return False
        tx.set(ref, {"hash": _code_hash(salt, code), "salt": salt, "nonce": nonce, "sentAt": now,
                     "expiresAt": now + EMAIL_CODE_SECONDS, "tries": 0})
        return True

    if not otp.run_in_transaction(db, save):
        raise EmailCodeError("wait")
    try:
        mailer.send_mail(to, "Vishing Shield investigator login code",
                         f"Your investigator login code is {code}. It is valid for 5 minutes.\n"
                         "If you did not try to log in, someone knows the investigator password: change it.")
    except Exception as exc:
        logger.error("Investigator code email failed: %s", type(exc).__name__)
        ref.set({"sentAt": 0, "expiresAt": 0, "tries": 0, "hash": "", "salt": "", "nonce": ""})
        raise EmailCodeError("send failed")
    return _sign(CHALLENGE_PREFIX, {"uid": uid, "email": email, "nonce": nonce,
                                    "exp": int(now) + EMAIL_CODE_SECONDS})


def check_challenge(token: str) -> dict | None:
    return _open(CHALLENGE_PREFIX, token or "")


def check_email_code(db, uid: str, nonce: str, code: str) -> str | None:
    """None = good (the code is then used up). Otherwise: expired, too many tries, wrong code."""
    from ..api.endpoints import otp

    ref = db.collection(EMAIL_CODES).document(uid)
    code = "".join(ch for ch in (code or "") if ch.isdigit())

    def work(tx):
        data = ref.get(transaction=tx).to_dict()
        if (not data or not data.get("hash") or time.time() > data["expiresAt"]
                or not hmac.compare_digest(data.get("nonce", ""), nonce or "")):
            return "expired"                       # also: a newer code replaced this one
        if data["tries"] >= EMAIL_MAX_TRIES:
            return "too many tries"
        if hmac.compare_digest(data["hash"], _code_hash(data["salt"], code)):
            # Keeps sentAt, so the one-minute wait still applies.
            tx.set(ref, {"sentAt": data["sentAt"], "expiresAt": 0, "tries": 0, "hash": "", "salt": "", "nonce": ""})
            return None
        tx.update(ref, {"tries": data["tries"] + 1})
        return "too many tries" if data["tries"] + 1 >= EMAIL_MAX_TRIES else "wrong code"

    return otp.run_in_transaction(db, work)
