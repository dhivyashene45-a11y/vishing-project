"""
Phone numbers of app users (for in-app calls).

phone_index/{E.164 number} = {uid, verified, updatedAt}. Only the backend writes it (Admin SDK);
the Firestore rules read it to check the caller's number on a new call.
  verified = True   the number is the one Firebase Phone Auth verified for this account
  verified = False  typed in by the user; allowed only when ALLOW_UNVERIFIED_NUMBERS=true (development)
"""
import os
import re

from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from ..core.timeutil import utc_now

E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")


def normalize(raw: str, default_country: str = "60") -> str | None:
    """'012-345 6789' -> '+60123456789'. Returns None if it cannot be a phone number."""
    s = re.sub(r"[\s\-().]", "", raw or "")
    if s.startswith("00"):
        s = "+" + s[2:]
    elif s.startswith("0"):
        s = "+" + default_country + s[1:]
    elif s.startswith(default_country) and not s.startswith("+"):
        s = "+" + s
    return s if E164.match(s) else None


def allow_unverified() -> bool:
    return os.environ.get("ALLOW_UNVERIFIED_NUMBERS", "").lower() == "true"


def _index(db):
    return db.collection("phone_index")


def number_of(db, uid: str) -> dict | None:
    """{'number', 'verified'} for this account, or None."""
    for d in _index(db).where(filter=FieldFilter("uid", "==", uid)).stream():
        return {"number": d.id, "verified": bool((d.to_dict() or {}).get("verified"))}
    return None


def owner_of(db, number: str) -> dict | None:
    d = _index(db).document(number).get()
    return {"uid": d.to_dict()["uid"], "verified": bool(d.to_dict().get("verified"))} if d.exists else None


def register(db, uid: str, number: str, verified: bool) -> str | None:
    """Gives this number to this account. Returns a problem in plain words, or None."""
    ref = _index(db).document(number)

    @firestore.transactional
    def claim(tx):
        snap = ref.get(transaction=tx)
        if snap.exists:
            other = snap.to_dict()
            if other["uid"] != uid and (other.get("verified") or not verified):
                return "This number is already registered to another account."
        # one number per account: free the old number
        for d in _index(db).where(filter=FieldFilter("uid", "==", uid)).stream(transaction=tx):
            if d.id != number:
                tx.delete(d.reference)
        tx.set(ref, {"uid": uid, "verified": verified, "updatedAt": utc_now()})
        return None

    return run(db, claim)


def run(db, work):
    """Runs a transactional function (replaced in tests)."""
    return work(db.transaction())


def unregister(db, uid: str) -> None:
    for d in _index(db).where(filter=FieldFilter("uid", "==", uid)).stream():
        d.reference.delete()


# ------------------------------------------------------------------ pre-call risk (Module 1)
def report_count(db, number: str) -> int:
    return sum(1 for _ in db.collection("number_reports").document(number).collection("by").stream())


def precheck(verified: bool, reports: int, flagged: bool = False) -> dict:
    """Server part of the pre-call risk. The phone adds 'not in your contacts'.
    flagged: the number is on the investigator blocklist (scam_numbers), which makes it high."""
    reasons = ["Flagged by investigator."] if flagged else []
    if not verified:
        reasons.append("The caller's number is not verified.")
    if reports:
        reasons.append(f"Reported by {reports} other user{'s' if reports > 1 else ''}.")
    level = ("high" if flagged or reports >= 3 or (reports and not verified)
             else "medium" if reasons else "low")
    return {"level": level, "reasons": reasons, "verified": verified, "reports": reports, "flagged": flagged}
