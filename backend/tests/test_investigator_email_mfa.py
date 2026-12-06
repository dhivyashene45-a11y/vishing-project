"""Investigator login with an emailed code (INVESTIGATOR_MFA=email), and the MFA mode setting."""
import re
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api.endpoints.investigator as investigator
import app.api.endpoints.otp as otp
import app.core.investigator_session as sess
from fake_firestore import FakeDb
from main import app

client = TestClient(app)


@pytest.fixture
def env(monkeypatch):
    def post(*_a, json=None, **_k):
        ok = json["password"] == "right"
        uid = {"inv@x.org": "inv", "user@x.org": "someone"}.get(json["email"])
        return SimpleNamespace(status_code=200 if ok else 400, json=lambda: {
            "localId": uid, "idToken": "firebase-token", "email": json["email"], "expiresIn": "3600"})

    db = FakeDb(investigator_email_codes={}, audit_log={})
    sent = []
    monkeypatch.setattr(investigator.requests, "post", post)
    monkeypatch.setattr(investigator, "get_db", lambda: db)
    monkeypatch.setattr(otp, "run_in_transaction", lambda _db, work: work(_db.transaction()))
    monkeypatch.setattr(investigator.mailer, "mail_ready", lambda: True)
    monkeypatch.setattr(investigator.mailer, "send_mail", lambda to, subject, text: sent.append((to, text)))
    monkeypatch.setenv("FIREBASE_WEB_API_KEY", "k")
    monkeypatch.setenv("INVESTIGATOR_UIDS", "inv")
    monkeypatch.setenv("INVESTIGATOR_MFA", "email")
    monkeypatch.setenv("INVESTIGATOR_EMAIL", "Box@Lab.org")
    sess._fails.clear()
    yield SimpleNamespace(db=db, sent=sent)
    sess._fails.clear()


def login(password="right", email="inv@x.org"):
    return client.post("/api/v1/investigator/login", json={"email": email, "password": password})


def enter(challenge, code):
    return client.post("/api/v1/investigator/login/email-code", json={"challenge": challenge, "code": code})


def last_code(env):
    return re.search(r"\b(\d{6})\b", env.sent[-1][1]).group(1)


def wrong(code):
    return "000000" if code != "000000" else "111111"


def allow_resend(env):
    env.db.store["investigator_email_codes"]["inv"]["sentAt"] -= 61


def actions(env):
    return [(e["action"], e.get("detail", "")) for e in env.db.store["audit_log"].values()]


def test_mode_setting(monkeypatch):
    for value, mode in [("off", "off"), ("email", "email"), ("EMAIL ", "email"), ("totp", "totp"),
                        ("required", "totp"), ("", "totp"), ("emial", "totp")]:
        monkeypatch.setenv("INVESTIGATOR_MFA", value)
        assert sess.mfa_mode() == mode
    monkeypatch.delenv("INVESTIGATOR_MFA")
    assert sess.mfa_mode() == "totp" and sess.mfa_required()
    monkeypatch.setenv("INVESTIGATOR_MFA", "email")
    assert client.get("/api/v1/investigator/mfa-mode").json() == {"mode": "email"}


def test_email_code_login(env):
    r = login()
    assert r.status_code == 200
    body = r.json()
    assert body["mfa"] == "email" and "idToken" not in body and body["sentTo"] == "bo***@lab.org"
    assert env.sent[-1][0] == "box@lab.org"                     # INVESTIGATOR_EMAIL, not the login email
    stored = env.db.store["investigator_email_codes"]["inv"]
    assert last_code(env) not in str(stored)                    # only a salted hash is kept
    # the challenge is not a session
    assert client.get("/api/v1/investigator/cases",
                      headers={"Authorization": f"Bearer {body['challenge']}"}).status_code in (401, 403)
    assert enter(body["challenge"], wrong(last_code(env))).status_code == 401
    r = enter(body["challenge"], last_code(env))
    assert r.status_code == 200 and r.json()["idToken"].startswith("vs1.")
    assert sess.check(r.json()["idToken"])["uid"] == "inv"
    assert enter(body["challenge"], last_code(env)).status_code == 401     # used once only
    acts = actions(env)
    assert ("login code sent", "email code to box@lab.org") in acts
    assert ("login", "password + email code") in acts
    assert ("login failed", "email code: wrong code") in acts


def test_wrong_password_sends_nothing(env):
    assert login("wrong").status_code == 401
    assert login(email="user@x.org").status_code == 401         # not an investigator
    assert env.sent == []


def test_five_tries_then_locked(env):
    challenge = login().json()["challenge"]
    code = last_code(env)
    for _ in range(4):
        assert enter(challenge, wrong(code)).json()["detail"].startswith("Wrong code")
    assert "Too many wrong tries" in enter(challenge, wrong(code)).json()["detail"]
    assert enter(challenge, code).status_code in (401, 429)            # even the right code is refused now
    assert ("login failed", "email code: too many tries") in actions(env)


def test_expiry_resend_and_replaced_code(env):
    first = login().json()["challenge"]
    assert login().status_code == 429                                  # within a minute: no new mail
    assert len(env.sent) == 1
    allow_resend(env)
    second = login().json()["challenge"]
    assert enter(first, last_code(env)).status_code == 401             # older challenge no longer works
    env.db.store["investigator_email_codes"]["inv"]["expiresAt"] = time.time() - 1
    assert "expired" in enter(second, last_code(env)).json()["detail"]


def test_tampered_or_foreign_challenge(env):
    challenge = login().json()["challenge"]
    head, body, sig = challenge.split(".")
    assert enter(f"{head}.{body}.{sig[:-2]}xx", last_code(env)).status_code == 401
    forged, _ = sess.issue("inv", "inv@x.org")                         # a session token is not a challenge
    assert enter(forged, last_code(env)).status_code == 401


def test_mail_problems(env, monkeypatch):
    monkeypatch.setattr(investigator.mailer, "mail_ready", lambda: False)
    assert login().status_code == 503
    monkeypatch.setattr(investigator.mailer, "mail_ready", lambda: True)

    def boom(*_a):
        raise OSError("smtp down")
    monkeypatch.setattr(investigator.mailer, "send_mail", boom)
    assert login().status_code == 502
    assert ("login code not sent", "email to box@lab.org failed") in actions(env)
    monkeypatch.setattr(investigator.mailer, "send_mail", lambda to, s, t: env.sent.append((to, t)))
    assert login().status_code == 200                                  # a failed send does not block a retry


def test_email_step_off_in_totp_mode(env, monkeypatch):
    challenge = login().json()["challenge"]
    monkeypatch.setenv("INVESTIGATOR_MFA", "totp")
    assert enter(challenge, last_code(env)).status_code == 400
    assert login().status_code == 401                                  # totp asks for the app code
