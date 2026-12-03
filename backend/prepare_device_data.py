"""
prepare_device_data.py - turn on-device call recordings into training data (model v3).

Input (you sort the pulled WAV files by hand):
  data/device/real/*.wav   calls where the caller was a REAL human
  data/device/fake/*.wav   calls where an AI / TTS voice was played into the call

What it does:
  1. Splits CALLS (not segments) into train / dev / test, so no call leaks across splits.
  2. Cuts each call into 6 s segments (silent segments skipped) -> data/device_segments/...
  3. Writes data/splits_v3/{train,dev,test}.csv = previous combined splits + device segments
     (device training rows repeated --device-repeat times so the small set is not drowned out),
     plus device-only dev/test CSVs for calibration and evaluation.

Usage (one line, from backend folder):
  python prepare_device_data.py --device-dir data\\device --base-splits data\\splits_combined --out-dir data\\splits_v3
"""
import argparse, csv, math, os, random
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SR = 16000
COLS = ["audio_path", "label", "speaker_id", "utterance_id", "codec", "attack_id", "source"]


def load(path):
    x, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        g = math.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    return x


def segments(x, seg_s, min_rms):
    n = int(seg_s * SR)
    out = []
    for i in range(0, len(x) - n + 1, n):
        s = x[i:i + n]
        if np.sqrt((s ** 2).mean()) >= min_rms:
            out.append(s)
    return out


def read_csv(p):
    with open(p, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r.setdefault("source", "ASVspoof2021LA")
    return rows


def write_csv(p, rows):
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device-dir", default="data/device")
    ap.add_argument("--base-splits", default="data/splits_combined")
    ap.add_argument("--seg-dir", default="data/device_segments")
    ap.add_argument("--out-dir", default="data/splits_v3")
    ap.add_argument("--seg-seconds", type=float, default=6.0)
    ap.add_argument("--min-rms", type=float, default=0.003, help="skip near-silent segments")
    ap.add_argument("--split", default="0.6,0.2,0.2", help="train,dev,test fractions of CALLS")
    ap.add_argument("--device-repeat", type=int, default=4, help="repeat device train rows N times")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    fr = [float(v) for v in a.split.split(",")]

    dev_rows = {"train": [], "dev": [], "test": []}
    for label, sub in (("bonafide", "real"), ("spoof", "fake")):
        calls = sorted(Path(a.device_dir, sub).glob("*.wav"))
        if len(calls) < 3:
            raise SystemExit(f"Need at least 3 calls in {Path(a.device_dir, sub)} (found {len(calls)}).")
        rng.shuffle(calls)
        n1 = max(1, int(len(calls) * fr[0])); n2 = n1 + max(1, int(len(calls) * fr[1]))
        plan = {"train": calls[:n1], "dev": calls[n1:n2], "test": calls[n2:]}
        for split, files in plan.items():
            for f in files:
                segs = segments(load(f), a.seg_seconds, a.min_rms)
                outdir = Path(a.seg_dir, split, sub); outdir.mkdir(parents=True, exist_ok=True)
                for k, s in enumerate(segs):
                    p = outdir / f"{f.stem}_seg{k:02d}.wav"
                    sf.write(str(p), s, SR, subtype="PCM_16")
                    dev_rows[split].append({"audio_path": str(p.resolve()), "label": label,
                                            "speaker_id": f"DEV_{f.stem}", "utterance_id": p.stem,
                                            "codec": "device_call", "attack_id": "DEVICE_TTS" if label == "spoof" else "-",
                                            "source": "Device"})
            print(f"{sub:4s} {split:5s}: {len(files)} calls -> {sum(1 for r in dev_rows[split] if r['label'] == label)} segments")

    os.makedirs(a.out_dir, exist_ok=True)
    for split in ("train", "dev", "test"):
        base = read_csv(os.path.join(a.base_splits, f"{split}.csv"))
        device = dev_rows[split] * (a.device_repeat if split == "train" else 1)
        rows = base + device
        rng.shuffle(rows)
        write_csv(os.path.join(a.out_dir, f"{split}.csv"), rows)
        write_csv(os.path.join(a.out_dir, f"{split}_device_only.csv"), dev_rows[split])
        c = Counter((r["source"], r["label"]) for r in rows)
        print(f"{split:5s}: {len(rows)} rows | " + " | ".join(f"{s}/{l}={n}" for (s, l), n in sorted(c.items())))
    print(f"\nDevice-only dev/test CSVs: {a.out_dir}\\dev_device_only.csv, {a.out_dir}\\test_device_only.csv")


if __name__ == "__main__":
    main()