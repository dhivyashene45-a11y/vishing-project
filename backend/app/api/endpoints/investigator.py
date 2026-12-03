"""Investigator login for the web dashboard. Passwords are checked by Firebase Auth."""
import json
import os
from datetime import datetime
from typing import Literal, Optional

import requests
from fastapi import APIRouter, Depends, HTTPException
from firebase_admin import auth
from pydantic import BaseModel

from ...core.firebase import current_investigator, get_db, investigator_uids
from ...core.timeutil import utc_iso, utc_now
from ...models.wav2vec2_model import BACKEND_DIR, get_shared_detector
from ...services.call_logs import to_row, user_call_logs

router = APIRouter()
SIGN_IN_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/investigator/login")
def investigator_login(req: LoginRequest):
    api_key = os.environ.get("FIREBASE_WEB_API_KEY", "")
    allowed = investigator_uids()
    if not api_key or not allowed:
        raise HTTPException(status_code=503, detail="Investigator login is not set up in backend/.env.")
    try:
        r = requests.post(SIGN_IN_URL, params={"key": api_key}, timeout=10,
                          json={"email": req.email, "password": req.password, "returnSecureToken": True})
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Could not reach Firebase.")
    data = r.json() if r.status_code == 200 else {}
    # Same answer for a wrong password and for a normal user's account.
    if data.get("localId") not in allowed or not data.get("idToken"):
        raise HTTPException(status_code=401, detail="Invalid credentials or unauthorized account.")
    return {"email": data["email"], "idToken": data["idToken"], "expiresIn": int(data["expiresIn"])}


# --------------------------------------------------------------------------- dashboard data
# An investigator sees a user's calls only when BOTH are true:
#   1. the user switched sharing on   (access_grants/{uid}, written only by that user)
#   2. the investigator accepted it   (investigator_decisions/{uid}, written only here)
class Decision(BaseModel):
    status: Literal["accepted", "rejected"]


def _account(uid: str):
    """Email and verified flag from Firebase Auth, not from a document the user wrote."""
    try:
        u = auth.get_user(uid)
        return u.email, bool(u.email_verified)
    except Exception:
        return None, False


def _granted(db, investigator: dict) -> dict:
    mine = (investigator.get("email") or "").lower()
    return {d.id: d.to_dict() for d in db.collection("access_grants").where("granted", "==", True).stream()
            if mine and (d.to_dict().get("investigatorEmail") or "").lower() == mine}


def _cases(db, investigator: dict) -> list:
    cases = []
    for uid, grant in _granted(db, investigator).items():
        email, verified = _account(uid)
        if not email:
            continue
        decision = db.collection("investigator_decisions").document(uid).get()
        status = (decision.to_dict() or {}).get("status", "pending") if decision.exists else "pending"
        when = grant.get("updatedAt")
        cases.append({"doc_id": uid, "userEmail": email, "verified": verified, "status": status,
                      "requestedAt": utc_iso(when) if isinstance(when, datetime) else None})
    return cases


def _rows(db, case: dict) -> list:
    return [to_row(x) for x in user_call_logs(db, case["doc_id"], case["userEmail"], case["verified"])]


@router.get("/investigator/requests")
def list_requests(user: dict = Depends(current_investigator)):
    db = get_db()
    cases = _cases(db, user)
    for c in cases:
        # No call information, not even counts, before the request is accepted.
        rows = _rows(db, c) if c["status"] == "accepted" else []
        c["totalCalls"] = len(rows)
        c["spoofedCalls"] = sum(r["is_spoofed"] for r in rows)
    return cases


@router.post("/investigator/requests/{uid}/decision")
def decide(uid: str, body: Decision, user: dict = Depends(current_investigator)):
    db = get_db()
    if uid not in _granted(db, user):
        raise HTTPException(status_code=404, detail="This user is not sharing with you.")
    db.collection("investigator_decisions").document(uid).set({
        "status": body.status, "decidedBy": user["uid"], "decidedAt": utc_now()})
    return {"status": body.status}


@router.get("/investigator/calls")
def list_calls(email: Optional[str] = None, user: dict = Depends(current_investigator)):
    db = get_db()
    rows = []
    for c in _cases(db, user):
        if c["status"] == "accepted" and (not email or c["userEmail"].lower() == email.lower()):
            rows += _rows(db, c)
    return sorted(rows, key=lambda r: str(r["timestamp"] or ""), reverse=True)


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@router.get("/investigator/model")
def model_status(user: dict = Depends(current_investigator)):
    """Measured results, read from the evaluation files. None if a file is missing."""
    try:
        info = get_shared_detector().info()
    except Exception:
        info = None
    test = _read_json(BACKEND_DIR / "models" / "spoof_w2v2_v3" / "test_metrics.json") or {}
    return {"model": info,
            "dataset_test": test.get("overall_at_dev_threshold"),
            "device_test": _read_json(BACKEND_DIR / "device_eval_v3_metrics.json")}
