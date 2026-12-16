"""Investigator blocklist: block/unblock with audit + custody, the app's download, pre-call risk."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.api.endpoints.investigator as inv
import app.api.endpoints.phone as phone
import app.api.endpoints.sharing as sharing
import app.core.firebase as fb
import main
from app.services import forensics as fx
from app.services import phone_numbers as pn
from fake_firestore import FakeDb

client = TestClient(main.app)
USERS = {"alice": "alice@x.org", "bob": "bob@x.org", "inv": "vishingshield.forensics@gmail.com"}
INV = {"Authorization": "Bearer good:inv"}
ALICE = {"Authorization": "Bearer good:alice"}
T0 = datetime(2026, 12, 9, 4, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def world(monkeypatch):
    db = FakeDb(call_logs={"a1": {"ownerUid": "alice", "userEmail": "alice@x.org", "status": "High",
                                  "phone_number": "+60155555555", "timestamp": T0}},
                access_grants={}, investigator_decisions={}, scam_numbers={}, phone_index={},
                voip_calls={"c1": {"callerUid": "bob", "calleeUid": "alice", "callerNumber": "+60155555555"}},
                number_reports={})

    def decode(token):
        if not token.startswith("good:"):
            raise ValueError
        uid = token[5:]
        return {"uid": uid, "email": USERS[uid], "email_verified": True}
    monkeypatch.setattr(fb, "decode_token", decode)
    for mod in (main, inv, sharing, phone):
        monkeypatch.setattr(mod, "get_db", lambda: db)
    monkeypatch.setattr(inv, "_account", lambda u: (USERS.get(u), u in USERS))
    monkeypatch.setenv("INVESTIGATOR_UIDS", "inv")
    monkeypatch.setenv("INVESTIGATOR_MFA", "off")
    return db


def open_case():
    assert client.post("/api/v1/sharing", json={"granted": True}, headers=ALICE).status_code == 200
    assert client.post("/api/v1/investigator/requests/alice/decision", json={"status": "accepted"},
                       headers=INV).status_code == 200
    r = client.post("/api/v1/investigator/cases", json={"call_log_id": "a1"}, headers=INV)
    assert r.status_code == 200
    return r.json()["case_id"]


def block(number="015-555 5555", **more):
    return client.post("/api/v1/investigator/blocklist", headers=INV,
                       json={"number": number, "reason": "Impersonates a bank", **more})


def test_only_investigators_manage_the_blocklist():
    assert client.get("/api/v1/investigator/blocklist", headers=ALICE).status_code == 403
    assert client.post("/api/v1/investigator/blocklist", headers=ALICE,
                       json={"number": "+60155555555", "reason": "test"}).status_code == 403
    assert client.get("/api/v1/numbers/flagged").status_code == 401        # the app list needs sign-in


def test_block_with_case_goes_to_audit_and_custody(world):
    case_id = open_case()
    r = block(case_id=case_id.lower(), review_date="2027-03-01")
    assert r.status_code == 200
    row = r.json()
    assert (row["number"], row["caseId"], row["reviewDate"], row["active"]) == ("+60155555555", case_id, "2027-03-01", True)
    assert row["investigator"] == USERS["inv"]
    listed = client.get("/api/v1/investigator/blocklist", headers=INV).json()
    assert [x["number"] for x in listed] == ["+60155555555"]
    assert block().status_code == 409                                         # already on the list
    audit = [e for e in fx.audit_entries(world)["entries"] if e["action"] == "number blocked"]
    assert audit[0]["target"] == "+60155555555" and case_id in audit[0]["detail"]
    custody = fx.custody_entries(world, case_id)
    assert custody["chain"]["ok"] and custody["entries"][-1]["action"] == "number blocked"

    assert client.post("/api/v1/investigator/blocklist/%2B60155555555/unblock", headers=INV,
                       json={"reason": "Number reassigned"}).status_code == 200
    assert client.get("/api/v1/investigator/blocklist", headers=INV).json() == []
    assert world.store["scam_numbers"]["+60155555555"]["active"] is False      # kept, not deleted
    assert any(e["action"] == "number unblocked" and e["target"] == "+60155555555"
               for e in fx.audit_entries(world)["entries"])
    custody = fx.custody_entries(world, case_id)
    assert custody["chain"]["ok"] and custody["entries"][-1]["action"] == "number unblocked"
    assert client.post("/api/v1/investigator/blocklist/%2B60155555555/unblock", headers=INV).status_code == 404


def test_block_without_case_and_bad_input():
    assert block().status_code == 200
    assert block("not a number").status_code == 400
    assert block("+60166666666", case_id="VS-2099-0001").status_code == 404     # no such case
    assert block("+60166666666", review_date="2027-02-30").status_code == 400
    assert block("+60166666666", review_date="tomorrow").status_code == 422
    assert client.post("/api/v1/investigator/blocklist", headers=INV,
                       json={"number": "+60166666666", "reason": ""}).status_code == 422


def test_app_download_has_number_and_case_only():
    block()
    r = client.get("/api/v1/numbers/flagged", headers=ALICE).json()
    assert r == {"numbers": [{"number": "+60155555555", "caseId": None}], "count": 1}


def test_flagged_number_is_high_before_an_in_app_call(world):
    r = client.get("/api/v1/voip/calls/c1/precheck", headers=ALICE).json()
    assert r["level"] == "medium" and r["flagged"] is False
    block()
    r = client.get("/api/v1/voip/calls/c1/precheck", headers=ALICE).json()
    assert r["level"] == "high" and r["flagged"] is True and r["reasons"][0] == "Flagged by investigator."


def test_precheck_rule():
    assert pn.precheck(True, 0, flagged=True)["level"] == "high"
    assert pn.precheck(True, 0)["level"] == "low"


@pytest.mark.parametrize("raw", ["+60155555555", "+60 15-555 5555", "015-555 5555", "0155555555",
                                 "60155555555", "0060 15 555 5555"])
def test_blocklist_lookup_in_any_format(world, raw):
    from app.services import scam_numbers
    block()
    assert scam_numbers.entry(world, raw)["number"] == "+60155555555"


def test_caller_number_in_another_format_is_still_flagged(world):
    world.store["voip_calls"]["c1"]["callerNumber"] = "015-555 5555"
    block("+60155555555")
    r = client.get("/api/v1/voip/calls/c1/precheck", headers=ALICE).json()
    assert r["level"] == "high" and r["flagged"] is True


def test_call_log_keeps_the_precheck_shown_before_accept(world):
    import app.api.endpoints.voip as voip
    block()
    shown = client.get("/api/v1/voip/calls/c1/precheck", headers=ALICE).json()
    assert world.store["voip_calls"]["c1"]["precheck"]["flagged"] is True
    # unblocked during the call: the log still has the check the phone showed while ringing
    assert client.post("/api/v1/investigator/blocklist/+60155555555/unblock", headers=INV).status_code == 200
    call = world.store["voip_calls"]["c1"] | {"acceptedAt": T0}
    phone_shown = {"level": "high", "reasons": shown["reasons"] + ["Not in your contacts."]}
    rec = voip.voip_log_record(world, "c1", call, "alice", "alice@x.org", {}, T0, "", phone_shown)
    assert rec["preCallRisk"]["level"] == "high" and rec["preCallRisk"]["flagged"] is True
    assert rec["preCallRisk"]["reasons"] == phone_shown["reasons"]
    assert rec["preCallRisk"]["reasons"][0] == "Flagged by investigator."


def test_phone_cannot_lower_the_server_precheck():
    import app.api.endpoints.voip as voip
    server = pn.precheck(True, 0, flagged=True)
    merged = voip.merge_shown_precheck(server, {"level": "low", "reasons": []})
    assert merged["level"] == "high" and merged["reasons"] == server["reasons"]
    merged = voip.merge_shown_precheck(pn.precheck(True, 0), {"level": "medium", "reasons": ["Not in your contacts."]})
    assert merged["level"] == "medium" and merged["reasons"][-1] == "Not in your contacts."


def test_blocklist_is_cached_and_block_unblock_show_at_once(world):
    flagged = lambda: [n["number"] for n in client.get("/api/v1/numbers/flagged", headers=ALICE).json()["numbers"]]
    assert flagged() == []
    world.store["scam_numbers"]["+60166666666"] = {"number": "+60166666666", "active": True, "blockedAt": T0}
    assert flagged() == []                                # read at most once a minute
    assert block().status_code == 200                     # a block drops the cached list
    assert sorted(flagged()) == ["+60155555555", "+60166666666"]
    assert client.post("/api/v1/investigator/blocklist/+60155555555/unblock", json={}, headers=INV).status_code == 200
    assert flagged() == ["+60166666666"]
