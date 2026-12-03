"""
Email codes (OTP), handled only on the server.

The code is never sent to the app and only a salted hash is stored. The code always goes to
the email of the signed-in account. After a correct code the account is marked email-verified.
"""
import hashlib
import hmac
import logging
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException
from firebase_admin import auth, firestore
from pydantic import BaseModel, Field

from ...core.firebase import current_user, get_db
from ...services import mailer

router = APIRouter()
logger = logging.getLogger("vishing.otp")
VALID_SECONDS = 300
RESEND_SECONDS = 60
MAX_TRIES = 5


class VerifyRequest(BaseModel):
    otp: str = Field(pattern=r"^[0-9]{6}$")


def _hash(salt: str, code: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()


def run_in_transaction(db, work):
    """Runs work(transaction) as one all-or-nothing step, so parallel guesses are all counted."""
    return firestore.transactional(work)(db.transaction())


def mark_verified(uid: str) -> None:
    auth.update_user(uid, email_verified=True)


@router.post("/otp/send")
def send_otp(user: dict = Depends(current_user)):
    email = user.get("email")
    if not email:
        raise HTTPException(status_code=400, detail="This account has no email.")
    if not mailer.mail_ready():
        raise HTTPException(status_code=503, detail="Email is not set up in backend/.env.")
    db = get_db()
    ref = db.collection("email_otps").document(user["uid"])
    code, salt, now = f"{secrets.randbelow(1_000_000):06d}", secrets.token_hex(16), time.time()

    def save(tx):
        old = ref.get(transaction=tx).to_dict() or {}
        if now - old.get("sentAt", 0) < RESEND_SECONDS:
            return False
        tx.set(ref, {"hash": _hash(salt, code), "salt": salt, "sentAt": now,
                     "expiresAt": now + VALID_SECONDS, "tries": 0})
        return True

    if not run_in_transaction(db, save):
        raise HTTPException(status_code=429, detail="Please wait a minute before asking for another code.")
    try:
        mailer.send_mail(email, "Your Vishing Shield code",
                         f"Your verification code is {code}. It is valid for 5 minutes.")
    except Exception as exc:
        logger.error("OTP email failed: %s", type(exc).__name__)
        ref.delete()
        raise HTTPException(status_code=502, detail="The email could not be sent.")
    return {"success": True}


@router.post("/otp/verify")
def verify_otp(req: VerifyRequest, user: dict = Depends(current_user)):
    db = get_db()
    ref = db.collection("email_otps").document(user["uid"])

    def check(tx):
        data = ref.get(transaction=tx).to_dict()
        if not data or time.time() > data["expiresAt"]:
            return "expired"
        if data["tries"] >= MAX_TRIES:
            return "locked"
        if hmac.compare_digest(data["hash"], _hash(data["salt"], req.otp)):
            # Keeps sentAt, so deleting the code does not bypass the one-minute wait.
            tx.set(ref, {"sentAt": data["sentAt"], "expiresAt": 0, "tries": 0, "hash": "", "salt": ""})
            return "ok"
        tx.update(ref, {"tries": data["tries"] + 1})
        return "wrong"

    result = run_in_transaction(db, check)
    if result == "expired":
        raise HTTPException(status_code=400, detail="The code has expired. Ask for a new one.")
    if result == "locked":
        raise HTTPException(status_code=429, detail="Too many wrong tries. Ask for a new code.")
    if result == "wrong":
        raise HTTPException(status_code=400, detail="Wrong code. Please try again.")
    mark_verified(user["uid"])
    return {"success": True}
