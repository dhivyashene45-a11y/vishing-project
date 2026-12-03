"""Investigator login for the web dashboard. Passwords are checked by Firebase Auth."""
import os

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ...core.firebase import investigator_uids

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
