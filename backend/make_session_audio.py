"""
make_session_audio.py - build ONE long audio file for automatic data collection.

Layout:  [beep] real block 1 [beep] fake block 1 [beep] real block 2 [beep] fake block 2 ...
Each block = ~2 min of TEST-split clips (never training data). Before each block a
3-pip 1 kHz beep marks where it starts. A schedule JSON records every block's label
and timing, so cut_session.py can cut and label the recording automatically.

Usage (from backend folder):
  python make_session_audio.py --blocks 6 --block-seconds 120 --name session1
Output:
  data/sessions/session1.wav            <- play this next to the CALLING phone
  data/sessions/session1_schedule.json  <- keep it; cut_session.py needs it
"""
import argparse, csv, json, math, random
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SR = 16000
BEEP_HZ = 1000


def beep_marker():
    """3 short 1 kHz pips (non-stationary, so phone noise-suppression keeps them)."""
    t = np.arange(int(0.25 * SR)) / SR
    pip = 0.6 * np.sin(2 * np.pi * BEEP_HZ * t)
    ramp = np.minimum(1, np.minimum(t, t[::-1]) / 0.01)
    pip = (pip * ramp).astype(np.float32)
    gap = np.zeros(int(0.15 * SR), np.float32)
    return np.concatenate([pip, gap, pip, gap, pip, np.zeros(int(1.0 * SR), np.float32)])


def load(p):
    x, sr = sf.read(str(p), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        g = math.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    return (x / (np.abs(x).max() + 1e-9) * 0.7).astype(np.float32)


def build_block(pool, seconds):
    parts, used, total = [], [], 0
    gap = np.zeros(int(0.6 * SR), np.float32)
    while total < seconds * SR and pool:
        p = pool.pop()
        try:
            x = load(p)
        except Exception:
            continue
        parts += [x, gap]; used.append(p); total += len(x) + len(gap)
    return (np.concatenate(parts) if parts else np.zeros(0, np.float32)), used


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asv-test", default="data/splits/test.csv")
    ap.add_argument("--for-test", default="data/raw/for_dataset/testing")
    ap.add_argument("--out-dir", default="data/sessions")
    ap.add_argument("--name", default="session1")
    ap.add_argument("--blocks", type=int, default=6, help="blocks PER CLASS")
    ap.add_argument("--block-seconds", type=float, default=120)
    ap.add_argument("--seed", type=int, default=11)
    a = ap.parse_args()
    rng = random.Random(a.seed + hash(a.name) % 1000)

    pools = {"real": [], "fake": []}
    with open(a.asv_test, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            pools["real" if r["label"].strip() == "bonafide" else "fake"].append(r["audio_path"])
    for cls in ("real", "fake"):
        d = Path(a.for_test) / cls
        if d.exists():
            pools[cls] += [str(p) for p in d.rglob("*") if p.suffix.lower() in (".wav", ".flac")]
        rng.shuffle(pools[cls])

    lead = np.zeros(int(3 * SR), np.float32)          # 3 s of silence at the very start
    audio, t, schedule = [lead], len(lead), []
    marker = beep_marker()
    for k in range(a.blocks):
        for cls in ("real", "fake"):
            block, used = build_block(pools[cls], a.block_seconds)
            if len(block) == 0:
                continue
            schedule.append({"index": len(schedule), "label": cls,
                             "marker_start_s": t / SR,
                             "block_start_s": (t + len(marker)) / SR,
                             "block_seconds": len(block) / SR,
                             "clips": used})
            audio += [marker, block]
            t += len(marker) + len(block)
    audio.append(np.zeros(int(2 * SR), np.float32))
    audio = np.concatenate(audio)

    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    wav = out / f"{a.name}.wav"
    sf.write(str(wav), audio, SR, subtype="PCM_16")
    json.dump({"name": a.name, "sample_rate": SR, "blocks": schedule},
              open(out / f"{a.name}_schedule.json", "w"), indent=2)
    print(f"Wrote {wav}  ({len(audio) / SR / 60:.1f} min, {len(schedule)} blocks: "
          f"{sum(b['label'] == 'real' for b in schedule)} real / {sum(b['label'] == 'fake' for b in schedule)} fake)")
    print(f"Schedule: {out / (a.name + '_schedule.json')}")


if __name__ == "__main__":
    main()