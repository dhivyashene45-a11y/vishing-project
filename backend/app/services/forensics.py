"""
Forensic records for the investigator dashboard. Written only by the backend (Admin SDK);
firestore.rules deny every client access to these collections.

  cases/{case_id}             case ID, investigator, status, custody head
  case_notes/{id}             append-only notes (who, when, text)
  evidence/{evidence_id}      a frozen copy of one call log + its SHA-256 at acquisition
  custody/{case_id-seq}       append-only chain of custody, one hash chain per case
  audit_log/{seq}             investigator audit trail (logins, views, exports), one hash chain
  consent_events/{uid-seq}    the user's sharing choices, one hash chain per user
  forensic_meta/{name}        counters and chain heads

Every record is append-only: there is no update or delete path in this module except the
case status field (and that change is itself written to the custody chain).
Hashes: SHA-256 of the previous hash + canonical JSON (sorted keys, UTC ISO-8601 times),
see app.core.timeutil.evidence_hash.
"""
from __future__ import annotations

import statistics
import threading
from datetime import datetime

from google.cloud.firestore_v1.base_query import FieldFilter

from ..core.timeutil import evidence_hash, utc_iso, utc_now
from . import investigator_cache

CASE_STATUSES = ("open", "under review", "closed")
CONSENT_SCOPE = ["call logs", "detection results", "risk timeline"]      # never audio
_lock = threading.Lock()          # one backend process: keeps every chain in order


# ------------------------------------------------------------------ helpers
def _meta(db, name: str) -> dict:
    snap = db.collection("forensic_meta").document(name).get()
    return (snap.to_dict() or {}) if snap.exists else {}


def _set_meta(db, name: str, data: dict) -> None:
    db.collection("forensic_meta").document(name).set(data)


def _plain(value):
    """Firestore values -> JSON-safe values (times as UTC ISO strings)."""
    if isinstance(value, datetime):
        return utc_iso(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _append(db, collection: str, doc_id: str, head_name: str, record: dict) -> dict:
    """Adds one record to a hash chain. The caller holds _lock."""
    head = _meta(db, head_name)
    seq = int(head.get("seq", 0)) + 1
    prev = head.get("head", "")
    entry = {**record, "seq": seq, "at": utc_iso(utc_now())}
    entry["prev_hash"] = prev
    entry["entry_hash"] = evidence_hash({k: v for k, v in entry.items() if k != "entry_hash"}, prev)
    db.collection(collection).document(doc_id.format(seq=seq)).set(entry)
    _set_meta(db, head_name, {"seq": seq, "head": entry["entry_hash"]})
    return entry


def verify_chain(entries: list) -> dict:
    """Recomputes every hash. 'ok' only if nothing was changed, removed or put in between."""
    prev = ""
    for i, e in enumerate(sorted(entries, key=lambda x: x["seq"])):
        body = {k: v for k, v in e.items() if k != "entry_hash"}
        if e["seq"] != i + 1 or e.get("prev_hash") != prev or evidence_hash(body, prev) != e.get("entry_hash"):
            return {"ok": False, "broken_at": e["seq"], "entries": len(entries)}
        prev = e["entry_hash"]
    return {"ok": True, "broken_at": None, "entries": len(entries), "head": prev or None}


def _stream(db, collection: str, field: str, value) -> list:
    return [s.to_dict() | {"id": s.id} for s in db.collection(collection).where(filter=FieldFilter(field, "==", value)).stream()]


# ------------------------------------------------------------------ audit trail
def audit(db, investigator: dict, action: str, target: str = "", detail: str = "") -> dict:
    with _lock:
        return _append(db, "audit_log", "A{seq:08d}", "audit", {
            "investigator_uid": investigator.get("uid", ""), "investigator": investigator.get("email", ""),
            "action": action, "target": target, "detail": detail[:300]})


def audit_entries(db, limit: int = 300) -> dict:
    entries = [s.to_dict() for s in db.collection("audit_log").stream()]
    check = verify_chain(entries)
    return {"chain": check, "entries": sorted(entries, key=lambda e: e["seq"], reverse=True)[:limit]}


# ------------------------------------------------------------------ consent
def record_consent(db, uid: str, email: str, granted: bool, investigator_email: str,
                   source: str = "app settings", tags: dict | None = None) -> dict:
    """The user's own choice. Also writes access_grants/{uid}, which the dashboard filters on.
    source: where the choice was made. tags: extra fields on the grant (test_seed for test accounts)."""
    with _lock:
        event = _append(db, "consent_events", uid + "-{seq:05d}", f"consent_{uid}", {
            "uid": uid, "user_email": email, "granted": granted,
            "scope": CONSENT_SCOPE if granted else [], "investigator_email": investigator_email,
            "source": source})
    db.collection("access_grants").document(uid).set({
        "granted": granted, "userEmail": email, "investigatorEmail": investigator_email,
        "updatedAt": utc_now(), "scope": CONSENT_SCOPE if granted else [], **(tags or {})})
    investigator_cache.clear()          # the dashboard must see the change at once
    return event


def consent_history(db, uid: str) -> dict:
    entries = _stream(db, "consent_events", "uid", uid)
    return {"chain": verify_chain([{k: v for k, v in e.items() if k != "id"} for e in entries]),
            "events": sorted(entries, key=lambda e: e["seq"])}


# ------------------------------------------------------------------ cases and custody
def custody(db, case_id: str, investigator: dict, action: str, evidence_id: str = "",
            item_hash: str = "", detail: str = "") -> dict:
    with _lock:
        return _append(db, "custody", case_id + "-{seq:05d}", f"custody_{case_id}", {
            "case_id": case_id, "evidence_id": evidence_id, "action": action,
            "by": investigator.get("email", ""), "by_uid": investigator.get("uid", ""),
            "item_hash": item_hash, "detail": detail[:300]})


def custody_entries(db, case_id: str) -> dict:
    entries = [{k: v for k, v in e.items() if k != "id"} for e in _stream(db, "custody", "case_id", case_id)]
    return {"chain": verify_chain(entries), "entries": sorted(entries, key=lambda e: e["seq"])}


def get_case(db, case_id: str) -> dict | None:
    snap = db.collection("cases").document(case_id).get()
    return (snap.to_dict() or {}) | {"case_id": case_id} if snap.exists else None


def list_cases(db) -> list:
    return sorted((s.to_dict() | {"case_id": s.id} for s in db.collection("cases").stream()),
                  key=lambda c: c.get("created_at", ""), reverse=True)


def _snapshot(log: dict) -> dict:
    return {k: v for k, v in log.items() if k != "doc_id"}


def open_case(db, investigator: dict, user_uid: str, user_email: str, log_id: str, log: dict,
              title: str = "") -> dict:
    with _lock:
        n = int(_meta(db, "cases").get("seq", 0)) + 1
        _set_meta(db, "cases", {"seq": n})
    now = utc_now()
    case_id = f"VS-{now.year}-{n:04d}"
    db.collection("cases").document(case_id).set({
        "title": title or f"In-app/SIM call {log.get('phone_number', '')}".strip(),
        "user_uid": user_uid, "user_email": user_email,
        "investigator": investigator.get("email", ""), "investigator_uid": investigator.get("uid", ""),
        "status": "open", "created_at": utc_iso(now)})
    custody(db, case_id, investigator, "case opened", detail=f"for {user_email}")
    add_evidence(db, investigator, case_id, log_id, log)
    return get_case(db, case_id)


def add_evidence(db, investigator: dict, case_id: str, log_id: str, log: dict) -> dict:
    """Acquisition: freezes the call log as it is now and hashes it."""
    for e in _stream(db, "evidence", "case_id", case_id):
        if e["call_log_id"] == log_id:
            return e
    snap = _plain(_snapshot(log))
    digest = evidence_hash(snap)
    with _lock:
        n = int(_meta(db, f"evidence_{case_id}").get("seq", 0)) + 1
        _set_meta(db, f"evidence_{case_id}", {"seq": n})
    evidence_id = f"{case_id}-E{n:02d}"
    record = {"case_id": case_id, "call_log_id": log_id, "channel": log.get("channel") or "cellular",
              "acquired_at": utc_iso(utc_now()), "acquired_by": investigator.get("email", ""),
              "sha256": digest, "hash_method": "SHA-256 of canonical JSON (sorted keys, UTC times)",
              "snapshot": snap}
    db.collection("evidence").document(evidence_id).set(record)
    custody(db, case_id, investigator, "evidence acquired", evidence_id, digest,
            f"call log {log_id} ({record['channel']})")
    return record | {"id": evidence_id}


def case_evidence(db, case_id: str) -> list:
    return sorted(_stream(db, "evidence", "case_id", case_id), key=lambda e: e["id"])


def verify_evidence(db, evidence: dict, live_log: dict | None) -> dict:
    """match: the call log is unchanged since acquisition. modified: it changed.
    The frozen copy is checked as well, so an edited evidence record is also caught."""
    stored_ok = evidence_hash(evidence["snapshot"]) == evidence["sha256"]
    if live_log is None:
        live, status = None, "source missing"
    else:
        live = evidence_hash(_plain(_snapshot(live_log)))
        status = "match" if live == evidence["sha256"] and stored_ok else "modified"
    if not stored_ok:
        status = "evidence record altered"
    return {"status": status, "acquired_hash": evidence["sha256"], "current_hash": live,
            "evidence_record_intact": stored_ok, "checked_at": utc_iso(utc_now())}


def set_status(db, investigator: dict, case_id: str, status: str) -> None:
    db.collection("cases").document(case_id).update({"status": status, "updated_at": utc_iso(utc_now())})
    custody(db, case_id, investigator, "status changed", detail=f"to {status}")


def add_note(db, investigator: dict, case_id: str, text: str) -> dict:
    with _lock:
        note = _append(db, "case_notes", case_id + "-N{seq:04d}", f"notes_{case_id}", {
            "case_id": case_id, "by": investigator.get("email", ""), "text": text})
    custody(db, case_id, investigator, "note added", item_hash=note["entry_hash"])
    return note


def notes(db, case_id: str) -> list:
    return sorted(_stream(db, "case_notes", "case_id", case_id), key=lambda n: n["seq"])


# ------------------------------------------------------------------ analysis
def explanation(log: dict) -> dict | None:
    """
    Temporal occlusion (leave-one-window-out): how much the call score (median window margin)
    changes when one 4 s window is left out. The audio is not kept, so audio-level SHAP/LIME
    cannot be computed after the call; this explains the decision rule that was actually used.
    """
    rows = [r for r in log.get("riskTimeline") or [] if isinstance(r.get("window_margin"), (int, float))]
    if len(rows) < 2:
        return None
    m = [float(r["window_margin"]) for r in rows]
    full = statistics.median(m)
    effects, flips = [], 0
    for i, r in enumerate(rows):
        rest = statistics.median(m[:i] + m[i + 1:])
        flips += (rest >= 0) != (full >= 0)
        effects.append({"t": r["t"], "window_margin": m[i], "effect": round(full - rest, 3)})
    above = sum(x >= 0 for x in m)
    top = sorted(effects, key=lambda e: abs(e["effect"]), reverse=True)[:5]
    biggest = max(abs(e["effect"]) for e in effects)
    side = "AI" if full >= 0 else "human"
    text = (f"{above} of {len(m)} scored windows were on the AI side of the threshold. "
            f"The call score (median margin {full:+.2f}) points to {side}. "
            f"Leaving out any single window moves it by at most {biggest:.2f}; "
            + (f"leaving out {flips} of the windows would change the verdict, so treat it as weak evidence."
               if flips else "no single window changes the verdict."))
    return {"method": "temporal occlusion (leave-one-window-out on the median)", "call_margin": round(full, 3),
            "windows": len(m), "windows_ai_side": above, "max_single_effect": round(biggest, 3),
            "verdict_flips": flips, "top_windows": top, "all": effects, "text": text}


def _when(value) -> str | None:
    return utc_iso(value) if isinstance(value, datetime) else value if isinstance(value, str) else None


def _dt(value) -> datetime | None:
    from ..core.timeutil import to_utc
    if isinstance(value, datetime):
        return to_utc(value)
    try:
        return to_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00"))) if value else None
    except ValueError:
        return None


def timeline(db, log: dict) -> list:
    """Events of one call, in UTC. Only what was recorded; nothing is estimated except where
    marked (score updates are placed at call start + seconds of audio)."""
    from datetime import timedelta

    events = []
    start = _dt(log.get("callStartedAt"))
    if log.get("preCallRisk"):
        p = log["preCallRisk"]
        events.append({"at": _when(start), "kind": "pre-call risk",
                       "detail": f"{p.get('level', '?')}: " + ("; ".join(p.get("reasons") or []) or "no warning")})
    if start:
        events.append({"at": utc_iso(start), "kind": "call start", "detail": log.get("direction") or ""})
    for r in log.get("riskTimeline") or []:
        at = utc_iso(start + timedelta(seconds=float(r["t"]))) if start and r.get("t") is not None else None
        bits = [f"call risk {round(100 * r['risk'])}%" if r.get("risk") is not None else "",
                f"window margin {r['window_margin']:+.2f}" if r.get("window_margin") is not None else "",
                f"SNR {r['snr_db']} dB" if r.get("snr_db") is not None else "",
                f"loss {r['loss']}%" if r.get("loss") is not None else ""]
        events.append({"at": at, "kind": "score update", "approx": True, "offset_s": r.get("t"),
                       "detail": ", ".join(b for b in bits if b)})
    if log.get("alertTimeSeconds") is not None:
        at = utc_iso(start + timedelta(seconds=float(log["alertTimeSeconds"]))) if start else None
        events.append({"at": at, "kind": "alert", "offset_s": log["alertTimeSeconds"],
                       "detail": "AI-voice alert shown to the user"})
    end = log.get("callEndedAt") or log.get("timestamp")
    events.append({"at": _when(end), "kind": "call end",
                   "detail": f"{log.get('callVerdict') or log.get('status') or ''}. {log.get('terminationReason') or ''}".strip()})
    if log.get("autoDropped"):
        events.append({"at": _when(end), "kind": "user action", "detail": "call dropped automatically"})
    number, owner = log.get("phone_number"), log.get("ownerUid")
    if number and owner and number.startswith("+"):
        rep = db.collection("number_reports").document(number).collection("by").document(owner).get()
        if rep.exists:
            events.append({"at": _when((rep.to_dict() or {}).get("at")), "kind": "user action",
                           "detail": f"user reported the number ({(rep.to_dict() or {}).get('reason', '')})"})
    return sorted(events, key=lambda e: e["at"] or "9999")
