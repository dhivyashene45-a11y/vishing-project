"""VoIP: find a user, get a call token, save the result of a call."""
import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from firebase_admin import auth, firestore
from pydantic import BaseModel, Field

from ...core.firebase import current_user, get_db
from ...core.timeutil import to_utc, utc_now
from ...models.wav2vec2_model import get_shared_detector, session_store
from ...services import investigator_cache, phone_numbers, scam_numbers, voip_eval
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


def account_email(uid: str) -> str:
    try:
        return auth.get_user(uid).email or "Unknown"
    except Exception:
        return "Unknown"


# ------------------------------------------------------------------ save the result
def voip_log_record(db, call_id: str, call: dict, uid: str, user_email: str, result: dict,
                    ended_at, contact_name: str = "", shown_precheck: dict | None = None) -> dict:
    """The call log for one side of an in-app call, from the server's own detection result
    (StreamingSession.close()). Used by finish_call and by seed_test_data.py, so both write
    exactly the same fields. The caller adds 'timestamp'."""
    updates = result.get("updates", 0)
    alerted = result.get("ever_alerted", False)
    verdict = result.get("verdict_enabled", True)
    call_verdict = result.get("call_verdict", "Uncertain")
    # status keeps the old words the call history uses for colours
    status = ("High" if alerted else "No speech" if not updates else
              "Normal" if call_verdict == "Human likely" else "Uncertain")
    peer = call["calleeUid"] if uid == call["callerUid"] else call["callerUid"]
    accepted_at = call["acceptedAt"]
    seconds = max(0, int((ended_at - to_utc(accepted_at)).total_seconds()))
    peer_number = phone_numbers.number_of(db, peer)
    pre_call = None
    if uid == call.get("calleeUid") and call.get("precheck"):
        # the check the phone showed before answering, saved on the call by the precheck endpoint
        pre_call = merge_shown_precheck(dict(call["precheck"]), shown_precheck)
    elif uid == call.get("calleeUid"):
        # the same check the phone showed before answering (number verified, reports by others)
        owner = phone_numbers.owner_of(db, call.get("callerNumber", ""))
        verified = bool(owner and owner["uid"] == call.get("callerUid") and owner["verified"])
        number = call.get("callerNumber", "")
        pre_call = merge_shown_precheck(
            phone_numbers.precheck(verified, phone_numbers.report_count(db, number),
                                   scam_numbers.entry(db, number) is not None), shown_precheck)
    try:
        threshold = float(get_shared_detector().profile("voip")["threshold"])
    except Exception:
        threshold = None
    return {
        "ownerUid": uid,
        "userEmail": user_email or "",
        "channel": "voip",
        "callId": call_id,
        "peerUid": peer,
        "analysedParty": peer,
        "phone_number": (peer_number or {}).get("number") or "Unknown number",
        "peerNumberVerified": bool((peer_number or {}).get("verified")),
        "contact_name": contact_name or "",
        "contact_type": "In-app call",
        "status": status,
        "isSpoofed": alerted,
        "confidenceScore": result.get("peak_risk_score", 0.0),
        "analysesCount": updates,
        "alertTimeSeconds": result.get("alert_wall_seconds"),
        # one entry per scored update: call-level risk, the newest window's margin (log-odds minus the
        # threshold's log-odds), audio quality. Used for the timeline and the explanation.
        "riskTimeline": [{k: x.get(k) for k in ("t", "risk", "window_margin", "good_seconds", "snr_db")}
                         | {"loss": (x.get("net") or {}).get("loss")} for x in result.get("risk_timeline", [])],
        "threshold": threshold,
        "callStartedAt": to_utc(accepted_at),
        "callEndedAt": ended_at,
        "preCallRisk": pre_call,
        "direction": "outgoing" if uid == call.get("callerUid") else "incoming",
        "modelVersion": result.get("model_version") or get_shared_detector().model_version("voip"),
        "calibrationProfile": "voip",
        "simulated": bool(call.get("simulated", False)),
        "duration": f"{seconds // 60:02d}:{seconds % 60:02d}",
        "autoDropped": False,
        "callVerdict": "Uncertain" if not updates else call_verdict,     # AI likely / Human likely / Uncertain
        "terminationReason": ("AI likely: the median score of the call passed the threshold "
                              "after at least 20 s of clear speech." if alerted else
                              "No voice was analysed." if not updates else
                              "Human likely: no AI voice alert after at least 20 s of clear speech."
                              if call_verdict == "Human likely" else
                              "Uncertain: less than 20 s of clear speech was analysed." if verdict else
                              "Uncertain: the VoIP check is not calibrated yet. Scores were logged only."),
        "quietUpdates": result.get("quiet_updates", 0),
        "poorAudioUpdates": result.get("poor_updates", 0),
        "goodSpeechSeconds": result.get("good_speech_seconds", 0),
        "callRiskScore": result.get("call_risk_score"),
        "alertRule": result.get("alert_rule", ""),
        "network": result.get("network"),
    }


LEVELS = ["unknown", "low", "medium", "high"]


class ShownPrecheck(BaseModel):
    """The pre-call risk card the phone showed while ringing (server check + the phone's contacts)."""
    level: str = Field(pattern="^(unknown|low|medium|high)$")
    reasons: list[str] = Field(default_factory=list, max_length=10)


class FinishRequest(BaseModel):
    contactName: str = Field(default="", max_length=80)     # the user's own name for the other person
    preCallRisk: ShownPrecheck | None = None


def merge_shown_precheck(server: dict, shown: dict | None) -> dict:
    """The call log keeps what the phone showed before Accept. The phone can only add to the
    server's check (its contacts are not known here): never a lower level, never fewer reasons."""
    if not shown:
        return server
    level = max(server.get("level", "low"), shown.get("level", "low"), key=LEVELS.index)
    extra = [str(r)[:200] for r in shown.get("reasons", []) if r not in server.get("reasons", [])]
    return server | {"level": level, "reasons": list(server.get("reasons", [])) + extra}


@router.post("/voip/calls/{call_id}/finish")
def finish_call(call_id: str, body: FinishRequest | None = None, user: dict = Depends(current_user)):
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

    session = session_store.sessions.get(f"{uid}:{call_id}")
    result = session_store.close(f"{uid}:{call_id}") or {}
    record = voip_log_record(db, call_id, call, uid, user.get("email") or "", result, utc_now(),
                             (body.contactName if body else "") or "",
                             body.preCallRisk.model_dump() if body and body.preCallRisk else None)
    status = record["status"]
    ref.set(record | {"timestamp": firestore.SERVER_TIMESTAMP})
    if not investigator_cache.is_live():
        # new call: the dashboard list is out of date (while the listeners run they add it in place)
        investigator_cache.drop("overview")
    voip_eval.save_result(call_id, call, uid, session, result, status)
    return {"logId": ref.id, "status": status}


# ------------------------------------------------------------------ labelled evaluation calls
class EvalLabel(BaseModel):
    callId: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    label: Literal["real", "ai"]
    sourceId: str = Field(pattern=r"^[A-Za-z0-9 _.-]{1,40}$")     # person ID, or AI tool name
    fileName: str = Field(default="", max_length=120)
    group: Literal["dev", "test"]
    consent: bool
    # real calls: the person on phone B, if they agreed too; their voice is saved as a second sample
    peerSourceId: str = Field(default="", pattern=r"^[A-Za-z0-9 _.-]{0,40}$")
    peerConsent: bool = False


def eval_caller(user: dict = Depends(current_user)) -> dict:
    """Any signed-in user, while the server allows labelled calls (EVAL_RECORDING is not 'off')."""
    if not voip_eval.recording_enabled():
        raise HTTPException(status_code=403, detail="Labelled evaluation calls are switched off on this server.")
    return user


@router.post("/voip/eval/label")
def eval_label(req: EvalLabel, user: dict = Depends(eval_caller)):
    if not req.consent:
        raise HTTPException(status_code=400, detail="The speaker must agree to the recording.")
    if (req.label == "ai") != bool(req.fileName):
        raise HTTPException(status_code=400, detail="AI calls need a file. Real calls must not have one.")
    if req.peerSourceId.strip() and not req.peerConsent:
        raise HTTPException(status_code=400, detail="The person on phone B must agree to the recording.")
    problem = voip_eval.save_label(req.callId, user["uid"], {
        "label": req.label, "source_id": req.sourceId, "file_name": req.fileName, "group": req.group,
        "peer_source_id": req.peerSourceId.strip() if req.peerConsent else ""})
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    return {"success": True}


@router.get("/voip/eval/progress")
def eval_progress(user: dict = Depends(eval_caller)):
    return voip_eval.progress()
