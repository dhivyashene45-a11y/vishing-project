"""
Tests firestore.rules in the Firestore emulator. Needs Java. Never touches the real database.

  python rules_tests/test_rules.py path\\to\\cloud-firestore-emulator.jar
"""
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PORT = 8787
BASE = f"http://127.0.0.1:{PORT}/v1/projects/demo-rules/databases/(default)/documents"
NOW = {"__now__": True}

PEOPLE = {
    "owner (alice)": ("alice", "alice@x.org", True),
    "other user (bob)": ("bob", "bob@x.org", True),
    "investigator": ("inv", "vishingshield.forensics@gmail.com", True),
    "not signed in": None,
    "unverified copy of alice": ("mallory", "alice@x.org", False),
}
PHONE = {"alice": "+60111111111"}


def headers(person):
    if person == "admin":
        return {"Authorization": "Bearer owner"}
    who = PEOPLE[person]
    if who is None:
        return {}
    uid, email, verified = who
    claims = {"sub": uid, "user_id": uid, "email": email, "email_verified": verified, "aud": "demo-rules",
              **({"phone_number": PHONE[uid]} if uid in PHONE else {}),
              "iss": "https://securetoken.google.com/demo-rules", "iat": int(time.time()),
              "exp": int(time.time()) + 3600, "auth_time": int(time.time()),
              "firebase": {"sign_in_provider": "password", "identities": {}}}

    def enc(x):
        return base64.urlsafe_b64encode(json.dumps(x).encode()).rstrip(b"=").decode()
    return {"Authorization": f"Bearer {enc({'alg': 'none', 'typ': 'JWT'})}.{enc(claims)}."}


def value(v):
    if isinstance(v, bool):
        return {"booleanValue": v}
    if isinstance(v, int):
        return {"integerValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, dict):
        return {"mapValue": {"fields": {k: value(x) for k, x in v.items()}}}
    if isinstance(v, list):
        return {"arrayValue": {"values": [value(x) for x in v]}}
    return {"stringValue": v}


def write(person, path, data, mode="create"):
    """mode: create (must not exist) or update (must exist)."""
    now = [k for k, v in data.items() if v is NOW]
    name = f"projects/demo-rules/databases/(default)/documents/{path}"
    fields = {k: value(v) for k, v in data.items() if v is not NOW}
    w = {"update": {"name": name, "fields": fields}, "currentDocument": {"exists": mode == "update"},
         "updateTransforms": [{"fieldPath": k, "setToServerValue": "REQUEST_TIME"} for k in now]}
    if mode == "update":
        w["updateMask"] = {"fieldPaths": list(fields)}
    return requests.post(f"{BASE}:commit", json={"writes": [w]}, headers=headers(person))


def get(person, path):
    return requests.get(f"{BASE}/{path}", headers=headers(person))


def delete(person, path):
    return requests.delete(f"{BASE}/{path}", headers=headers(person))


def query(person, coll, field, val):
    q = {"structuredQuery": {"from": [{"collectionId": coll}], "where": {"fieldFilter": {
        "field": {"fieldPath": field}, "op": "EQUAL", "value": value(val)}}}}
    return requests.post(f"{BASE}:runQuery", json=q, headers=headers(person))


def list_all(person, coll):
    return requests.post(f"{BASE}:runQuery", json={"structuredQuery": {"from": [{"collectionId": coll}]}},
                         headers=headers(person))


def log(uid, email, **more):
    return {"ownerUid": uid, "userEmail": email, "phone_number": "+600", "status": "Normal",
            "isSpoofed": False, "timestamp": NOW, **more}


def grant(email, granted, **more):
    return {"granted": granted, "userEmail": email,
            "investigatorEmail": "vishingshield.forensics@gmail.com", "updatedAt": NOW, **more}


A, B, I, N, M = PEOPLE
results = []


def check(what, person, response, allowed):
    """Allowed means 200; denied means 403 (or 401). Any other status is a broken test."""
    code = response.status_code
    body = response.json() if response.content else {}
    if isinstance(body, list):
        error = body[0].get("error") if body else None
        code = error["code"] if error else code
    ok = code == 200 if allowed else code in (401, 403)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} | {what:<52} | {person:<25} | {'allow' if allowed else 'deny ':<5} | HTTP {code}")


def run():
    for path, data in {
        "call_logs/new": log("alice", "alice@x.org"),
        "call_logs/old": {"userEmail": "alice@x.org", "status": "High"},
        "call_logs/orphan": {"userEmail": "", "status": "High"},
        "forensic_records/r1": {"ownerUid": "alice", "entryHash": "h"},
        "users/alice": {"fullName": "Alice", "role": "user"},
        "users/alice/state/latest_call": {"phone_number": "+600"},
        "users/alice/blocked_numbers/n1": {"phoneNumber": "+601"},
        "access_grants/alice": grant("alice@x.org", True),
        "email_otps/alice": {"hash": "x"},
        "investigator_decisions/alice": {"status": "accepted"},
        **{f"{c}/d1": {"userEmail": "alice@x.org", "ownerUid": "alice"} for c in
           ("system_state", "blocked_numbers", "intercepted_calls", "investigator_requests",
            "access_requests", "reports", "anything_else")},
    }.items():
        r = write("admin", path, data)
        assert r.status_code == 200, (path, r.text)

    # --- call logs
    for path in ("call_logs/new", "call_logs/old"):
        for p in PEOPLE:
            check(f"read {path}", p, get(p, path), p == A)
    for p in PEOPLE:
        check("read call_logs/orphan (no email)", p, get(p, "call_logs/orphan"), False)
        check("list ALL call_logs", p, list_all(p, "call_logs"), False)
        check("list call_logs where email = alice", p, query(p, "call_logs", "userEmail", "alice@x.org"), p == A)
        check("list call_logs where ownerUid = alice", p, query(p, "call_logs", "ownerUid", "alice"), p == A)
        check("update call_logs/new", p, write(p, "call_logs/new", {"status": "High"}, "update"), False)
        check("delete call_logs/new", p, delete(p, "call_logs/new"), False)
    check("create own call log", A, write(A, "call_logs/c1", log("alice", "alice@x.org")), True)
    check("create full SIM call log", A, write(A, "call_logs/c2", log(
        "alice", "alice@x.org", contact_name="X", contact_type="Unknown", confidenceScore=0.2,
        terminationReason="r", analysesCount=3, micSilentWindows=0, audioSource="voiceRecognition",
        micMaxRms=0.1, micMeanRms=0.1, recordingFile="", autoDropped=False, modelVersion="v3")), True)
    check("create uncertain SIM log", A, write(A, "call_logs/c9", log("alice", "alice@x.org", status="Uncertain", direction="incoming")), True)
    check("create not-analysed SIM log", A, write(A, "call_logs/c10", log("alice", "alice@x.org", status="Not analysed", direction="outgoing")), True)
    check("create SIM log with pre-call risk", A, write(A, "call_logs/c12", log("alice", "alice@x.org", direction="incoming",
          preCallRisk={"level": "medium", "score": 40, "reasons": ["Hidden or withheld number."], "source": "phone"})), True)
    check("create SIM log with pre-call risk not a map", A, write(A, "call_logs/c13", log("alice", "alice@x.org", preCallRisk="high")), False)
    check("create log with unknown status", A, write(A, "call_logs/c11", log("alice", "alice@x.org", status="Safe")), False)
    check("create log in alice's name", B, write(B, "call_logs/c3", log("alice", "alice@x.org")), False)
    check("create log: own UID, alice's email", B, write(B, "call_logs/c4", log("bob", "alice@x.org")), False)
    check("create log when signed out", N, write(N, "call_logs/c5", log("alice", "alice@x.org")), False)
    check("create log with a fake hash", A, write(A, "call_logs/c6", log("alice", "alice@x.org", audio_hash="x")), False)
    check("create log claiming channel voip", A, write(A, "call_logs/c7", log("alice", "alice@x.org", channel="voip")), False)
    check("create log with a made-up time", A, write(A, "call_logs/c8", {**log("alice", "alice@x.org"), "timestamp": "2020"}), False)

    # --- evidence
    for p in PEOPLE:
        check("read forensic_records/r1", p, get(p, "forensic_records/r1"), p == A)
        check("create forensic record", p, write(p, "forensic_records/x", {"ownerUid": "alice"}), False)
        check("update forensic_records/r1", p, write(p, "forensic_records/r1", {"entryHash": "z"}, "update"), False)
        check("delete forensic_records/r1", p, delete(p, "forensic_records/r1"), False)

    # --- login codes and server-only data
    for coll in ("email_otps", "investigator_decisions"):
        for p in PEOPLE:
            check(f"read {coll}/alice", p, get(p, f"{coll}/alice"), False)
            check(f"update {coll}/alice", p, write(p, f"{coll}/alice", {"hash": "y"}, "update"), False)
    check("create own email_otps", A, write(A, "email_otps/new", {"hash": "y"}), False)

    # --- profiles
    for p in PEOPLE:
        check("read users/alice", p, get(p, "users/alice"), p == A)
        check("update users/alice name", p, write(p, "users/alice", {"fullName": "Z"}, "update"), p == A)
        check("read users/alice/state/latest_call", p, get(p, "users/alice/state/latest_call"), p == A)
        check("read users/alice/blocked_numbers/n1", p, get(p, "users/alice/blocked_numbers/n1"), p == A)
        check("list all users", p, list_all(p, "users"), False)
        check("delete users/alice", p, delete(p, "users/alice"), False)
    check("make yourself admin (update)", A, write(A, "users/alice", {"role": "admin"}, "update"), False)
    check("make yourself admin (create)", B, write(B, "users/bob", {"role": "admin"}), False)
    check("create own profile", B, write(B, "users/bob", {"fullName": "Bob", "role": "user"}), True)
    check("save own latest_call", B, write(B, "users/bob/state/latest_call", {"phone_number": "1"}), True)

    # --- sharing choice: read your own; every change goes through the backend (consent history)
    for p in PEOPLE:
        check("read access_grants/alice", p, get(p, "access_grants/alice"), p == A)
        check("change access_grants/alice", p, write(p, "access_grants/alice", grant("alice@x.org", True), "update"), False)
        check("list all access_grants", p, list_all(p, "access_grants"), False)
        for coll in ("cases", "evidence", "custody", "audit_log", "consent_events", "investigator_mfa",
                     "investigator_email_codes"):
            check(f"read {coll}", p, list_all(p, coll), False)
            check(f"write {coll}", p, write(p, f"{coll}/x", {"a": 1}), False)
    check("turn own sharing on directly", B, write(B, "access_grants/bob", grant("bob@x.org", True)), False)
    check("turn own sharing off directly", B, write(B, "access_grants/bob", grant("bob@x.org", False), "update"), False)

    # --- in-app calls
    write("admin", "phone_index/+60111111111", {"uid": "alice", "verified": False})
    write("admin", "phone_index/+60122222222", {"uid": "bob", "verified": False})
    write("admin", "scam_numbers/+60133333333", {"number": "+60133333333", "active": True, "caseId": "VS-2026-0001"})

    def call(cid, uid="alice", number="+60111111111", to="bob", verified=False, **more):
        return {"callerUid": uid, "callerNumber": number, "callerNumberVerified": verified, "calleeUid": to,
                "calleeNumber": "+60122222222", "channelId": cid, "status": "ringing", "simulated": False,
                "createdAt": NOW, **more}

    def step(person, cid, status, stamp):
        return write(person, f"voip_calls/{cid}", {"status": status, stamp: NOW}, "update")

    check("call: start", A, write(A, "voip_calls/k1", call("k1")), True)
    for p in PEOPLE:
        check("call: read", p, get(p, "voip_calls/k1"), p in (A, B))
        check("call: list all", p, list_all(p, "voip_calls"), False)
        check("call: delete", p, delete(p, "voip_calls/k1"), False)
    check("call: listen for calls to me", B, query(B, "voip_calls", "calleeUid", "bob"), True)
    check("call: listen for someone else's calls", I, query(I, "voip_calls", "calleeUid", "bob"), False)
    check("call: pretend to be alice", B, write(B, "voip_calls/k2", call("k2")), False)
    check("call: use alice's number", B, write(B, "voip_calls/k3", call("k3", "bob", "+60111111111", "alice")), False)
    check("call: claim unverified number is verified", B, write(B, "voip_calls/k3b", call("k3b", "bob", "+60122222222", "alice", verified=True)), False)
    check("call: verified number from token", A, write(A, "voip_calls/k3d", call("k3d", verified=True, number="+60111111111")), True)
    check("call: number not registered", A, write(A, "voip_calls/k3c", call("k3c", number="+60199999999")), False)
    check("call: call yourself", A, write(A, "voip_calls/k4", call("k4", to="alice")), False)
    check("call: start as already accepted", A, write(A, "voip_calls/k5", call("k5", status="accepted")), False)
    check("call: wrong channel", A, write(A, "voip_calls/k6", call("k1")), False)
    check("call: extra field", A, write(A, "voip_calls/k7", call("k7", verdict="ok")), False)
    check("call: unverified email", M, write(M, "voip_calls/k8", call("k8", "mallory")), False)
    check("call: caller answers own call", A, step(A, "k1", "accepted", "acceptedAt"), False)
    check("call: outsider answers", I, step(I, "k1", "accepted", "acceptedAt"), False)
    check("call: change simulated flag", A, write(A, "voip_calls/k1", {"simulated": True}, "update"), False)
    check("call: callee answers", B, step(B, "k1", "accepted", "acceptedAt"), True)
    check("call: answer twice", B, step(B, "k1", "accepted", "acceptedAt"), False)
    check("call: decline after answering", B, step(B, "k1", "declined", "endedAt"), False)
    check("call: outsider hangs up", I, step(I, "k1", "ended", "endedAt"), False)
    check("call: caller hangs up", A, step(A, "k1", "ended", "endedAt"), True)
    check("call: reopen ended call", B, step(B, "k1", "accepted", "acceptedAt"), False)
    write(A, "voip_calls/k9", call("k9"))
    check("call: callee declines", B, step(B, "k9", "declined", "endedAt"), True)

    # --- old or unknown collections
    for p in PEOPLE:
        check("read phone_index", p, get(p, "phone_index/+60111111111"), False)
        check("list phone_index", p, list_all(p, "phone_index"), False)
        check("write phone_index", p, write(p, "phone_index/+60111111111", {"uid": "mallory"}, "update"), False)
        check("read scam_numbers", p, get(p, "scam_numbers/+60133333333"), False)
        check("list scam_numbers", p, list_all(p, "scam_numbers"), False)
        check("unblock scam_numbers", p, write(p, "scam_numbers/+60133333333", {"active": False}, "update"), False)
        check("add to scam_numbers", p, write(p, "scam_numbers/+60144444444", {"number": "+60144444444", "active": True}), False)
    for coll in ("system_state", "blocked_numbers", "intercepted_calls", "investigator_requests",
                 "access_requests", "reports", "anything_else"):
        for p in PEOPLE:
            check(f"read {coll}/d1", p, get(p, f"{coll}/d1"), False)
            check(f"write {coll}/d1", p, write(p, f"{coll}/d1", {"x": "y"}, "update"), False)


def main():
    rules = ROOT / "firestore.rules"
    emulator = subprocess.Popen(
        ["java", "-jar", sys.argv[1], "--host", "127.0.0.1", "--port", str(PORT), "--rules", str(rules)],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if emulator.poll() is not None:
                sys.exit("Emulator stopped:\n" + emulator.stdout.read().decode(errors="replace"))
            try:
                requests.get(f"http://127.0.0.1:{PORT}/", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.5)
        else:
            sys.exit("The emulator did not start.")
        run()
    finally:
        emulator.kill()
    print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
