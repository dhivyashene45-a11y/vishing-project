"""Firebase helpers: checking ID tokens and reading Firestore."""
import os
import threading
from typing import Optional

import firebase_admin
from fastapi import Header, HTTPException
from firebase_admin import auth, firestore

_lock = threading.Lock()

# Shown to users (HTTP 503) when Firestore refuses a request because the daily quota is used up.
QUOTA_MESSAGE = "Daily database quota reached, try again later"


def _ensure_app() -> None:
    with _lock:
        if not firebase_admin._apps:
            firebase_admin.initialize_app()       # uses GOOGLE_APPLICATION_CREDENTIALS


def get_db():
    _ensure_app()
    return firestore.client()


def decode_token(token: str) -> dict:
    _ensure_app()
    return auth.verify_id_token(token, clock_skew_seconds=10)


def verify_bearer(authorization: Optional[str]) -> dict:
    """Returns the decoded token, or raises 401."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign-in required.")
    try:
        return decode_token(authorization[7:].strip())
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired sign-in.")


def current_user(authorization: Optional[str] = Header(None)) -> dict:
    """FastAPI dependency for signed-in users."""
    return verify_bearer(authorization)


def investigator_uids() -> set:
    return {u.strip() for u in os.environ.get("INVESTIGATOR_UIDS", "").split(",") if u.strip()}


def current_investigator(authorization: Optional[str] = Header(None)) -> dict:
    """FastAPI dependency for listed investigators (checked by UID, not by email).
    With MFA on (the default) only the backend's own session token, issued after the
    second-step code, is accepted; a Firebase ID token alone is refused."""
    from . import investigator_session as sess

    token = (authorization or "")[7:].strip() if (authorization or "").startswith("Bearer ") else ""
    if token.startswith(sess.PREFIX):
        user = sess.check(token)
        if user is None:
            raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    elif sess.mfa_required():
        verify_bearer(authorization)              # 401 for a bad token, as before
        raise HTTPException(status_code=403, detail="Log in on the dashboard with your second-step code.")
    else:
        user = verify_bearer(authorization)
    if user["uid"] not in investigator_uids():
        raise HTTPException(status_code=403, detail="Not an investigator account.")
    return user
