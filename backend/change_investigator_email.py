"""
Changes the email address of an investigator's Firebase Auth account. The UID stays the same,
so INVESTIGATOR_UIDS, cases, custody and audit records keep pointing to the same investigator.

    python change_investigator_email.py NEW_EMAIL              # dry run: shows what would change
    python change_investigator_email.py NEW_EMAIL --apply      # makes the change
    python change_investigator_email.py NEW_EMAIL --uid UID    # if INVESTIGATOR_UIDS lists several

After the change:
  - set INVESTIGATOR_EMAIL=NEW_EMAIL in backend/.env and restart the backend
  - log in to the dashboard with NEW_EMAIL (same password)
  - users who shared with the old address must turn sharing off and on again in the app
    (their consent names the old address; it is not moved for them)
The new address is marked not verified, because Firebase has not checked it.
The change is written to the investigator audit trail.
"""
import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")
for p in BASE.glob("*firebase-adminsdk*.json"):
    os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", str(p))

from firebase_admin import auth  # noqa: E402
from google.cloud.firestore_v1.base_query import FieldFilter  # noqa: E402

from app.core.firebase import get_db, investigator_uids  # noqa: E402
from app.services import forensics as fx  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("new_email")
    ap.add_argument("--uid", help="investigator UID (needed if INVESTIGATOR_UIDS lists several)")
    ap.add_argument("--apply", action="store_true", help="make the change (default: dry run)")
    a = ap.parse_args()
    new = a.new_email.strip().lower()
    if "@" not in new or " " in new:
        raise SystemExit(f"Not an email address: {new}")

    db = get_db()                       # also starts the Firebase Admin SDK
    uids = investigator_uids()
    if a.uid:
        if a.uid not in uids:
            raise SystemExit("That UID is not in INVESTIGATOR_UIDS.")
        uid = a.uid
    elif len(uids) == 1:
        uid = next(iter(uids))
    else:
        raise SystemExit("INVESTIGATOR_UIDS is empty or lists several UIDs; pass --uid.")

    user = auth.get_user(uid)
    old = (user.email or "").lower()
    print(f"Investigator UID  : {uid[:6]}... (unchanged)")
    print(f"Email now         : {old or '(none)'}")
    print(f"New email         : {new}")
    if old == new:
        print("Nothing to change.")
        return
    try:
        other = auth.get_user_by_email(new)
        if other.uid != uid:
            raise SystemExit("Another Firebase account already uses the new email. Nothing changed.")
    except auth.UserNotFoundError:
        pass

    grants = [d.to_dict() for d in db.collection("access_grants").where(filter=FieldFilter("granted", "==", True)).stream()]
    to_old = sum(((g or {}).get("investigatorEmail") or "").lower() == old for g in grants)
    to_new = sum(((g or {}).get("investigatorEmail") or "").lower() == new for g in grants)
    print(f"Users sharing now : {to_old} with the old address, {to_new} with the new address")

    if not a.apply:
        print("\nDry run: nothing changed. Run again with --apply to change the email.")
        return
    auth.update_user(uid, email=new, email_verified=False)
    fx.audit(db, {"uid": uid, "email": new}, "investigator email changed", detail=f"{old} -> {new} (UID kept)")
    print("\nDone. The Firebase account now uses the new email (same UID and password).")
    print("Next: set INVESTIGATOR_EMAIL in backend/.env to the new address and restart the backend.")


if __name__ == "__main__":
    main()
