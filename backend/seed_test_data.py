"""
Test accounts with REAL system output, so the investigator dashboard can be checked with more
than one user. Nothing here is a hand-made result: every verdict, window score, explanation,
audio-quality figure and hash comes from the backend's own code run on recorded audio.

    python seed_test_data.py              # dry run: shows what would be created, writes nothing
    python seed_test_data.py --apply      # creates it (refuses if test data already exists)
    python seed_test_data.py --remove     # deletes everything this script created

What is created (all tagged test_seed=true, UIDs vs-test-NN):
  - 12 Firebase Auth users "Test User NN", testuserNN@vs-test.invalid (a reserved domain that can
    never receive mail), no password (nobody can sign in), phone numbers +44 7700 900101-112
    (Ofcom's range reserved for drama/fiction: never a real person's number).
    Users 01-07: number set on the Auth account (the system treats that as verified);
    08-12: number typed in (not verified).
  - Sharing (consent) through forensics.record_consent, the code the app's sharing switch uses,
    with source "seed_test_data.py (test account)": 8 accepted, 2 pending, 1 withdrawn, 1 declined.
    Decisions are stored with decidedBy "seed_test_data.py (test account)". No audit-trail entries
    are written: the audit trail shows only real investigator actions.
  - Number reports (same record as POST /numbers/report): user 10's number by users 01-03,
    user 11's number by user 04, so pre-call risk includes "reported" cases.
  - About 70 calls over the last 30 days:
      VoIP: a clip received through Agora (data/voip_batch/received, dev/test groups only) is fed
            in 2 s int16 chunks into StreamingSession (voip profile, model v4), exactly as the
            phone streams it; the log is built by voip.voip_log_record, the same function
            finish_call uses (pre-call risk included). Agora network figures are the ones
            measured when that clip was received (received.csv), not invented.
      SIM:  the app's own steps (6 s window every 2 s, silent windows skipped, at most 60) with
            the speaker profile (model v3), and the same fields the app writes. The app stores
            no per-window scores and no AI verdict for SIM calls (speakerphone verdict is off),
            so these logs have none either: they are "Uncertain", as real SIM logs are.
    Only the receiving user's log is written (in a live call both phones write one).
  - Cases: AI-likely calls of accepted users grouped into about 6 cases through the forensic
    service the case API uses (open_case, add_evidence, set_status, add_note), with the custody
    "by" field "seed_test_data.py (test account)". Evidence hashes are computed by that code.

Not touched: the audit trail, the case number counter (removed cases leave a gap; case numbers
are never reused), evaluation files (data/...): evaluation scripts read files, never call_logs,
and voip_eval.save_result skips test_seed calls.
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")
for p in BASE.glob("*firebase-adminsdk*.json"):
    os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", str(p))

ACTOR = {"uid": "seed_test_data", "email": "seed_test_data.py (test account)"}
TAG = {"test_seed": True}
SEED = 20261207
RECEIVED = BASE / "data" / "voip_batch" / "received.csv"
N_USERS = 12
UID = "vs-test-{:02d}".format
SHARING = {**{i: "accepted" for i in range(1, 9)}, 9: "pending", 10: "pending", 11: "withdrawn", 12: "declined"}
VERIFIED = set(range(1, 8))
REPORTS = {10: [1, 2, 3], 11: [4]}            # reported user -> users who report the number
AI_CALLERS = [10, 11, 12]
N_VOIP_REAL, N_VOIP_SHORT, N_VOIP_AI, N_SIM_REAL, N_SIM_AI = 38, 3, 13, 12, 2
MYT = timezone(timedelta(hours=8))
CASE_STATUSES = ["open", "open", "under review", "under review", "closed", "closed"]
SR = 16000


def user(i: int) -> dict:
    return {"i": i, "uid": UID(i), "name": f"Test User {i:02d}", "email": f"testuser{i:02d}@vs-test.invalid",
            "number": f"+447700900{100 + i}", "verified": i in VERIFIED, "sharing": SHARING[i]}


# ---------------------------------------------------------------- plan (no Firebase, no model)
def clips() -> dict:
    rows = [r for r in csv.DictReader(open(RECEIVED, encoding="utf-8"))
            if r["valid"] == "yes" and r["group"] in ("dev", "test")]
    return {"real": [r for r in rows if r["label"] == "real"], "ai": [r for r in rows if r["label"] == "ai"]}


def call_time(rng: random.Random, now: datetime) -> datetime:
    """A start time (UTC) in the last 30 days; mostly daytime in Malaysia (MYT), some evening and night."""
    day = now.astimezone(MYT) - timedelta(days=rng.randint(0, 29))
    hour = rng.choices([rng.randint(8, 17), rng.randint(18, 22), rng.randint(0, 6)], [70, 22, 8])[0]
    t = day.replace(hour=hour, minute=rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0)
    t = t if t < now - timedelta(minutes=5) else t - timedelta(days=1)
    return t.astimezone(timezone.utc)


def plan(now: datetime) -> dict:
    rng = random.Random(SEED)
    pool = clips()
    for v in pool.values():
        rng.shuffle(v)
    real, ai = iter(pool["real"]), iter(pool["ai"])
    users = [user(i) for i in range(1, N_USERS + 1)]
    owners = [u["i"] for u in users]
    weights = [3 if SHARING[i] == "accepted" else 1 for i in owners]
    accepted = [i for i in owners if SHARING[i] == "accepted"]
    calls = []

    def add(kind, clip, owner, caller=None, seconds=None, sim_number=None, contact=""):
        calls.append({"n": len(calls) + 1, "kind": kind, "clip": clip, "owner": owner, "caller": caller,
                      "seconds": seconds, "sim_number": sim_number, "contact": contact,
                      "start": call_time(rng, now)})

    for k in range(N_VOIP_REAL + N_VOIP_SHORT):
        owner = rng.choices(owners, weights)[0]
        caller = rng.choice([i for i in range(1, 10) if i != owner])
        add("voip", next(real), owner, caller, seconds=rng.randint(12, 17) if k >= N_VOIP_REAL else None)
    for k in range(N_VOIP_AI):
        owner = accepted[k % len(accepted)] if k < 10 else rng.choices(owners, weights)[0]
        add("voip", next(ai), owner, rng.choice([c for c in AI_CALLERS if c != owner]))
    for k in range(N_SIM_REAL + N_SIM_AI):
        owner = rng.choices(owners, weights)[0]
        named = rng.random() < 0.35
        add("sim", next(real) if k < N_SIM_REAL else next(ai), owner,
            sim_number=f"+447700900{200 + rng.randint(1, 60)}",
            contact=f"Test Contact {rng.randint(1, 20):02d}" if named else "Unknown Caller")
    calls.sort(key=lambda c: c["start"])
    for n, c in enumerate(calls, 1):
        c["n"] = n
    return {"users": users, "calls": calls}


def show_plan(p: dict) -> None:
    users, calls = p["users"], p["calls"]
    share = Counter(u["sharing"] for u in users)
    voip = [c for c in calls if c["kind"] == "voip"]
    sim = [c for c in calls if c["kind"] == "sim"]
    label = lambda cs, lab: sum(c["clip"]["label"] == lab for c in cs)
    myt = lambda c: c["start"].astimezone(MYT).hour
    hours = Counter("08-17" if 8 <= myt(c) <= 17 else "18-23" if myt(c) >= 18 else "00-07" for c in calls)
    days = sorted(c["start"] for c in calls)
    pre = Counter()
    by_i = {u["i"]: u for u in users}
    for c in voip:
        reps = len(REPORTS.get(c["caller"], []))
        v = by_i[c["caller"]]["verified"]
        pre["high" if reps >= 3 or (reps and not v) else "medium" if (reps or not v) else "low"] += 1
    owners_seen = Counter(c["owner"] for c in calls)
    visible = sum(n for i, n in owners_seen.items() if SHARING[i] == "accepted")
    n_short = sum(c["seconds"] is not None for c in voip)
    groups = Counter(c["clip"]["group"] for c in calls)
    rows = [
        ("Firebase Auth users", 12, "Test User 01-12, testuserNN@vs-test.invalid, no password"),
        ("  phone numbers", 12, "+44 7700 900101-112 (Ofcom drama range); 01-07 verified, 08-12 typed in"),
        ("Firestore users/ profiles", 12, ""),
        ("phone_index entries", 12, ""),
        ("Sharing", 12, f"accepted {share['accepted']}, pending {share['pending']}, "
                        f"withdrawn {share['withdrawn']}, declined {share['declined']}"),
        ("  consent events", sum(1 + (u["sharing"] == "withdrawn") for u in users), "withdrawn user: on, then off"),
        ("  investigator decisions", share["accepted"] + share["declined"] + share["withdrawn"],
         "decidedBy seed_test_data.py (test account)"),
        ("Number reports", sum(len(v) for v in REPORTS.values()), "user 10's number by 01-03, user 11's by 04"),
        ("Calls", len(calls), f"{days[0]:%Y-%m-%d} .. {days[-1]:%Y-%m-%d}; start time (MYT) "
                              f"08-17: {hours['08-17']}, 18-23: {hours['18-23']}, 00-07: {hours['00-07']}"),
        ("  VoIP, model v4", len(voip), f"real-voice clips {label(voip, 'real')} ({n_short} cut short, < 20 s), "
                                        f"AI clips {label(voip, 'ai')}"),
        ("    voip_calls records", len(voip), ""),
        ("    pre-call risk", len(voip), f"low {pre['low']}, medium {pre['medium']}, high {pre['high']} "
                                         "(computed by the precheck code)"),
        ("  SIM, model v3", len(sim), f"real-voice clips {label(sim, 'real')}, AI clips {label(sim, 'ai')}; "
                                      "no SIM verdict, so 'Uncertain'"),
        ("  visible on dashboard", visible, "calls of the 8 accepted users"),
        ("  clips used", len(calls), f"all different; dev {groups['dev']}, test {groups['test']}"),
        ("Cases", f"~{len(CASE_STATUSES)}", "AI-likely calls of accepted users; 2 open, 2 under review, 2 closed"),
        ("  evidence items", "1/call", "SHA-256 by the evidence code"),
        ("  case notes", f"~{len(CASE_STATUSES)}", "one short neutral note per case"),
        ("  custody entries", "auto", "case opened, evidence acquired, note added, status changed"),
        ("Audit-trail entries", 0, "only your own actions appear there"),
    ]
    print("DRY RUN - nothing is written.\n")
    for name, count, note in rows:
        print(f"{name:<28}{str(count):>7}   {note}")
    print(f"\nVerdicts are decided by the detector at --apply. From the clip labels, expect about "
          f"{label(voip, 'real') - n_short} Human likely, {label(voip, 'ai')} AI likely and "
          f"{n_short + len(sim)} Uncertain (if the model disagrees with a label, its result is kept).")
    print("\nRun with --apply to create it (about 5-10 minutes: every clip is run through the model).")


# ---------------------------------------------------------------- apply
def chunks_int16(x):
    """The phone's stream: 16-bit PCM, 2 s per message, decoded like the WebSocket does."""
    import numpy as np
    from app.api.websocket.detection import _decode
    pcm = (np.clip(x, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    step = 2 * SR * 2
    for i in range(0, len(pcm), step):
        yield _decode(pcm[i:i + step], "int16")


def read_clip(clip: dict, seconds: int | None):
    import soundfile as sf
    x, sr = sf.read(BASE / "data" / "voip_batch" / clip["file"], dtype="float32", always_2d=False)
    x = x if x.ndim == 1 else x.mean(axis=1)
    if sr != SR:
        raise SystemExit(f"{clip['file']}: {sr} Hz, expected 16000")
    return x[: seconds * SR] if seconds else x


def source_of(clip: dict) -> dict:
    return {"clip_id": clip["clip_id"], "group": clip["group"], "label": clip["label"],
            "source": f"{clip['source']} / {clip['tool']}", "file_sha256": clip["sha256"]}


def run_voip(db, c: dict, users: dict) -> tuple[str, dict, dict]:
    from app.api.endpoints import voip
    from app.models.wav2vec2_model import session_store

    owner, caller = users[c["owner"]], users[c["caller"]]
    x = read_clip(c["clip"], c["seconds"])
    key = f"{owner['uid']}:seed{c['n']}"
    session = session_store.get(key, "voip")
    for chunk in chunks_int16(x):
        session.add_chunk(chunk, SR)
    result = session_store.close(key) or {}
    audio_s = len(x) / SR
    accepted = c["start"] + timedelta(seconds=4)
    ended = accepted + timedelta(seconds=round(audio_s))
    call_id = f"vstest{c['n']:03d}"
    call = {"callerUid": caller["uid"], "calleeUid": owner["uid"], "callerNumber": caller["number"],
            "status": "ended", "createdAt": c["start"], "acceptedAt": accepted, "endedAt": ended,
            "simulated": False, **TAG}
    record = voip.voip_log_record(db, call_id, call, owner["uid"], owner["email"], result, ended)
    # Replay is faster than real time: the alert time is the audio time, not the computer's clock.
    if record.get("alertTimeSeconds") is not None:
        record["alertTimeSeconds"] = result.get("alert_time_seconds")
    clip = c["clip"]
    record["network"] = {"loss_pct_mean": float(clip["loss_pct_mean"]), "loss_pct_max": float(clip["loss_pct_max"]),
                         "mos_min": float(clip["mos_min"]), "frozen_rate_last": float(clip["frozen_rate"]),
                         "source": "measured when this clip was received through Agora"}
    record |= {"timestamp": ended + timedelta(seconds=1), "test_seed_source": source_of(clip), **TAG}
    return call_id, call, record


def run_sim(c: dict, users: dict) -> dict:
    """The app's SIM loop (call_stream_processor.dart) with the backend's /calls/analyze scoring."""
    import numpy as np
    import main as backend_main
    from app.models.wav2vec2_model import get_shared_detector

    owner = users[c["owner"]]
    x = np.concatenate(list(chunks_int16(read_clip(c["clip"], None))))
    det = get_shared_detector()
    analyses = silent = checked = 0
    sum_rms = max_rms = 0.0
    for end in range(6 * SR, len(x) + 1, 2 * SR):            # 6 s window every 2 s of new audio
        window = x[end - 6 * SR:end]
        level = float(np.sqrt(np.mean(window ** 2)))
        checked += 1
        sum_rms += level
        max_rms = max(max_rms, level)
        if level < 0.008:                                      # _silentRms
            silent += 1
            continue
        det.analyze(window, SR, "speaker")                     # what /api/v1/calls/analyze runs
        analyses += 1
        if analyses >= 60:                                     # _maxAnalyses
            break
    _, flags = backend_main.evaluate_caller_id_risk(c["sim_number"], 0)
    ended = c["start"] + timedelta(seconds=round(len(x) / SR))
    return {"ownerUid": owner["uid"], "userEmail": owner["email"], "phone_number": c["sim_number"],
            "contact_name": c["contact"], "status": "Uncertain" if analyses else "No speech",
            "isSpoofed": False, "contact_type": "Unknown" if c["contact"] == "Unknown Caller" else "Saved Contact",
            "confidenceScore": 0.0,                            # tracker not updated: SIM verdict is off
            "terminationReason": ("Uncertain - speakerphone mode cannot reliably judge this voice; verify the caller"
                                  if analyses else ""),
            "analysesCount": analyses, "micSilentWindows": silent, "callerIdFlags": flags,
            "audioSource": "seed_test_data.py (received clip, no microphone)", "micMaxRms": round(max_rms, 5),
            "micMeanRms": round(sum_rms / checked, 5) if checked else 0.0, "recordingFile": "",
            "autoDropped": False, "direction": "incoming", "modelVersion": det.model_version("speaker"),
            "duration": f"{(ended - c['start']).seconds // 60:02d}:{(ended - c['start']).seconds % 60:02d}",
            "timestamp": ended, "test_seed_source": source_of(c["clip"]), **TAG}


def existing(db, auth) -> list:
    found = []
    for i in range(1, N_USERS + 1):
        try:
            auth.get_user(UID(i))
            found.append(UID(i))
        except auth.UserNotFoundError:
            pass
    return found


def apply(now: datetime) -> None:
    from firebase_admin import auth

    from app.core.firebase import get_db
    from app.core.investigator_session import investigator_email
    from app.models.wav2vec2_model import get_shared_detector
    from app.services import forensics as fx
    from app.services import phone_numbers as pn
    from app.core.timeutil import utc_now

    db = get_db()
    if existing(db, auth):
        raise SystemExit("Test accounts already exist. Run --remove first.")
    p = plan(now)
    users = {u["i"]: u for u in p["users"]}
    inv_email = investigator_email()
    print(f"Investigator address for sharing: {inv_email}")
    get_shared_detector()
    print("Model loaded.")

    for u in users.values():
        auth.create_user(uid=u["uid"], email=u["email"], email_verified=True, display_name=u["name"],
                         phone_number=u["number"] if u["verified"] else None)
        auth.set_custom_user_claims(u["uid"], TAG)
        db.collection("users").document(u["uid"]).set({
            "fullName": u["name"], "email": u["email"], "authProvider": "seed_test_data.py", "role": "user",
            "createdAt": utc_now(), **TAG})
        problem = pn.register(db, u["uid"], u["number"], u["verified"])
        if problem:
            raise SystemExit(f"{u['number']}: {problem}")
        db.collection("phone_index").document(u["number"]).update(TAG)
    print(f"Users: {len(users)}")

    for reported, by in REPORTS.items():
        number = users[reported]["number"]
        db.collection("number_reports").document(number).set(TAG)
        for i in by:
            db.collection("number_reports").document(number).collection("by").document(users[i]["uid"]).set(
                {"reason": "Suspicious call", "at": utc_now(), **TAG})
    print(f"Number reports: {sum(len(v) for v in REPORTS.values())}")

    source = ACTOR["email"]
    for u in users.values():
        fx.record_consent(db, u["uid"], u["email"], True, inv_email, source=source, tags=TAG)
        if u["sharing"] in ("accepted", "declined", "withdrawn"):
            db.collection("investigator_decisions").document(u["uid"]).set({
                "status": "rejected" if u["sharing"] == "declined" else "accepted",
                "decidedBy": source, "decidedAt": utc_now(), **TAG})
        if u["sharing"] == "withdrawn":
            fx.record_consent(db, u["uid"], u["email"], False, inv_email, source=source, tags=TAG)
    print("Sharing: " + ", ".join(f"{k} {v}" for k, v in Counter(u["sharing"] for u in users.values()).items()))

    logs = {}
    for c in p["calls"]:
        if c["kind"] == "voip":
            call_id, call, record = run_voip(db, c, users)
            db.collection("voip_calls").document(call_id).set(call)
            log_id = f"voip_{call_id}_{users[c['owner']]['uid']}"
        else:
            record = run_sim(c, users)
            log_id = f"sim_vstest{c['n']:03d}"
        db.collection("call_logs").document(log_id).set(record)
        logs[log_id] = (c, record)
        print(f"  {c['n']:3d} {c['kind']:4s} {c['clip']['label']:4s} -> "
              f"{record.get('callVerdict') or record['status']}")
    verdicts = Counter((r.get("callVerdict") or r["status"]) for _, r in logs.values())
    print(f"Calls: {len(logs)} " + ", ".join(f"{k} {v}" for k, v in verdicts.items()))

    # cases: AI-likely calls of accepted users, grouped by user, then split up to ~6 cases
    flagged = {}
    for log_id, (c, r) in sorted(logs.items(), key=lambda kv: kv[1][0]["start"]):
        if r.get("callVerdict") == "AI likely" and SHARING[c["owner"]] == "accepted":
            flagged.setdefault(c["owner"], []).append((log_id, r))
    groups = [v for _, v in sorted(flagged.items())]
    while len(groups) < len(CASE_STATUSES) and any(len(g) > 1 for g in groups):
        g = max(groups, key=len)
        groups.remove(g)
        groups += [g[: len(g) // 2], g[len(g) // 2:]]
    groups = groups[: len(CASE_STATUSES)]
    for g, status in zip(groups, CASE_STATUSES):
        owner = users[next(c["owner"] for c, _ in [logs[g[0][0]]])]
        first_id, first = g[0]
        case = fx.open_case(db, ACTOR, owner["uid"], owner["email"], first_id, first,
                            title=f"AI-likely call(s) to {owner['name']}")
        db.collection("cases").document(case["case_id"]).update(TAG)
        for log_id, r in g[1:]:
            fx.add_evidence(db, ACTOR, case["case_id"], log_id, r)
        fx.add_note(db, ACTOR, case["case_id"],
                    f"{len(g)} call(s) flagged AI likely by the detector. Evidence acquired for review.")
        if status != "open":
            fx.set_status(db, ACTOR, case["case_id"], status)
        print(f"Case {case['case_id']}: {len(g)} evidence item(s), {status}")
    print(f"\nDone: {len(users)} users, {len(logs)} calls, {len(groups)} cases. Audit trail untouched.")


# ---------------------------------------------------------------- remove
def remove() -> None:
    from firebase_admin import auth
    from google.cloud.firestore_v1.base_query import FieldFilter

    from app.core.firebase import get_db
    from app.services import phone_numbers as pn

    db = get_db()
    n = Counter()

    def delete(ref, what):
        ref.delete()
        n[what] += 1

    def tagged(coll):
        return list(db.collection(coll).where(filter=FieldFilter("test_seed", "==", True)).stream())

    for case in tagged("cases"):
        cid = case.id
        for coll in ("evidence", "custody", "case_notes"):
            for d in db.collection(coll).where(filter=FieldFilter("case_id", "==", cid)).stream():
                delete(d.reference, coll)
        for meta in (f"evidence_{cid}", f"custody_{cid}", f"notes_{cid}"):
            db.collection("forensic_meta").document(meta).delete()
        delete(case.reference, "cases")
    for coll in ("call_logs", "voip_calls"):
        for d in tagged(coll):
            delete(d.reference, coll)
    for i in range(1, N_USERS + 1):
        uid, number = UID(i), user(i)["number"]
        for d in db.collection("consent_events").where(filter=FieldFilter("uid", "==", uid)).stream():
            delete(d.reference, "consent_events")
        db.collection("forensic_meta").document(f"consent_{uid}").delete()
        for coll in ("access_grants", "investigator_decisions", "users"):
            ref = db.collection(coll).document(uid)
            if ref.get().exists:
                delete(ref, coll)
        rep = db.collection("number_reports").document(number)
        for d in rep.collection("by").stream():
            delete(d.reference, "number_reports")
        rep.delete()
        if pn.owner_of(db, number):
            n["phone_index"] += 1
        pn.unregister(db, uid)
        try:
            auth.delete_user(uid)
            n["auth users"] += 1
        except auth.UserNotFoundError:
            pass
    print("Removed: " + (", ".join(f"{k} {v}" for k, v in sorted(n.items())) or "nothing (no test data found)"))
    print("Kept: the audit trail (real investigator actions, also on test cases) and the case number counter.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="create the test data")
    g.add_argument("--remove", action="store_true", help="delete everything this script created")
    a = ap.parse_args()
    sys.path.insert(0, str(BASE))
    now = datetime.now(timezone.utc)
    if a.remove:
        remove()
    elif a.apply:
        apply(now)
    else:
        show_plan(plan(now))


if __name__ == "__main__":
    main()
