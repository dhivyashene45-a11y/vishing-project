"""
Automated VoIP data collection (Simulated caller, batch mode).

Phone A (caller) asks for a batch of pool clips for an answered simulated call, downloads each clip and
plays it into the call. Phone B (callee) uploads what it received for each clip. The label never comes
from a phone: the server knows which clip had which index in which batch.

  data/voip_batch/pool/pool.csv                 clips to play (voip_batch_pool.py)
  data/voip_batch/batches/<batch>.json          which clips a call played, in order
  data/voip_batch/received/<group>/<label>/     received audio, 16 kHz mono WAV
  data/voip_batch/received.csv                  one line per received clip
"""
import csv
import hashlib
import io
import json
import random
import secrets
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core.timeutil import utc_iso, utc_now

ROOT = Path(__file__).resolve().parent.parent.parent / "data" / "voip_batch"
SR = 16000
GROUPS = ("train", "dev", "test")
MAX_UPLOAD_SECONDS = 70
COLUMNS = ["clip_id", "group", "label", "source", "speaker", "tool", "call_id", "batch_id", "index",
           "sent_seconds", "received_seconds", "received_rms", "speech_dbfs", "peak_dbfs", "snr_db",
           "loss_pct_mean", "loss_pct_max", "mos_min", "frozen_rate", "network_ok", "valid", "problem",
           "file", "sha256", "sender_uid", "receiver_uid", "time_utc"]
_lock = threading.Lock()


def pool() -> dict:
    """clip_id -> pool row."""
    try:
        with open(ROOT / "pool" / "pool.csv", newline="", encoding="utf-8") as f:
            return {r["clip_id"]: r for r in csv.DictReader(f)}
    except OSError:
        return {}


def received() -> list:
    try:
        with open(ROOT / "received.csv", newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def _batch_path(batch_id: str) -> Path:
    return ROOT / "batches" / f"{batch_id}.json"


def read_batch(batch_id: str) -> dict | None:
    if not batch_id.isalnum():
        return None
    try:
        return json.loads(_batch_path(batch_id).read_text(encoding="utf-8"))
    except OSError:
        return None


def start(call_id: str, call: dict, uid: str, group: str, count: int) -> dict | str:
    """Picks clips not yet received for this group (real and AI alternating). Returns the batch or a problem."""
    if uid != call.get("callerUid"):
        return "Only the caller can start a batch."
    if call.get("status") != "accepted" or not call.get("simulated"):
        return "A batch needs an answered simulated call."
    if group not in GROUPS:
        return "Unknown group."
    clips = pool()
    if not clips:
        return "The clip pool is missing. Run: python voip_batch_pool.py"
    with _lock:
        # Only clips phone B has uploaded (and that counted) are done; everything else is played (again).
        done = {r["clip_id"] for r in received() if r["valid"] == "yes"}
        now = utc_now().timestamp()
        todo = {lab: [c for c in clips.values()
                      if c["group"] == group and c["label"] == lab and c["clip_id"] not in done]
                for lab in ("real", "ai")}
        rng = random.Random(f"{group}-{len(done)}")
        for lab in todo:
            rng.shuffle(todo[lab])
        order = []
        while len(order) < count and (todo["real"] or todo["ai"]):
            for lab in ("real", "ai"):
                if todo[lab] and len(order) < count:
                    order.append(todo[lab].pop()["clip_id"])
        if not order:
            return f"All {group} clips are already received."
        batch_id = secrets.token_hex(8)
        batch = {"batch_id": batch_id, "call_id": call_id, "caller_uid": call["callerUid"],
                 "callee_uid": call["calleeUid"], "group": group, "clips": order, "created": now, "uploaded": 0}
        _batch_path(batch_id).parent.mkdir(parents=True, exist_ok=True)
        _batch_path(batch_id).write_text(json.dumps(batch), encoding="utf-8")
    return {"batchId": batch_id, "group": group,
            "clips": [{"index": i, "clipId": c, "label": clips[c]["label"], "seconds": float(clips[c]["seconds"])}
                      for i, c in enumerate(order)]}


def clip_wav(batch: dict, index: int) -> bytes | None:
    if not 0 <= index < len(batch["clips"]):
        return None
    row = pool().get(batch["clips"][index])
    return None if row is None else (ROOT / "pool" / row["file"]).read_bytes()


def _stats(x: np.ndarray) -> dict:
    n = len(x) // 320
    frames = x[:n * 320].reshape(n, 320) if n else np.zeros((1, 320), np.float32)
    fdb = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
    speech = fdb[fdb > fdb.max() - 30]
    return {"snr_db": float(np.percentile(fdb, 90) - np.percentile(fdb, 10)),
            "rms": float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0,
            "speech_dbfs": float(np.median(speech)) if len(speech) else -180.0,
            "peak_dbfs": float(20 * np.log10(np.abs(x).max() + 1e-9)) if len(x) else -180.0}


MAX_LOSS_PCT = 5.0          # same limit as the live check (calibration_voip.json max_loss_pct)


def save_received(batch: dict, index: int, uid: str, pcm: bytes, network: dict | None = None) -> dict | str:
    """pcm: what phone B received for this clip, 16-bit little-endian, 16 kHz, mono.
    network: Agora stats phone B saw during the clip (loss_mean, loss_max, mos_min, frozen_rate)."""
    network = network or {}
    if uid != batch["callee_uid"]:
        return "Only the person called can upload received audio."
    if not 0 <= index < len(batch["clips"]):
        return "No clip with this number in the batch."
    if len(pcm) % 2 or len(pcm) > MAX_UPLOAD_SECONDS * SR * 2:
        return "Wrong audio size."
    row = pool().get(batch["clips"][index])
    if row is None:
        return "This clip is no longer in the pool."
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    seconds = len(x) / SR
    sent = float(row["seconds"])
    st = _stats(x)
    problem = ""
    if seconds < sent - 4:
        problem = f"only {seconds:.1f} s of {sent:.1f} s received"
    elif seconds > sent + 3:
        problem = f"{seconds:.1f} s received for a {sent:.1f} s clip"
    elif st["rms"] < 0.001:
        problem = "almost silent"
    with _lock:
        if any(r["batch_id"] == batch["batch_id"] and r["index"] == str(index) for r in received()):
            return "This clip was already uploaded."
        rel = f"received/{row['group']}/{row['label']}/{row['clip_id']}__{batch['call_id']}.wav"
        buf = io.BytesIO()
        sf.write(buf, x, SR, format="WAV", subtype="PCM_16")
        data = buf.getvalue()
        (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / rel).write_bytes(data)
        new = not (ROOT / "received.csv").exists()
        with open(ROOT / "received.csv", "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, COLUMNS)
            if new:
                w.writeheader()
            w.writerow({**{k: row[k] for k in ("clip_id", "group", "label", "source", "speaker", "tool")},
                        "call_id": batch["call_id"], "batch_id": batch["batch_id"], "index": index,
                        "sent_seconds": sent, "received_seconds": round(seconds, 2),
                        "received_rms": round(st["rms"], 5), "speech_dbfs": round(st["speech_dbfs"], 1),
                        "peak_dbfs": round(st["peak_dbfs"], 1), "snr_db": round(st["snr_db"], 1),
                        "loss_pct_mean": network.get("loss_mean", ""), "loss_pct_max": network.get("loss_max", ""),
                        "mos_min": network.get("mos_min", ""), "frozen_rate": network.get("frozen_rate", ""),
                        "network_ok": "" if network.get("loss_mean") is None else
                        "yes" if network["loss_mean"] <= MAX_LOSS_PCT else "no",
                        "valid": "no" if problem else "yes",
                        "problem": problem, "file": rel, "sha256": hashlib.sha256(data).hexdigest(),
                        "sender_uid": batch["caller_uid"], "receiver_uid": uid, "time_utc": utc_iso(utc_now())})
        batch["uploaded"] = max(batch.get("uploaded", 0), index + 1)
        _batch_path(batch["batch_id"]).write_text(json.dumps(batch), encoding="utf-8")
    return {"clipId": row["clip_id"], "index": index, "valid": not problem, "problem": problem,
            "receivedSeconds": round(seconds, 1),
            "lossPctMean": network.get("loss_mean"),
            "speechDbfs": round(st["speech_dbfs"], 1)}


def status(batch: dict) -> dict:
    """How many clips of this batch phone B has uploaded so far."""
    rows = [r for r in received() if r["batch_id"] == batch["batch_id"]]
    return {"batchId": batch["batch_id"], "clips": len(batch["clips"]), "uploaded": len(rows),
            "valid": sum(r["valid"] == "yes" for r in rows), "abandoned": bool(batch.get("abandoned"))}


def abandon(batch_id: str, reason: str) -> bool:
    """Marks a batch as not collected (record only: its clips were never uploaded, so they are played again)."""
    batch = read_batch(batch_id)
    if batch is None:
        return False
    with _lock:
        batch.update({"abandoned": True, "abandoned_reason": reason, "abandoned_at": utc_iso(utc_now())})
        _batch_path(batch_id).write_text(json.dumps(batch), encoding="utf-8")
    return True


def progress() -> dict:
    clips = pool()
    good = [r for r in received() if r["valid"] == "yes"]
    out = {}
    for g in GROUPS:
        for lab in ("real", "ai"):
            total = [c for c in clips.values() if c["group"] == g and c["label"] == lab]
            have = {r["clip_id"] for r in good if r["group"] == g and r["label"] == lab}
            left = sum(float(c["seconds"]) + 2 for c in total if c["clip_id"] not in have)
            out[f"{g}_{lab}"] = {"received": len(have), "pool": len(total), "minutesLeft": round(left / 60)}
    last = received()[-1] if received() else None
    return {"counts": out,
            "last": None if last is None else {k: last[k] for k in (
                "clip_id", "group", "label", "valid", "problem", "received_seconds", "speech_dbfs")}}
