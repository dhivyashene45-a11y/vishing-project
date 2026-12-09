"""Phone numbers: format, one number per account, lookup by number, reports, pre-call risk."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api.endpoints.phone as phone
import app.core.firebase as fb
import app.services.phone_numbers as pn
from fake_firestore import FakeDb
from main import app

client = TestClient(app)


def h(uid):
    return {"Authorization": f"Bearer good:{uid}"}


@pytest.mark.parametrize("raw,want", [
    ("012-345 6789", "+60123456789"), ("+60 12 345 6789", "+60123456789"), ("60123456789", "+60123456789"),
    ("0060123456789", "+60123456789"), ("+6531234567", "+6531234567"), ("12", None), ("abc", None), ("", None)])
def test_normalize(raw, want):
    assert pn.normalize(raw) == want


def _format_cases():
    """mobile_app/test/phone_formats.txt: the same table the Dart and Kotlin tests read."""
    path = Path(__file__).resolve().parents[2] / "mobile_app" / "test" / "phone_formats.txt"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        raw, want = (x.strip() for x in line.rsplit("|", 1))
        yield ("" if raw == "<empty>" else raw), (None if want == "-" else want)


@pytest.mark.parametrize("raw,want", list(_format_cases()))
def test_shared_format_table(raw, want):
    assert pn.normalize(raw) == want


def test_no_break_spaces():
    assert pn.normalize("+60\u00a011\u00a01239\u00a07026") == "+601112397026"


@pytest.fixture
def db(monkeypatch):
    d = FakeDb(phone_index={}, voip_calls={}, number_reports={})
    monkeypatch.setattr(fb, "decode_token", lambda t: {"uid": t[5:]})
    monkeypatch.setattr(phone, "get_db", lambda: d)
    monkeypatch.setattr(pn, "run", lambda _db, work: work(_db.transaction()))
    # unwrap firestore.transactional: call the inner function with the fake transaction
    monkeypatch.setattr(pn.firestore, "transactional", lambda f: f)
    accounts = {"alice": SimpleNamespace(phone_number="+60111111111", display_name="Alice", disabled=False),
                "bob": SimpleNamespace(phone_number=None, display_name="Bob", disabled=False),
                "carol": SimpleNamespace(phone_number="+60122222222", display_name="Carol", disabled=False)}
    monkeypatch.setattr(phone, "verified_number", lambda uid: accounts[uid].phone_number)
    monkeypatch.setattr(phone.auth, "get_user", lambda uid: accounts[uid])
    return d


def test_verified_number_comes_from_firebase(db):
    assert client.post("/api/v1/phone/verified", headers=h("alice")).json() == {"number": "+60111111111", "verified": True}
    assert client.post("/api/v1/phone/verified", headers=h("bob")).status_code == 400
    assert db.store["phone_index"]["+60111111111"]["uid"] == "alice"


def test_unverified_only_when_allowed(db, monkeypatch):
    body = {"number": "012-222 2222"}
    monkeypatch.delenv("ALLOW_UNVERIFIED_NUMBERS", raising=False)
    assert client.post("/api/v1/phone/unverified", json=body, headers=h("bob")).status_code == 403
    monkeypatch.setenv("ALLOW_UNVERIFIED_NUMBERS", "true")
    assert client.post("/api/v1/phone/unverified", json=body, headers=h("bob")).json()["verified"] is False
    assert client.post("/api/v1/phone/unverified", json={"number": "x"}, headers=h("bob")).status_code == 400


def test_one_number_per_account_and_no_duplicates(db, monkeypatch):
    monkeypatch.setenv("ALLOW_UNVERIFIED_NUMBERS", "true")
    client.post("/api/v1/phone/verified", headers=h("alice"))
    taken = client.post("/api/v1/phone/unverified", json={"number": "+60111111111"}, headers=h("bob"))
    assert taken.status_code == 409
    client.post("/api/v1/phone/unverified", json={"number": "+60133333333"}, headers=h("bob"))
    client.post("/api/v1/phone/unverified", json={"number": "+60144444444"}, headers=h("bob"))
    assert sorted(k for k, v in db.store["phone_index"].items() if v["uid"] == "bob") == ["+60144444444"]
    # the real owner verifying by SMS takes the number back from an unverified claim
    client.post("/api/v1/phone/unverified", json={"number": "+60122222222"}, headers=h("bob"))
    assert client.post("/api/v1/phone/verified", headers=h("carol")).status_code == 200
    assert db.store["phone_index"]["+60122222222"] == {**db.store["phone_index"]["+60122222222"], "uid": "carol"}


def test_lookup_by_number_only(db):
    client.post("/api/v1/phone/verified", headers=h("alice"))
    r = client.post("/api/v1/voip/lookup", json={"number": "011-1111 1112"}, headers=h("bob"))
    assert r.status_code == 404                                    # wrong number
    r = client.post("/api/v1/voip/lookup", json={"number": "011-1111 111"}, headers=h("bob")).json()
    assert r == {"uid": "alice", "displayName": "Alice", "number": "+60111111111", "verified": True}
    assert client.post("/api/v1/voip/lookup", json={"number": "+60111111111"}, headers=h("alice")).status_code == 404
    assert client.post("/api/v1/voip/lookup", json={"number": "+60111111111"}).status_code == 401


def test_reports_and_precheck(db, monkeypatch):
    monkeypatch.setenv("ALLOW_UNVERIFIED_NUMBERS", "true")
    client.post("/api/v1/phone/unverified", json={"number": "+60155555555"}, headers=h("bob"))
    db.store["voip_calls"]["c1"] = {"callerUid": "bob", "callerNumber": "+60155555555", "calleeUid": "alice"}
    assert client.get("/api/v1/voip/calls/c1/precheck", headers=h("carol")).status_code == 403
    r = client.get("/api/v1/voip/calls/c1/precheck", headers=h("alice")).json()
    assert (r["level"], r["verified"], r["reports"]) == ("medium", False, 0)
    for uid in ("alice", "alice", "carol"):                         # one report per user
        client.post("/api/v1/numbers/report", json={"number": "+60155555555"}, headers=h(uid))
    assert client.post("/api/v1/numbers/report", json={"number": "+60155555555"}, headers=h("bob")).status_code == 400
    r = client.get("/api/v1/voip/calls/c1/precheck", headers=h("alice")).json()
    assert (r["level"], r["reports"]) == ("high", 2)


@pytest.mark.parametrize("verified,reports,level", [(True, 0, "low"), (False, 0, "medium"), (True, 1, "medium"),
                                                    (True, 3, "high"), (False, 1, "high")])
def test_precheck_levels(verified, reports, level):
    assert pn.precheck(verified, reports)["level"] == level
