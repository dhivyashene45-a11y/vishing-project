"""
Sets up two-step login (TOTP) for each investigator in INVESTIGATOR_UIDS.

    python setup_investigator_mfa.py            # only investigators without a secret
    python setup_investigator_mfa.py --reset    # new secret (the old authenticator entry stops working)

The secret is stored in Firestore investigator_mfa/{uid} (no client can read it) and printed
ONCE here, for you to add to an authenticator app (Google Authenticator, Microsoft
Authenticator, ...): scan the QR code or type the key. Run it in your own terminal and do not
share or save the output.
"""
import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")
for p in BASE.glob("*firebase-adminsdk*.json"):
    os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", str(p))

import pyotp  # noqa: E402
from firebase_admin import auth  # noqa: E402

from app.core.firebase import get_db, investigator_uids  # noqa: E402
from app.core.timeutil import utc_now  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    db = get_db()
    uids = investigator_uids()
    if not uids:
        raise SystemExit("INVESTIGATOR_UIDS is empty in backend/.env.")
    for uid in sorted(uids):
        email = auth.get_user(uid).email
        ref = db.collection("investigator_mfa").document(uid)
        if ref.get().exists and not a.reset:
            print(f"{email}: already set up (use --reset for a new secret)")
            continue
        secret = pyotp.random_base32()
        ref.set({"secret": secret, "enrolled_at": utc_now(), "last_step": -1})
        uri = pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="Vishing Shield")
        print(f"\n{email}: add this to your authenticator app")
        try:
            import qrcode
            q = qrcode.QRCode(border=1)
            q.add_data(uri)
            q.print_ascii(invert=True)
        except ImportError:
            print("(pip install qrcode to see a QR code here)")
        print("Key (type it in if you cannot scan):", secret)
        print("Check now:", pyotp.TOTP(secret).now(), "should match the app")


if __name__ == "__main__":
    main()
