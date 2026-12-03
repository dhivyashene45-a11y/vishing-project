"""
Time rule: stored and hashed in UTC, shown in Malaysia time with a label.
Malaysia is UTC+08:00 all year, so no time zone database is needed.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

MYT = timezone(timedelta(hours=8), "MYT")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(t: datetime) -> datetime:
    """A time without a zone is UTC."""
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def utc_iso(t: datetime) -> str:
    """Always the same shape, e.g. 2026-12-03T18:42:08.000000Z, so it is safe to hash and sort."""
    return to_utc(t).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def show_myt(t: datetime) -> str:
    return to_utc(t).astimezone(MYT).strftime("%Y-%m-%d %H:%M:%S") + " MYT (UTC+08:00)"


def _json_value(value):
    if isinstance(value, datetime):
        return utc_iso(value)
    raise TypeError(f"{type(value).__name__} cannot be hashed")      # includes a plain date


def evidence_hash(record: dict, prev_hash: str = "") -> str:
    """SHA-256 of the previous hash + the record. Times go in as UTC ISO-8601, never as MYT."""
    text = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False, default=_json_value)
    return hashlib.sha256(f"{prev_hash}\n{text}".encode()).hexdigest()
