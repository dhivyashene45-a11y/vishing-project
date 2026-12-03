"""VoIP: short-lived Agora tokens for the two people in a call."""
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ...core.firebase import current_user, get_db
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
