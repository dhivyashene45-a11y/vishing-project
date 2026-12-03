"""VoIP: find a user, get a call token, save the result of a call."""
import os

from fastapi import APIRouter, Depends, HTTPException
from firebase_admin import auth, firestore
from pydantic import BaseModel, Field

from ...core.firebase import current_user, get_db
from ...core.timeutil import to_utc, utc_now
from ...models.wav2vec2_model import MODEL_VERSION, session_store
from ...services.agora_token import build_voice_token

router = APIRouter()
TOKEN_SECONDS = 3600
CALLER_RTC_UID = 1
CALLEE_RTC_UID = 2


class TokenRequest(BaseModel):
    callId: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")


@router.post("/voip/token")
def voip_token(req: TokenRequest, user: dict = Depends(current_user)):
    app_id = os.environ.get("AGORA_APP_ID", "")
    certificate = os.environ.get("AGORA_APP_CERTIFICATE", "")
    if not app_id or not certificate:
        raise HTTPException(status_code=503, detail="Agora is not set up in backend/.env.")

    doc = get_db().collection("voip_calls").document(req.callId).get()
    call = (doc.to_dict() or {}) if doc.exists else {}
    if user["uid"] == call.get("callerUid"):
        rtc_uid = CALLER_RTC_UID
    elif user["uid"] == call.get("calleeUid"):
        rtc_uid = CALLEE_RTC_UID
    else:       # same answer for "no such call" and "not your call"
        raise HTTPException(status_code=403, detail="You are not part of this call.")
    if call.get("status") not in ("ringing", "accepted"):
        raise HTTPException(status_code=409, detail="This call has ended.")

    # The channel is the call ID itself, so a user cannot choose another channel.
    try:
        token = build_voice_token(app_id, certificate, req.callId, rtc_uid, TOKEN_SECONDS)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"appId": app_id, "token": token, "channelId": req.callId, "rtcUid": rtc_uid,
            "expiresIn": TOKEN_SECONDS}


# ------------------------------------------------------------------ find someone to call
class LookupRequest(BaseModel):
    email: str = Field(max_length=254)


def find_account(email: str):
    try:
        return auth.get_user_by_email(email)
    except Exception:
        return None


def account_email(uid: str) -> str:
    try:
        return auth.get_user(uid).email or "Unknown"
    except Exception:
        return "Unknown"


@router.post("/voip/lookup")
def lookup(req: LookupRequest, user: dict = Depends(current_user)):
    """Exact email only, so nobody can download a list of all users."""
    found = find_account(req.email.strip())
    if found is None or not found.email_verified or found.disabled or found.uid == user["uid"]:
        raise HTTPException(status_code=404, detail="No user with this email can be called.")
    return {"uid": found.uid, "email": found.email}


# ------------------------------------------------------------------ save the result
@router.post("/voip/calls/{call_id}/finish")
def finish_call(call_id: str, user: dict = Depends(current_user)):
    """
    Saves one call log for this user. The scores come from the server's own session, not from
    the phone. Calling it twice gives the first result.
    """
    db = get_db()
    doc = db.collection("voip_calls").document(call_id).get()
    call = (doc.to_dict() or {}) if doc.exists else {}
    uid = user["uid"]
    if uid not in (call.get("callerUid"), call.get("calleeUid")):
        raise HTTPException(status_code=403, detail="You are not part of this call.")
    accepted_at = call.get("acceptedAt")
    if accepted_at is None:
        raise HTTPException(status_code=409, detail="This call was not answered.")

    ref = db.collection("call_logs").document(f"voip_{call_id}_{uid}")
    old = ref.get()
    if old.exists:
        return {"logId": ref.id, "status": old.to_dict()["status"]}

    result = session_store.close(f"{uid}:{call_id}") or {}
    updates = result.get("updates", 0)
    alerted = result.get("ever_alerted", False)
    status = "High" if alerted else "Normal" if updates else "No speech"
    peer = call["calleeUid"] if uid == call["callerUid"] else call["callerUid"]
    seconds = max(0, int((utc_now() - to_utc(accepted_at)).total_seconds()))
    ref.set({
        "ownerUid": uid,
        "userEmail": user.get("email") or "",
        "channel": "voip",
        "callId": call_id,
        "peerUid": peer,
        "phone_number": account_email(peer),
        "contact_name": "",
        "contact_type": "In-app call",
        "status": status,
        "isSpoofed": alerted,
        "confidenceScore": result.get("peak_risk_score", 0.0),
        "analysesCount": updates,
        "alertTimeSeconds": result.get("alert_wall_seconds"),
        "riskTimeline": [{"t": x["t"], "risk": x["risk"]} for x in result.get("risk_timeline", [])],
        "modelVersion": MODEL_VERSION,
        "calibrationProfile": "voip",
        "simulated": bool(call.get("simulated", False)),
        "duration": f"{seconds // 60:02d}:{seconds % 60:02d}",
        "autoDropped": False,
        "terminationReason": ("AI voice suspected in several checks in a row." if alerted else
                              "No AI voice alert." if updates else "No voice was analysed."),
        "timestamp": firestore.SERVER_TIMESTAMP,
    })
    return {"logId": ref.id, "status": status}
