"""
Investigator blocklist: scam_numbers/{E.164 number}. Only the backend writes it (Admin SDK); the
Firestore rules deny every client. The app downloads the active numbers (number and case ID only,
not the investigator's reason) and rejects those calls on the phone, unless the user allowed the
number on their own phone. Unblocking keeps the document (active=False); the audit trail and the
case's custody log hold the full history.

The active list is kept in memory for BLOCKLIST_SECONDS (investigator_cache): every phone syncs it on
app open, resume and daily, and the dashboard shows it. A block or unblock here drops it at once; while
the dashboard's listeners run, a change written elsewhere drops it too.
"""
from google.cloud.firestore_v1.base_query import FieldFilter

from ..core.timeutil import utc_iso, utc_now
from . import investigator_cache
from .phone_numbers import normalize

COLLECTION = "scam_numbers"
BLOCKLIST_SECONDS = 60.0


def _plain(d: dict) -> dict:
    return {k: (utc_iso(v) if hasattr(v, "tzinfo") else v) for k, v in d.items()}


def active(db) -> list:
    key = ("blocklist", id(db))
    rows = investigator_cache.get(key, ttl=BLOCKLIST_SECONDS)
    if rows is None:
        version = investigator_cache.version()
        rows = [_plain(s.to_dict() or {}) for s in
                db.collection(COLLECTION).where(filter=FieldFilter("active", "==", True)).stream()]
        rows = investigator_cache.put(key, sorted(rows, key=lambda r: str(r.get("blockedAt") or ""), reverse=True),
                                      if_version=version)
    return rows


def entry(db, number: str) -> dict | None:
    """The active entry for this number, or None. Any format: it is looked up in E.164
    (phone_numbers.normalize, the same rule as the app and the call-screening service)."""
    number = normalize(number or "")
    if not number:
        return None
    snap = db.collection(COLLECTION).document(number).get()
    data = (snap.to_dict() or {}) if snap.exists else {}
    return data if data.get("active") is True else None


def block(db, number: str, reason: str, investigator: dict, case_id: str = "", review_date: str = "") -> dict:
    doc = {"number": number, "reason": reason, "caseId": case_id or None,
           "investigator": investigator.get("email", ""), "investigatorUid": investigator.get("uid", ""),
           "blockedAt": utc_now(), "reviewDate": review_date or None, "active": True}
    db.collection(COLLECTION).document(number).set(doc)
    investigator_cache.drop("blocklist")
    return _plain(doc)


def unblock(db, number: str, investigator: dict, reason: str = "") -> dict | None:
    ref = db.collection(COLLECTION).document(number)
    snap = ref.get()
    data = (snap.to_dict() or {}) if snap.exists else {}
    if data.get("active") is not True:
        return None
    ref.update({"active": False, "unblockedAt": utc_now(), "unblockedBy": investigator.get("email", ""),
                "unblockReason": reason or None})
    investigator_cache.drop("blocklist")
    return _plain(data)


def for_app(db) -> list:
    """What a phone downloads: the number and the case ID. Not the reason or the investigator."""
    return [{"number": r["number"], "caseId": r.get("caseId")} for r in active(db)]
