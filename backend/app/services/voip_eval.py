"""
Labelled VoIP calls for choosing settings (dev) and for testing (test).

The label is saved before the call starts. When the call ends, the server saves the caller's
voice, as heard by the person called, plus one line in manifest.csv. Nothing needs sorting by hand.
"""
import csv
import json
import os
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core.timeutil import utc_iso, utc_now

ROOT = Path(__file__).resolve().parent.parent.parent / "data" / "voip_eval"
CLIPS = Path(__file__).resolve().parent.parent.parent / "data" / "ai_clips" / "manifest.csv"
MIN_SECONDS = 30
TARGET = 20
COLUMNS = ["call_id", "label", "source_id", "tool", "voice", "scenario", "language", "file_name", "clip_seconds",
           "group", "valid", "problem", "audio_seconds",
           "status", "alert_time_seconds", "peak_risk", "audio_path", "time_utc"]
_lock = threading.Lock()


def recording_enabled() -> bool:
    """Server switch for labelled calls. On unless EVAL_RECORDING=off in backend/.env."""
    return os.environ.get("EVAL_RECORDING", "on").lower() != "off"


def clip(file_name: str) -> dict | None:
    """The clip's line in data/ai_clips/manifest.csv, found by file name."""
    try:
        with open(CLIPS, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if Path(row["file"].replace("\\", "/")).name == file_name:
                    return row
    except OSError:
        pass
    return None


def _label_path(call_id: str) -> Path:
    return ROOT / "labels" / f"{call_id}.json"


def read_label(call_id: str) -> dict | None:
    try:
        return json.loads(_label_path(call_id).read_text(encoding="utf-8"))
    except OSError:
        return None


def rows() -> list:
    try:
        with open(ROOT / "manifest.csv", newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def _all_labels() -> list:
    return [json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "labels").glob("*.json")]


def save_label(call_id: str, uid: str, label: dict) -> str | None:
    """Saves the label. Returns a problem in plain words, or None."""
    with _lock:
        if _label_path(call_id).exists():
            return "This call already has a label."
        if label["label"] == "ai":
            info = clip(label["file_name"])
            if info is None:
                return "This file is not in data/ai_clips/manifest.csv. Add it with ai_clips.py first."
            if info["group"] != label["group"]:
                return f"This clip belongs to the {info['group']} group."
            # The tool comes from the clip list, so it is always spelled the same way.
            label = {**label, "source_id": info["tool"], "tool": info["tool"], "voice": info["voice"],
                     "scenario": info["scenario"], "language": info["language"], "clip_seconds": info["seconds"]}
        source = label["source_id"].strip().lower()
        for old in _all_labels():
            same = old["label"] == label["label"] and old["source_id"] == source
            if same and old["group"] != label["group"]:
                return (f"'{source}' is already used in the {old['group']} group. A person or AI tool "
                        "must stay in one group.")
            if label["label"] == "ai" and old["label"] == "ai" and old["file_name"] == label["file_name"] \
                    and old["group"] != label["group"]:
                return f"This audio file is already used in the {old['group']} group."
        _label_path(call_id).parent.mkdir(parents=True, exist_ok=True)
        _label_path(call_id).write_text(json.dumps({**label, "source_id": source, "uid": uid}), encoding="utf-8")
    return None


def wants_audio(call_id: str, uid: str) -> bool:
    """Keep audio only for a labelled call, and only the caller's voice (so: on the other phone)."""
    label = read_label(call_id)
    return label is not None and label["uid"] != uid


def save_result(call_id: str, call: dict, uid: str, session, result: dict, status: str) -> None:
    label = read_label(call_id)
    if label is None or uid != call.get("calleeUid") or label["uid"] != call.get("callerUid"):
        return
    with _lock:
        if any(r["call_id"] == call_id for r in rows()):
            return
        audio = np.concatenate(session.audio) if session is not None and session.audio else np.zeros(0, "f4")
        seconds = len(audio) / 16000
        path = ""
        if seconds:
            path = f"audio/{call_id}.wav"
            (ROOT / "audio").mkdir(parents=True, exist_ok=True)
            sf.write(ROOT / path, np.clip(audio, -1, 1), 16000, subtype="PCM_16")
        problem = ""
        if bool(call.get("simulated")) != (label["label"] == "ai"):
            problem = "label and call type differ"
        elif seconds < MIN_SECONDS:
            problem = f"shorter than {MIN_SECONDS} s"
        elif float(np.sqrt(np.mean(audio ** 2))) < 0.003:
            problem = "almost silent"
        new = not (ROOT / "manifest.csv").exists()
        with open(ROOT / "manifest.csv", "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, COLUMNS)
            if new:
                w.writeheader()
            w.writerow({
                "call_id": call_id, "label": label["label"], "source_id": label["source_id"],
                **{k: label.get(k, "") for k in ("tool", "voice", "scenario", "language", "clip_seconds")},
                "file_name": label["file_name"], "group": label["group"], "valid": "no" if problem else "yes",
                "problem": problem, "audio_seconds": round(seconds, 1), "status": status,
                "alert_time_seconds": result.get("alert_wall_seconds") or "",
                "peak_risk": result.get("peak_risk_score", ""), "audio_path": path, "time_utc": utc_iso(utc_now())})


def progress() -> dict:
    good = [r for r in rows() if r["valid"] == "yes"]
    last = rows()[-1] if rows() else None
    return {"target": TARGET,
            "counts": {f"{g}_{k}": sum(r["group"] == g and r["label"] == k for r in good)
                       for g in ("dev", "test") for k in ("real", "ai")},
            "last": None if last is None else {k: last.get(k, "") for k in (
                "label", "source_id", "group", "valid", "problem", "audio_seconds")},
            "used": sorted({r["file_name"] for r in good if r["file_name"]})}
