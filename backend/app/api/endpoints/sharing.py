"""
The user's own choice to share call logs with the investigator (consent).
Set through the backend so every change is kept as an append-only, hashed consent event.
Turning sharing on needs a verified email; turning it off always works and stops access at once.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...core.firebase import current_user, get_db
from ...core.investigator_session import investigator_email
from ...services import forensics as fx
from .investigator import _decision

router = APIRouter()


class SharingRequest(BaseModel):
    granted: bool


def _status(db, uid: str) -> dict:
    snap = db.collection("access_grants").document(uid).get()
    grant = (snap.to_dict() or {}) if snap.exists else {}
    granted = grant.get("granted") is True
    shared_with = (grant.get("investigatorEmail") or "").strip().lower()
    # Shared with an earlier investigator address (INVESTIGATOR_EMAIL changed): the current
    # investigator cannot see it. Only the user can re-point it, by sharing again (new consent).
    outdated = granted and bool(shared_with) and shared_with != investigator_email()
    return {"granted": granted, "investigatorEmail": shared_with or investigator_email(),
            "currentInvestigatorEmail": investigator_email(), "outdated": outdated,
            "scope": grant.get("scope") or (fx.CONSENT_SCOPE if granted else []),
            # what the investigator decided about this user's latest request
            "decision": "none" if not granted or outdated else _decision(db, uid, grant)}


@router.get("/sharing")
def sharing_status(user: dict = Depends(current_user)):
    return _status(get_db(), user["uid"])


@router.post("/sharing")
def set_sharing(req: SharingRequest, user: dict = Depends(current_user)):
    if req.granted and user.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="Verify your email address before sharing.")
    db = get_db()
    fx.record_consent(db, user["uid"], user.get("email") or "", req.granted, investigator_email())
    return _status(db, user["uid"])
