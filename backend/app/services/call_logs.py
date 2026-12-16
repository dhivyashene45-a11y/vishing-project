"""Reading call_logs for one user, and turning a log into an honest dashboard row."""
from datetime import datetime

from google.cloud.firestore_v1.base_query import FieldFilter

from ..core.timeutil import utc_iso


def _plain(doc) -> dict:
    data = doc.to_dict() or {}
    data["doc_id"] = doc.id
    for key, value in data.items():
        if isinstance(value, datetime):
            data[key] = utc_iso(value)
    return data


def user_call_logs(db, uid: str, email: str | None, email_verified: bool) -> list:
    """
    Logs owned by this account. Old logs have no ownerUid, so they are matched by email, but
    only if the email is verified: otherwise anyone could register someone else's address.
    """
    ref = db.collection("call_logs")
    found = {d.id: _plain(d) for d in ref.where(filter=FieldFilter("ownerUid", "==", uid)).stream()}
    if email and email_verified:
        for d in ref.where(filter=FieldFilter("userEmail", "==", email)).stream():
            log = _plain(d)
            if log.get("ownerUid") in (None, "", uid):
                found.setdefault(d.id, log)
    return sorted(found.values(), key=lambda x: str(x.get("timestamp") or ""), reverse=True)


def owns_log(uid: str, email: str | None, email_verified: bool, log: dict) -> bool:
    """True if user_call_logs(uid, email, email_verified) would return [log]: the same rule for one
    log already read (one document read instead of every log of every sharing user)."""
    owner = log.get("ownerUid")
    if owner == uid:
        return True
    return bool(email and email_verified and log.get("userEmail") == email and owner in (None, "", uid))


def to_row(log: dict) -> dict:
    """Missing values stay empty (None). Nothing is made up."""
    reason = log.get("terminationReason") or ""
    score = log.get("confidenceScore")
    score = float(score) if isinstance(score, (int, float)) else None
    if "audioAnalysis" in log:
        verdict, score = "SIMULATED", None          # old test code wrote a fixed 0.91 score
    elif "blacklist" in reason.lower() or reason.lower().startswith("blocked:"):
        verdict, score = "BLOCKED", None            # blocked by number (user or investigator list); not analysed
    elif log.get("status") == "No speech":
        verdict, score = "NO SPEECH", None
    elif log.get("status") == "Not analysed":
        verdict, score = "NOT ANALYSED", None
    elif log.get("status") == "Uncertain":
        verdict, score = "UNCERTAIN", None
    elif log.get("isSpoofed") is True or log.get("status") == "High":
        verdict = "SPOOF"
    elif not log.get("analysesCount"):
        verdict, score = "NOT ANALYSED", None
    else:
        verdict = "AUTHENTIC"
    return {
        "doc_id": log["doc_id"],
        "test_seed": log.get("test_seed") is True,
        "case_id": "VF-" + log["doc_id"][:8].upper(),
        "userEmail": log.get("userEmail") or "",
        "phone": log.get("phone_number") or log.get("incomingNumber") or "Unknown",
        "contact_name": log.get("contact_name") or "",
        "timestamp": log.get("timestamp"),
        "duration": log.get("duration"),
        "risk": round(score * 100, 1) if score is not None else None,
        "verdict": verdict,
        "is_spoofed": verdict == "SPOOF",
        "reason": reason,
        "audio_hash": log.get("audio_hash") or log.get("sha256_hash"),
        "analyses": log.get("analysesCount"),
        "model_version": log.get("modelVersion"),
        "calibration_profile": log.get("calibrationProfile"),
        "channel": log.get("channel") or "cellular",
        "analysed_party": log.get("analysedParty"),
        "number_verified": log.get("peerNumberVerified"),
        "simulated": bool(log.get("simulated", False)),
        "alert_seconds": log.get("alertTimeSeconds"),
        "call_verdict": log.get("callVerdict"),          # AI likely / Human likely / Uncertain (VoIP)
    }
