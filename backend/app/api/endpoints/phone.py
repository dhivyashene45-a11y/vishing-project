"""The user's own phone number, finding someone by number, reporting a number."""
from fastapi import APIRouter, Depends, HTTPException
from firebase_admin import auth
from pydantic import BaseModel, Field

from ...core.firebase import current_user, get_db
from ...core.timeutil import utc_now
from ...services import phone_numbers as pn
from ...services import scam_numbers

router = APIRouter()


class NumberRequest(BaseModel):
    number: str = Field(max_length=32)


class ReportRequest(BaseModel):
    number: str = Field(max_length=32)
    reason: str = Field(default="", max_length=200)


def _number(raw: str) -> str:
    n = pn.normalize(raw)
    if n is None:
        raise HTTPException(status_code=400, detail="This is not a valid phone number.")
    return n


def verified_number(uid: str) -> str | None:
    """The number Firebase Phone Auth verified for this account (from Firebase, not from the app)."""
    try:
        return auth.get_user(uid).phone_number
    except Exception:
        return None


@router.get("/phone/me")
def my_number(user: dict = Depends(current_user)):
    return pn.number_of(get_db(), user["uid"]) or {"number": None, "verified": False}


@router.post("/phone/verified")
def save_verified(user: dict = Depends(current_user)):
    """Call after linking the number with Firebase Phone Auth (SMS code)."""
    number = verified_number(user["uid"])
    if not number:
        raise HTTPException(status_code=400, detail="This account has no verified number yet.")
    problem = pn.register(get_db(), user["uid"], number, verified=True)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    return {"number": number, "verified": True}


@router.post("/phone/unverified")
def save_unverified(req: NumberRequest, user: dict = Depends(current_user)):
    """Development only (ALLOW_UNVERIFIED_NUMBERS=true): a number without an SMS check."""
    if not pn.allow_unverified():
        raise HTTPException(status_code=403, detail="Numbers must be verified by SMS on this server.")
    number = _number(req.number)
    problem = pn.register(get_db(), user["uid"], number, verified=False)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    return {"number": number, "verified": False}


@router.delete("/phone/me")
def remove_number(user: dict = Depends(current_user)):
    pn.unregister(get_db(), user["uid"])
    return {"success": True}


@router.post("/voip/lookup")
def lookup(req: NumberRequest, user: dict = Depends(current_user)):
    """By exact number only (nobody can list users). Returns uid and display name only."""
    number = _number(req.number)
    owner = pn.owner_of(get_db(), number)
    if owner is None or owner["uid"] == user["uid"]:
        raise HTTPException(status_code=404, detail="No app user has this number.")
    try:
        account = auth.get_user(owner["uid"])
        if account.disabled:
            raise HTTPException(status_code=404, detail="No app user has this number.")
        name = account.display_name or ""
    except HTTPException:
        raise
    except Exception:
        name = ""
    return {"uid": owner["uid"], "displayName": name, "number": number, "verified": owner["verified"]}


@router.post("/numbers/report")
def report(req: ReportRequest, user: dict = Depends(current_user)):
    """One report per user per number; reports raise the pre-call risk for that number."""
    number = _number(req.number)
    mine = pn.number_of(get_db(), user["uid"])
    if mine and mine["number"] == number:
        raise HTTPException(status_code=400, detail="You cannot report your own number.")
    get_db().collection("number_reports").document(number).collection("by").document(user["uid"]).set(
        {"reason": req.reason, "at": utc_now()})
    return {"success": True}


@router.get("/voip/calls/{call_id}/precheck")
def precheck(call_id: str, user: dict = Depends(current_user)):
    """For the person being called, before answering."""
    db = get_db()
    doc = db.collection("voip_calls").document(call_id).get()
    call = (doc.to_dict() or {}) if doc.exists else {}
    if call.get("calleeUid") != user["uid"]:
        raise HTTPException(status_code=403, detail="This call is not for you.")
    owner = pn.owner_of(db, call.get("callerNumber", ""))
    verified = bool(owner and owner["uid"] == call.get("callerUid") and owner["verified"])
    number = call.get("callerNumber", "")
    result = pn.precheck(verified, pn.report_count(db, number), scam_numbers.entry(db, number) is not None)
    # kept on the call (the phone asks once, while it rings): the call log after Accept shows the
    # same check, even if the blocklist or the reports change during the call
    db.collection("voip_calls").document(call_id).update({"precheck": result})
    return {"number": call.get("callerNumber"), **result}


@router.get("/numbers/flagged")
def flagged_numbers(user: dict = Depends(current_user)):
    """Investigator blocklist for the phone: number and case ID only. The app syncs it on open and daily."""
    numbers = scam_numbers.for_app(get_db())
    return {"numbers": numbers, "count": len(numbers)}
