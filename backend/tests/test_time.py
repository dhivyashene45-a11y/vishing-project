"""UTC is stored and hashed. MYT is only for display."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.timeutil import MYT, evidence_hash, show_myt, utc_iso
from app.services.call_logs import user_call_logs
from fake_firestore import FakeDb

UTC = datetime(2026, 12, 3, 18, 42, 8, tzinfo=timezone.utc)
SAME_MOMENT = [UTC, UTC.replace(tzinfo=None), UTC.astimezone(MYT), UTC.astimezone(timezone(timedelta(hours=1)))]


@pytest.mark.parametrize("t", SAME_MOMENT)
def test_same_moment_same_text(t):
    assert utc_iso(t) == "2026-12-03T18:42:08.000000Z"
    assert show_myt(t) == "2026-12-04 02:42:08 MYT (UTC+08:00)"


def test_no_summer_time_and_year_change():
    assert show_myt(datetime(2026, 7, 1)) == "2026-07-01 08:00:00 MYT (UTC+08:00)"
    assert show_myt(datetime(2026, 12, 31, 16)) == "2027-01-01 00:00:00 MYT (UTC+08:00)"


def test_iso_text_sorts_by_time():
    times = [UTC, UTC + timedelta(microseconds=1), UTC + timedelta(seconds=1)]
    assert sorted(map(utc_iso, times)) == [utc_iso(t) for t in times]


def test_hash_uses_utc():
    hashes = {evidence_hash({"at": t, "risk": 0.9}, "prev") for t in SAME_MOMENT}
    assert hashes == {evidence_hash({"risk": 0.9, "at": "2026-12-03T18:42:08.000000Z"}, "prev")}
    assert evidence_hash({"at": show_myt(UTC), "risk": 0.9}, "prev") not in hashes


def test_hash_changes_when_anything_changes():
    base = evidence_hash({"at": UTC, "risk": 0.9}, "prev")
    assert base != evidence_hash({"at": UTC + timedelta(microseconds=1), "risk": 0.9}, "prev")
    assert base != evidence_hash({"at": UTC, "risk": 0.8}, "prev")
    assert base != evidence_hash({"at": UTC, "risk": 0.9}, "other")


def test_call_logs_return_utc():
    db = FakeDb(call_logs={"x": {"ownerUid": "a", "timestamp": UTC.astimezone(MYT)}})
    assert user_call_logs(db, "a", None, False)[0]["timestamp"] == "2026-12-03T18:42:08.000000Z"
