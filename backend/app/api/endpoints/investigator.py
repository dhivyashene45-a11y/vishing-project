"""
Investigator dashboard API. Passwords are checked by Firebase Auth, the second factor (authenticator
or emailed code, INVESTIGATOR_MFA) and the session by app.core.investigator_session. Every call checks the investigator role on the
server (UID list in .env). Evidence, custody, audit and consent records are append-only; there
is no delete endpoint.
"""
import contextvars
import csv
import hashlib
import io
import json
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Literal, Optional

import requests
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from firebase_admin import auth
from google.cloud.firestore_v1.base_query import FieldFilter
from pydantic import BaseModel, Field

from ...core import investigator_session as sess
from ...core import timing
from ...core.firebase import current_investigator, get_db, investigator_uids
from ...core.timeutil import to_utc, utc_iso, utc_now
from ...models.wav2vec2_model import BACKEND_DIR, get_shared_detector
from ...services import forensics as fx
from ...services import investigator_cache
from ...services import phone_numbers as pn
from ...services import scam_numbers
from ...services import mailer
from ...services.call_logs import _plain as plain_log, owns_log, to_row, user_call_logs

router = APIRouter()
CASE_LIST_SECONDS = 60.0       # the case list is read again at most once a minute (or after a case action)
SIGN_IN_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"


class LoginRequest(BaseModel):
    email: str
    password: str
    code: str = ""          # 6-digit authenticator code (INVESTIGATOR_MFA=totp)


class EmailCodeRequest(BaseModel):
    challenge: str = Field(max_length=2000)
    code: str = Field(pattern=r"^[0-9]{6}$")


@router.get("/investigator/mfa-mode")
def investigator_mfa_mode():
    """Which second factor the login page should ask for (off, totp or email). Not a secret."""
    return {"mode": sess.mfa_mode()}


@router.post("/investigator/login")
def investigator_login(req: LoginRequest):
    api_key = os.environ.get("FIREBASE_WEB_API_KEY", "")
    allowed = investigator_uids()
    if not api_key or not allowed:
        raise HTTPException(status_code=503, detail="Investigator login is not set up in backend/.env.")
    try:
        r = requests.post(SIGN_IN_URL, params={"key": api_key}, timeout=10,
                          json={"email": req.email, "password": req.password, "returnSecureToken": True})
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Could not reach Firebase.")
    data = r.json() if r.status_code == 200 else {}
    db = get_db()
    # Same answer for a wrong password and for a normal user's account.
    if data.get("localId") not in allowed or not data.get("idToken"):
        fx.audit(db, {"email": req.email[:120]}, "login failed", detail="password or role")
        raise HTTPException(status_code=401, detail="Invalid credentials or unauthorized account.")
    who = {"uid": data["localId"], "email": data["email"]}
    if not sess.mfa_required():
        fx.audit(db, who, "login", detail="MFA off")
        return {"email": data["email"], "idToken": data["idToken"], "expiresIn": int(data["expiresIn"])}
    if sess.too_many_fails(who["uid"]):
        fx.audit(db, who, "login failed", detail="locked: too many wrong codes")
        raise HTTPException(status_code=429, detail="Too many wrong codes. Wait 15 minutes.")
    if sess.mfa_mode() == "email":
        return _send_login_code(db, who)
    if not req.code:
        raise HTTPException(status_code=401, detail="Enter the 6-digit code from your authenticator app.")
    problem = sess.verify_code(db, who["uid"], req.code)
    if problem == "not enrolled":
        raise HTTPException(status_code=403, detail="Two-step login is not set up for this account. "
                                                    "Run backend/setup_investigator_mfa.py once.")
    if problem:
        sess.failed(who["uid"])
        fx.audit(db, who, "login failed", detail=problem)
        raise HTTPException(status_code=401, detail="Wrong or already used code.")
    token, seconds = sess.issue(who["uid"], who["email"])
    fx.audit(db, who, "login", detail="password + authenticator code")
    return {"email": data["email"], "idToken": token, "expiresIn": seconds}


def _send_login_code(db, who: dict) -> dict:
    """Password is right: email a 6-digit code to INVESTIGATOR_EMAIL. No session yet."""
    to = sess.investigator_email()
    if not mailer.mail_ready():
        raise HTTPException(status_code=503, detail="Email login codes need SMTP_USER and SMTP_PASSWORD "
                                                    "in backend/.env.")
    try:
        challenge = sess.send_email_code(db, who["uid"], who["email"], to)
    except sess.EmailCodeError as exc:
        if str(exc) == "wait":
            raise HTTPException(status_code=429, detail="A code was sent less than a minute ago. "
                                                        "Use that code, or wait a minute and log in again.")
        fx.audit(db, who, "login code not sent", detail=f"email to {to} failed")
        raise HTTPException(status_code=502, detail="The login code email could not be sent. Check the "
                                                    "SMTP settings in backend/.env.")
    fx.audit(db, who, "login code sent", detail=f"email code to {to}")
    return {"mfa": "email", "challenge": challenge, "sentTo": sess.mask_email(to),
            "expiresIn": sess.EMAIL_CODE_SECONDS}


@router.post("/investigator/login/email-code")
def investigator_email_code(req: EmailCodeRequest):
    """Second step of INVESTIGATOR_MFA=email: the challenge from /login plus the emailed code."""
    if sess.mfa_mode() != "email":
        raise HTTPException(status_code=400, detail="Email login codes are not switched on.")
    c = sess.check_challenge(req.challenge)
    if not c or c.get("uid") not in investigator_uids():
        raise HTTPException(status_code=401, detail="This login step has expired. Log in again.")
    db = get_db()
    who = {"uid": c["uid"], "email": c["email"]}
    if sess.too_many_fails(who["uid"]):
        fx.audit(db, who, "login failed", detail="locked: too many wrong codes")
        raise HTTPException(status_code=429, detail="Too many wrong codes. Wait 15 minutes.")
    problem = sess.check_email_code(db, who["uid"], c.get("nonce", ""), req.code)
    if problem:
        if problem != "expired":
            sess.failed(who["uid"])
        fx.audit(db, who, "login failed", detail=f"email code: {problem}")
        detail = {"expired": "The code has expired or was replaced. Log in again for a new code.",
                  "too many tries": "Too many wrong tries. Log in again for a new code.",
                  }.get(problem, "Wrong code. Please try again.")
        raise HTTPException(status_code=401, detail=detail)
    token, seconds = sess.issue(who["uid"], who["email"])
    fx.audit(db, who, "login", detail="password + email code")
    return {"email": who["email"], "idToken": token, "expiresIn": seconds}


@router.post("/investigator/logout")
def investigator_logout(user: dict = Depends(current_investigator)):
    fx.audit(get_db(), user, "logout")
    return {"ok": True}


# --------------------------------------------------------------------------- who shares with whom
# An investigator sees a user's calls only when BOTH are true:
#   1. the user switched sharing on   (access_grants/{uid}, set through /sharing by that user)
#   2. the investigator accepted it   (investigator_decisions/{uid}, written only here)
# A decision older than the user's latest sharing choice does not count: a new request is pending.
class Decision(BaseModel):
    status: Literal["accepted", "rejected"]


def _account(uid: str):
    """Email and verified flag from Firebase Auth, not from a document the user wrote."""
    try:
        u = auth.get_user(uid)
        return u.email, bool(u.email_verified)
    except Exception:
        return None, False


def _granted(db, investigator: dict) -> dict:
    mine = (investigator.get("email") or "").lower()
    return {d.id: d.to_dict() for d in db.collection("access_grants").where(filter=FieldFilter("granted", "==", True)).stream()
            if mine and (d.to_dict().get("investigatorEmail") or "").lower() == mine}


def _accounts(uids: list) -> dict:
    """_account for many users in one Firebase Auth round trip (up to 100 users per call)."""
    out, uids = {}, list(dict.fromkeys(uids))
    for i in range(0, len(uids), 100):
        chunk = uids[i:i + 100]
        try:
            found = auth.get_users([auth.UidIdentifier(u) for u in chunk])
            for u in found.users:
                out[u.uid] = (u.email, bool(u.email_verified))
            for u in chunk:
                out.setdefault(u, (None, False))      # not found: no account
        except Exception:                             # Auth not reachable as a batch: one by one
            out.update({u: _account(u) for u in chunk})
    return out


def _decision_docs(db, uids: list) -> dict:
    """investigator_decisions for many users in one Firestore round trip."""
    if not uids:
        return {}
    refs = [db.collection("investigator_decisions").document(u) for u in uids]
    return {s.id: ((s.to_dict() or {}) if s.exists else {}) for s in db.get_all(refs)}


def _decision(db, uid: str, grant: dict, doc: dict | None = None) -> str:
    """doc: the user's investigator_decisions document when already read (see _decision_docs)."""
    if doc is None:
        snap = db.collection("investigator_decisions").document(uid).get()
        doc = (snap.to_dict() or {}) if snap.exists else {}
    d = doc
    status = d.get("status", "pending")
    granted_at, decided_at = grant.get("updatedAt"), d.get("decidedAt")
    if (status != "pending" and isinstance(granted_at, datetime) and isinstance(decided_at, datetime)
            and to_utc(granted_at) > to_utc(decided_at)):
        return "pending"            # the user shared again after the decision
    return status


def _cases(db, investigator: dict, include_test: bool = True) -> list:
    """include_test=False leaves out test accounts (test_seed, made by seed_test_data.py)."""
    grants = {uid: g for uid, g in _granted(db, investigator).items()
              if include_test or g.get("test_seed") is not True}
    # one round trip each for the accounts and the decisions (not two per user)
    accounts = _accounts(list(grants))
    decisions = _decision_docs(db, list(grants))
    cases = []
    for uid, grant in grants.items():
        email, verified = accounts.get(uid, (None, False))
        if not email:
            continue
        when = grant.get("updatedAt")
        cases.append({"doc_id": uid, "userEmail": email, "verified": verified,
                      "status": _decision(db, uid, grant, decisions.get(uid, {})),
                      "scope": grant.get("scope") or fx.CONSENT_SCOPE,
                      "requestedAt": utc_iso(when) if isinstance(when, datetime) else None,
                      "test_seed": grant.get("test_seed") is True})
    return cases


_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="dashboard")


def _rows(db, case: dict) -> list:
    return [to_row(x) for x in user_call_logs(db, case["doc_id"], case["userEmail"], case["verified"])]


def _accepted(db, investigator: dict, include_test: bool = True) -> dict:
    """Always read from Firestore: used for access checks."""
    return {c["doc_id"]: c for c in _cases(db, investigator, include_test) if c["status"] == "accepted"}


def _overview(db, investigator: dict, include_test: bool, fresh: bool) -> tuple[list, dict]:
    """Cases and the calls of accepted users, cached (see investigator_cache): while the Firestore
    listeners run, new and changed call logs are applied to this list in place (_patch_overview),
    so every shared log is not read again after each call. Only for the list pages and the alert
    poller; fresh=True reads Firestore again."""
    key = ("overview", id(db), investigator.get("uid"), (investigator.get("email") or "").lower(), include_test)
    hit = None if fresh else investigator_cache.get(key)
    if hit is None:
        version = investigator_cache.version()
        cases = _cases(db, investigator, include_test)
        accepted = [c for c in cases if c["status"] == "accepted"]
        with timing.parallel():
            # each user's call logs in parallel: one round-trip time instead of one per user
            ctxs = [contextvars.copy_context() for _ in accepted]
            rows = list(_POOL.map(lambda pair: pair[0].run(_rows, db, pair[1]), zip(ctxs, accepted)))
        hit = investigator_cache.put(key, (cases, {c["doc_id"]: r for c, r in zip(accepted, rows)}),
                                     if_version=version)
    return hit


def _patch_overview(key, value, changes):
    """Listener changes in call_logs applied to a cached overview: a new or changed log is put in
    its owner's list (same rule as user_call_logs), a removed one is taken out. No Firestore read."""
    cases, calls = value
    accepted = [c for c in cases if c["status"] == "accepted"]
    for change in changes:
        doc = change.document
        for c in accepted:
            calls[c["doc_id"]] = [r for r in calls.get(c["doc_id"], []) if r["doc_id"] != doc.id]
        if change.type.name == "REMOVED":
            continue
        log = plain_log(doc)
        for c in accepted:
            if owns_log(c["doc_id"], c["userEmail"], c["verified"], log):
                rows = calls[c["doc_id"]] + [to_row(log)]
                calls[c["doc_id"]] = sorted(rows, key=lambda r: str(r["timestamp"] or ""), reverse=True)
    return value


investigator_cache.register("call_logs", _patch_overview)


@router.get("/investigator/requests")
def list_requests(include_test: bool = True, fresh: bool = False, user: dict = Depends(current_investigator)):
    cases, calls = _overview(get_db(), user, include_test, fresh)
    for c in cases:
        # No call information, not even counts, before the request is accepted.
        rows = calls.get(c["doc_id"], [])
        c["totalCalls"] = len(rows)
        c["spoofedCalls"] = sum(r["is_spoofed"] for r in rows)
    return cases


@router.post("/investigator/requests/{uid}/decision")
def decide(uid: str, body: Decision, user: dict = Depends(current_investigator)):
    db = get_db()
    if uid not in _granted(db, user):
        raise HTTPException(status_code=404, detail="This user is not sharing with you.")
    db.collection("investigator_decisions").document(uid).set({
        "status": body.status, "decidedBy": user["uid"], "decidedAt": utc_now()})
    investigator_cache.clear()
    fx.audit(db, user, f"request {body.status}", target=uid)
    return {"status": body.status}


@router.get("/investigator/calls")
def list_calls(email: Optional[str] = None, include_test: bool = True, fresh: bool = False,
               user: dict = Depends(current_investigator)):
    db = get_db()
    cases, calls = _overview(db, user, include_test, fresh)
    rows = []
    for c in cases:
        if c["status"] == "accepted" and (not email or c["userEmail"].lower() == email.lower()):
            rows += calls[c["doc_id"]]
    fx.audit(db, user, "view call list", target=email or "all users", detail=f"{len(rows)} calls")
    return sorted(rows, key=lambda r: str(r["timestamp"] or ""), reverse=True)


def _raw_log(db, log_id: str) -> dict | None:
    snap = db.collection("call_logs").document(log_id).get()
    return fx._plain(snap.to_dict() or {}) if snap.exists else None


def _allowed_log(db, user: dict, log_id: str) -> tuple[dict, dict]:
    """The log and its owner's sharing record, only if that user shares with this investigator.
    Reads the one log and checks its owner with the rule of user_call_logs (not every shared log)."""
    log = _raw_log(db, log_id)
    if log is not None:
        for c in _accepted(db, user).values():
            if owns_log(c["doc_id"], c["userEmail"], c["verified"], log):
                return log, c
    raise HTTPException(status_code=404, detail="Call not found, or the user does not share it with you.")


def _analysis(db, log: dict) -> dict:
    net = log.get("network") or {}
    return {"timeline": fx.timeline(db, log), "explanation": fx.explanation(log),
            "model_version": log.get("modelVersion"), "calibration_profile": log.get("calibrationProfile"),
            "threshold": log.get("threshold"), "call_verdict": log.get("callVerdict"),
            "call_risk": log.get("callRiskScore"), "alert_rule": log.get("alertRule"),
            "quality": {"good_speech_seconds": log.get("goodSpeechSeconds"),
                        "quiet_updates": log.get("quietUpdates"), "poor_updates": log.get("poorAudioUpdates"),
                        "loss_pct_mean": net.get("loss_pct_mean"), "loss_pct_max": net.get("loss_pct_max"),
                        "mos_min": net.get("mos_min")},
            "windows": [r for r in log.get("riskTimeline") or []]}


@router.get("/investigator/calls/{log_id}")
def call_detail(log_id: str, user: dict = Depends(current_investigator)):
    db = get_db()
    log, owner = _allowed_log(db, user, log_id)
    in_cases = [e["case_id"] for e in fx._stream(db, "evidence", "call_log_id", log_id)]
    fx.audit(db, user, "view call", target=log_id)
    return {"row": to_row(log | {"doc_id": log_id}), "analysis": _analysis(db, log), "cases": in_cases,
            "owner": {"uid": owner["doc_id"], "email": owner["userEmail"]}}


# --------------------------------------------------------------------------- cases
class NewCase(BaseModel):
    call_log_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,200}$")
    title: str = Field(default="", max_length=120)


class NewEvidence(BaseModel):
    call_log_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,200}$")


class StatusChange(BaseModel):
    status: Literal["open", "under review", "closed"]


class Note(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _case_or_404(db, case_id: str) -> dict:
    case = fx.get_case(db, case_id) if case_id.replace("-", "").isalnum() else None
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found.")
    return case


def _consent_ok(db, user: dict, case: dict) -> bool:
    return case["user_uid"] in _accepted(db, user)


def _case_access(db, user: dict, case_id: str) -> dict:
    """Access stops at once when the user withdraws consent (or the request is not accepted)."""
    case = _case_or_404(db, case_id)
    if not _consent_ok(db, user, case):
        fx.audit(db, user, "access refused", target=case_id, detail="consent withdrawn or not accepted")
        raise HTTPException(status_code=403, detail="The user has withdrawn consent, so this case cannot be opened.")
    return case


@router.get("/investigator/cases")
def cases(include_test: bool = True, user: dict = Depends(current_investigator)):
    """Cached for CASE_LIST_SECONDS; dropped at once by a case action here or a change to the cases,
    sharing or decisions (listeners). Opening a case still checks consent in Firestore."""
    db = get_db()
    key = ("cases", id(db), user.get("uid"), include_test)
    out = investigator_cache.get(key, ttl=CASE_LIST_SECONDS)
    if out is None:
        version = investigator_cache.version()
        ok = _accepted(db, user)
        out = [c | {"consent": c["user_uid"] in ok, "evidence_count": len(fx.case_evidence(db, c["case_id"])),
                    "test_seed": c.get("test_seed") is True}
               for c in fx.list_cases(db) if include_test or c.get("test_seed") is not True]
        investigator_cache.put(key, out, if_version=version)
    fx.audit(db, user, "view case list", detail=f"{len(out)} cases")
    return out


@router.post("/investigator/cases")
def new_case(body: NewCase, user: dict = Depends(current_investigator)):
    db = get_db()
    log, owner = _allowed_log(db, user, body.call_log_id)
    case = fx.open_case(db, user, owner["doc_id"], owner["userEmail"], body.call_log_id, log, body.title)
    investigator_cache.drop("cases")
    fx.audit(db, user, "case opened", target=case["case_id"])
    return case


@router.get("/investigator/cases/{case_id}")
def case_detail(case_id: str, user: dict = Depends(current_investigator)):
    db = get_db()
    case = _case_access(db, user, case_id)
    evidence = []
    for e in fx.case_evidence(db, case_id):
        snap = e["snapshot"]
        evidence.append({k: v for k, v in e.items() if k != "snapshot"}
                        | {"row": to_row(snap | {"doc_id": e["call_log_id"]}), "analysis": _analysis(db, snap)})
    fx.custody(db, case_id, user, "case viewed")
    fx.audit(db, user, "view case", target=case_id)
    return {"case": case, "evidence": evidence, "notes": fx.notes(db, case_id),
            "custody": fx.custody_entries(db, case_id), "consent": fx.consent_history(db, case["user_uid"])}


@router.post("/investigator/cases/{case_id}/evidence")
def add_evidence(case_id: str, body: NewEvidence, user: dict = Depends(current_investigator)):
    db = get_db()
    case = _case_access(db, user, case_id)
    log, owner = _allowed_log(db, user, body.call_log_id)
    if owner["doc_id"] != case["user_uid"]:
        raise HTTPException(status_code=400, detail="This call belongs to another user.")
    e = fx.add_evidence(db, user, case_id, body.call_log_id, log)
    investigator_cache.drop("cases")                # evidence count
    fx.audit(db, user, "evidence acquired", target=e["id"])
    return {k: v for k, v in e.items() if k != "snapshot"}


@router.post("/investigator/cases/{case_id}/evidence/{evidence_id}/verify")
def verify(case_id: str, evidence_id: str, user: dict = Depends(current_investigator)):
    db = get_db()
    _case_access(db, user, case_id)
    match = [e for e in fx.case_evidence(db, case_id) if e["id"] == evidence_id]
    if not match:
        raise HTTPException(status_code=404, detail="Evidence item not found.")
    result = fx.verify_evidence(db, match[0], _raw_log(db, match[0]["call_log_id"]))
    fx.custody(db, case_id, user, "hash verified", evidence_id, result["current_hash"] or "",
               f"result: {result['status']}")
    fx.audit(db, user, "verify hash", target=evidence_id, detail=result["status"])
    return result


@router.post("/investigator/cases/{case_id}/status")
def case_status(case_id: str, body: StatusChange, user: dict = Depends(current_investigator)):
    db = get_db()
    _case_access(db, user, case_id)
    fx.set_status(db, user, case_id, body.status)
    investigator_cache.drop("cases")
    fx.audit(db, user, "case status", target=case_id, detail=body.status)
    return {"status": body.status}


@router.post("/investigator/cases/{case_id}/notes")
def case_note(case_id: str, body: Note, user: dict = Depends(current_investigator)):
    db = get_db()
    _case_access(db, user, case_id)
    note = fx.add_note(db, user, case_id, body.text.strip())
    fx.audit(db, user, "note added", target=case_id)
    return note


@router.get("/investigator/cases/{case_id}/report.pdf")
def case_report(case_id: str, user: dict = Depends(current_investigator)):
    from ...services import report_pdf

    db = get_db()
    case = _case_access(db, user, case_id)
    evidence = fx.case_evidence(db, case_id)
    checks, findings = {}, []
    for e in evidence:
        checks[e["id"]] = fx.verify_evidence(db, e, _raw_log(db, e["call_log_id"]))
        snap, row = e["snapshot"], to_row(e["snapshot"] | {"doc_id": e["call_log_id"]})
        ex = fx.explanation(snap)
        findings.append({
            "evidence_id": e["id"],
            "summary": (f"{row['channel']} call with {row['phone']} - verdict {snap.get('callVerdict') or row['verdict']}; "
                        f"peak risk {row['risk'] if row['risk'] is not None else '-'}%; model {row['model_version'] or '-'}; "
                        f"threshold {snap.get('threshold') if snap.get('threshold') is not None else '-'}. "
                        f"{row['reason']}"),
            "explanation": ex["text"] if ex else "", "timeline": fx.timeline(db, snap)})
    grant = (db.collection("access_grants").document(case["user_uid"]).get().to_dict() or {})
    now = utc_now()
    custody = fx.custody_entries(db, case_id)
    pdf, content_hash = report_pdf.build(case, evidence, checks, custody, findings, fx.notes(db, case_id),
                                         grant, user.get("email", ""), now)
    file_hash = hashlib.sha256(pdf).hexdigest()
    fx.custody(db, case_id, user, "report generated", item_hash=file_hash, detail=f"content hash {content_hash}")
    fx.audit(db, user, "export report", target=case_id, detail=f"pdf sha256 {file_hash}")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="Report_{case_id}.pdf"',
        "X-Report-SHA256": file_hash, "X-Report-Content-SHA256": content_hash})


# --------------------------------------------------------------------------- export, audit, consent
@router.get("/investigator/export")
def export(email: Optional[str] = None, case_id: Optional[str] = None, include_test: bool = True,
           user: dict = Depends(current_investigator)):
    """ZIP: calls.csv, calls.json (and custody.json for a case) + manifest.json with SHA-256 of each file."""
    db = get_db()
    if case_id:
        _case_access(db, user, case_id)
        rows = [to_row(e["snapshot"] | {"doc_id": e["call_log_id"]}) | {"evidence_id": e["id"], "sha256": e["sha256"]}
                for e in fx.case_evidence(db, case_id)]
    else:
        rows = []
        for c in _accepted(db, user, include_test).values():
            if not email or c["userEmail"].lower() == email.lower():
                rows += _rows(db, c)
    files = {"calls.json": json.dumps(rows, indent=2, default=str).encode()}
    out = io.StringIO()
    cols = ["case_id", "doc_id", "userEmail", "phone", "timestamp", "channel", "verdict", "risk", "model_version",
            "calibration_profile", "reason", "evidence_id", "sha256"]
    w = csv.DictWriter(out, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" else v) for k, v in r.items()})
    files["calls.csv"] = out.getvalue().encode()
    if case_id:
        files["custody.json"] = json.dumps(fx.custody_entries(db, case_id), indent=2, default=str).encode()
    manifest = {"generated_at_utc": utc_iso(utc_now()), "generated_by": user.get("email", ""),
                "scope": {"case_id": case_id, "user_email": email}, "hash": "SHA-256",
                "files": {n: {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)} for n, b in files.items()}}
    files["manifest.json"] = json.dumps(manifest, indent=2).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    blob = buf.getvalue()
    digest = hashlib.sha256(blob).hexdigest()
    if case_id:
        fx.custody(db, case_id, user, "exported", item_hash=digest, detail="zip with hash manifest")
    fx.audit(db, user, "export data", target=case_id or email or "all users",
             detail=f"{len(rows)} rows, zip sha256 {digest}")
    name = f"export_{case_id or 'calls'}_{utc_now():%Y%m%dT%H%M%SZ}.zip"
    return Response(blob, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "X-Export-SHA256": digest})


@router.get("/investigator/audit")
def audit_trail(user: dict = Depends(current_investigator)):
    db = get_db()
    out = fx.audit_entries(db)
    fx.audit(db, user, "view audit trail")
    return out


@router.get("/investigator/consent/{uid}")
def consent(uid: str, user: dict = Depends(current_investigator)):
    db = get_db()
    if uid not in _granted(db, user) and not any(c["user_uid"] == uid for c in fx.list_cases(db)):
        raise HTTPException(status_code=404, detail="No consent record for this user.")
    fx.audit(db, user, "view consent", target=uid)
    return fx.consent_history(db, uid)


# --------------------------------------------------------------------------- blocklist
class BlockRequest(BaseModel):
    number: str = Field(min_length=3, max_length=40)
    reason: str = Field(min_length=3, max_length=200)
    case_id: str = Field(default="", max_length=40, pattern=r"^[A-Za-z0-9-]*$")
    review_date: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")


class UnblockRequest(BaseModel):
    reason: str = Field(default="", max_length=200)


def _blocked_number(raw: str) -> str:
    number = pn.normalize(raw)
    if number is None:
        raise HTTPException(status_code=400, detail="This is not a valid phone number.")
    return number


@router.get("/investigator/blocklist")
def blocklist(user: dict = Depends(current_investigator)):
    db = get_db()
    rows = scam_numbers.active(db)
    fx.audit(db, user, "view blocklist", detail=f"{len(rows)} numbers")
    return rows


@router.post("/investigator/blocklist")
def block_number(body: BlockRequest, user: dict = Depends(current_investigator)):
    """Block a number for every app user. Recorded in the audit trail and, with a case, its custody log."""
    db = get_db()
    number = _blocked_number(body.number)
    case_id = body.case_id.strip().upper()
    if case_id:
        _case_access(db, user, case_id)
    if scam_numbers.entry(db, number):
        raise HTTPException(status_code=409, detail="This number is already on the blocklist.")
    review = body.review_date or None
    if review:
        try:
            datetime.strptime(review, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="The review date is not a valid date.")
    row = scam_numbers.block(db, number, body.reason.strip(), user, case_id, review or "")
    detail = f"reason: {body.reason.strip()}" + (f"; review {review}" if review else "")
    fx.audit(db, user, "number blocked", target=number, detail=detail + (f"; case {case_id}" if case_id else ""))
    if case_id:
        fx.custody(db, case_id, user, "number blocked", detail=f"{number}; {detail}")
    return row


@router.post("/investigator/blocklist/{number}/unblock")
def unblock_number(number: str, body: UnblockRequest | None = None, user: dict = Depends(current_investigator)):
    db = get_db()
    number = _blocked_number(number)
    reason = (body.reason.strip() if body else "")
    old = scam_numbers.unblock(db, number, user, reason)
    if old is None:
        raise HTTPException(status_code=404, detail="This number is not on the blocklist.")
    detail = f"reason: {reason}" if reason else "no reason given"
    case_id = old.get("caseId")
    fx.audit(db, user, "number unblocked", target=number, detail=detail + (f"; case {case_id}" if case_id else ""))
    if case_id and fx.get_case(db, case_id):
        fx.custody(db, case_id, user, "number unblocked", detail=f"{number}; {detail}")
    return {"number": number, "active": False}


# --------------------------------------------------------------------------- model
def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@router.get("/investigator/model")
def model_status(user: dict = Depends(current_investigator)):
    """Measured results, read from the evaluation files. None if a file is missing."""
    try:
        det = get_shared_detector()
        info = det.info() | {"voip_profile": {k: det.profile("voip").get(k) for k in (
            "threshold", "min_good_seconds", "min_snr_db", "max_loss_pct", "verdict_enabled", "model_version")}}
    except Exception:
        info = None
    test = _read_json(BACKEND_DIR / "models" / "spoof_w2v2_v3" / "test_metrics.json") or {}
    v4 = _read_json(BACKEND_DIR / "models" / "spoof_w2v2_v4" / "test_metrics.json") or {}
    return {"model": info,
            "dataset_test": test.get("overall_at_dev_threshold"),
            "voip_test_v4": v4.get("overall_at_dev_threshold"),
            "device_test": _read_json(BACKEND_DIR / "device_eval_v3_metrics.json")}
