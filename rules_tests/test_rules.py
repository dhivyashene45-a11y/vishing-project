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
    "investigator": ("inv", "investigator@vishingforensics.org", True),
    "not signed in": None,
    "unverified copy of alice": ("mallory", "alice@x.org", False),
}


def headers(person):
    if person == "admin":
        return {"Authorization": "Bearer owner"}
    who = PEOPLE[person]
    if who is None:
        return {}
    uid, email, verified = who
    claims = {"sub": uid, "user_id": uid, "email": email, "email_verified": verified, "aud": "demo-rules",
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
            "investigatorEmail": "investigator@vishingforensics.org", "updatedAt": NOW, **more}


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

    # --- sharing choice
    for p in PEOPLE:
        check("read access_grants/alice", p, get(p, "access_grants/alice"), p == A)
        check("change access_grants/alice", p, write(p, "access_grants/alice", grant("alice@x.org", True), "update"), p == A)
        check("list all access_grants", p, list_all(p, "access_grants"), False)
    check("turn own sharing on", B, write(B, "access_grants/bob", grant("bob@x.org", True)), True)
    check("turn own sharing off", B, write(B, "access_grants/bob", grant("bob@x.org", False), "update"), True)
    check("share using alice's email", I, write(I, "access_grants/inv", grant("alice@x.org", True)), False)
    check("share with an unverified email", M, write(M, "access_grants/mallory", grant("alice@x.org", True)), False)
    check("turn sharing off, unverified", M, write(M, "access_grants/mallory", grant("alice@x.org", False)), True)
    check("add extra field to grant", A, write(A, "access_grants/alice", grant("alice@x.org", True, status="accepted"), "update"), False)

    # --- old or unknown collections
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
