"""
The AI-voice clips for "Simulated AI caller" (data/ai_clips/manifest.csv).

From the backend folder, venv active:
  python ai_clips.py add --file C:\\path\\clip.wav --tool "tool name" --group dev
  python ai_clips.py push --device PHONE_ID      copy all clips + playlist.json to the phone
  python ai_clips.py baseline                    check every clip with the current model (no call)

A tool may only be in one group (dev or test), so test results are about tools the
settings never saw. The label is "ai" for every clip ("spoof" in the dataset files means the same).
"""
import argparse
import csv
import json
import os
import shutil
import statistics
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent / "data" / "ai_clips"
MANIFEST = ROOT / "manifest.csv"
COLUMNS = ["file", "label", "tool", "voice", "scenario", "language", "group", "seconds"]
PHONE_DIR = "/sdcard/Android/data/com.example.vishing_shield/files/vs_samples"
LOOP_UNDER = 30


def read_manifest() -> list:
    with open(MANIFEST, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check_groups(rows: list) -> None:
    groups = defaultdict(set)
    for r in rows:
        groups[r["tool"]].add(r["group"])
    mixed = [t for t, g in groups.items() if len(g) > 1]
    if mixed:
        raise SystemExit(f"These tools are in both dev and test: {mixed}")
    names = [Path(r["file"]).name for r in rows]
    if len(names) != len(set(names)):
        raise SystemExit("Two clips have the same file name; the phone could not tell them apart.")


def add(a) -> None:
    rows = read_manifest()
    src = Path(a.file)
    info = sf.info(src)
    if info.samplerate != 16000 or info.channels != 1:
        raise SystemExit("Expected 16 kHz mono WAV, like the other clips.")
    dest = ROOT / "extra" / src.name
    if any(Path(r["file"]).name == src.name for r in rows):
        print(f"Already in the manifest: {src.name}")
        return
    new = {"file": str(dest.resolve()), "label": "ai", "tool": a.tool, "voice": a.voice or "unknown",
           "scenario": a.scenario or src.stem, "language": a.language or "unknown", "group": a.group,
           "seconds": f"{info.duration:.1f}"}
    check_groups(rows + [new])
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)                      # copied unchanged
    with open(MANIFEST, "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, COLUMNS).writerow(new)
    print(f"Added {src.name} ({info.duration:.1f} s, {a.group}, {a.tool})")


def push(a) -> None:
    rows = read_manifest()
    check_groups(rows)
    adb = Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk" / "platform-tools" / "adb.exe"

    def run(*args):
        subprocess.run([str(adb), "-s", a.device, *args], check=True, stdin=subprocess.DEVNULL)

    playlist = []
    for group in ("dev", "test"):
        run("shell", "mkdir", "-p", f"{PHONE_DIR}/{group}")
        for r in rows:
            if r["group"] == group:
                name = Path(r["file"]).name
                run("push", r["file"], f"{PHONE_DIR}/{group}/{name}")
                playlist.append({"file": f"{group}/{name}", "tool": r["tool"], "voice": r["voice"],
                                 "scenario": r["scenario"], "language": r["language"], "group": group,
                                 "seconds": float(r["seconds"]), "loops": float(r["seconds"]) < LOOP_UNDER})
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "playlist.json"
        p.write_text(json.dumps(playlist, indent=1), encoding="utf-8")
        run("push", str(p), f"{PHONE_DIR}/playlist.json")
    print(f"Copied {len(playlist)} clips and playlist.json to {a.device}")


def baseline(a) -> None:
    """Every clip through the same code as a live VoIP call, on clean audio (no Opus, no network)."""
    from app.models.wav2vec2_model import StreamingSession, get_shared_detector
    det = get_shared_detector()
    rows = read_manifest()
    out = []
    for r in rows:
        wav, sr = sf.read(r["file"], dtype="float32")
        whole = det.analyze(wav, sr, "voip")
        session = StreamingSession(det, channel="voip")
        audio = np.tile(wav, 2)[:max(len(wav), LOOP_UNDER * sr)]     # short clips loop, as on the phone
        for i in range(0, len(audio), 2 * sr):
            session.add_chunk(audio[i:i + 2 * sr], sr)
        s = session.summary()
        out.append({**r, "file": Path(r["file"]).name, "clip_flagged": whole["is_spoof"],
                    "clip_risk": whole["risk_score"], "call_alert": s["ever_alerted"],
                    "alert_seconds": s["alert_time_seconds"], "peak_risk": s["peak_risk_score"]})
        print(f"  {r['group']:4s} {r['tool'][:28]:28s} {out[-1]['file'][:44]:44s} "
              f"clip {'AI' if whole['is_spoof'] else 'human':5s} {whole['risk_score']:.3f} | "
              f"alert {s['ever_alerted']!s:5s} {s['alert_time_seconds'] or '':>5}")

    with open(ROOT / "baseline_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(out[0]))
        w.writeheader()
        w.writerows(out)

    def line(name, rs):
        times = [r["alert_seconds"] for r in rs if r["alert_seconds"] is not None]
        return (f"| {name} | {len(rs)} | {sum(r['clip_flagged'] for r in rs)}/{len(rs)} "
                f"({100 * np.mean([r['clip_flagged'] for r in rs]):.0f}%) | "
                f"{sum(r['call_alert'] for r in rs)}/{len(rs)} ({100 * np.mean([r['call_alert'] for r in rs]):.0f}%) | "
                f"{statistics.median(times):.0f} s |" if times else "- |")

    table = ["| Group / tool | Clips | Clip judged AI | Alert in simulated call | Median time to alert |",
             "|---|---|---|---|---|"]
    for key in ("group", "tool"):
        for value in sorted({r[key] for r in out}):
            table.append(line(value, [r for r in out if r[key] == value]))
    table.append(line("All clips", out))
    text = "\n".join(table)
    (ROOT / "baseline_results.md").write_text(
        "Model wav2vec2-base-asv-ft-v3, VoIP threshold. Clean audio, no call channel. "
        "Every clip is AI, so this measures detection only, not false alarms on real voices.\n\n" + text + "\n",
        encoding="utf-8")
    print("\n" + text)
    print(f"\nSaved {ROOT / 'baseline_results.csv'} and baseline_results.md")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("--file", required=True)
    p.add_argument("--tool", required=True)
    p.add_argument("--group", choices=["dev", "test"], required=True)
    p.add_argument("--voice")
    p.add_argument("--scenario")
    p.add_argument("--language")
    p = sub.add_parser("push")
    p.add_argument("--device", required=True)
    sub.add_parser("baseline")
    a = ap.parse_args()
    {"add": add, "push": push, "baseline": baseline}[a.cmd](a)


if __name__ == "__main__":
    main()
