"""
make_combined_splits.py - merge ASVspoof splits (data/splits) with the Fake-or-Real (FoR)
dataset's own training / validation / testing folders into data/splits_combined.

FoR's official split is kept: training -> train, validation -> dev, testing -> test,
so the FoR test clips are never used for training or threshold calibration.

Usage (one line, from backend folder):
  python make_combined_splits.py --asv-dir data\\splits --for-root data\\raw\\for_dataset --out-dir data\\splits_combined --for-train-per-class 2000 --for-dev-per-class 300
"""
import argparse, csv, os, random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import soundfile as sf

AUDIO_EXT = {".wav", ".flac", ".ogg"}
COLS = ["audio_path", "label", "speaker_id", "utterance_id", "codec", "attack_id", "source"]


def readable(p):
    try:
        info = sf.info(str(p))
        return info.frames > info.samplerate * 0.5
    except Exception:
        return False


def for_rows(folder, label, n, rng, workers=8):
    files = sorted(p for p in Path(folder).rglob("*") if p.suffix.lower() in AUDIO_EXT)
    rng.shuffle(files)
    if n > 0:
        files = files[: int(n * 1.2) + 10]          # small surplus for unreadable files
    with ThreadPoolExecutor(workers) as ex:
        ok = [f for f, good in zip(files, ex.map(readable, files)) if good]
    if n > 0:
        ok = ok[:n]
    return [{"audio_path": str(f.resolve()), "label": label, "speaker_id": "FOR", "utterance_id": f.stem,
             "codec": "for", "attack_id": "FOR_TTS" if label == "spoof" else "-", "source": "FoR"} for f in ok]


def read_csv(p):
    with open(p, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["source"] = "ASVspoof2021LA"
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asv-dir", default="data/splits")
    ap.add_argument("--for-root", default="data/raw/for_dataset")
    ap.add_argument("--out-dir", default="data/splits_combined")
    ap.add_argument("--for-train-per-class", type=int, default=2000)
    ap.add_argument("--for-dev-per-class", type=int, default=300)
    ap.add_argument("--for-test-per-class", type=int, default=0, help="0 = all FoR test files")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    root = Path(a.for_root)

    def sub(split, cls):
        for cand in (root / split / cls, root / split / cls.capitalize()):
            if cand.exists():
                return cand
        raise SystemExit(f"Missing folder: {root / split / cls}")

    plan = {"train": ("training", a.for_train_per_class),
            "dev": ("validation", a.for_dev_per_class),
            "test": ("testing", a.for_test_per_class)}
    os.makedirs(a.out_dir, exist_ok=True)
    for split, (for_split, n) in plan.items():
        asv = read_csv(os.path.join(a.asv_dir, f"{split}.csv"))
        fr = for_rows(sub(for_split, "real"), "bonafide", n, rng) + for_rows(sub(for_split, "fake"), "spoof", n, rng)
        rows = asv + fr
        rng.shuffle(rows)
        out = os.path.join(a.out_dir, f"{split}.csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
        # separate FoR-only test file for cross-checking
        if split == "test":
            with open(os.path.join(a.out_dir, "test_for_only.csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(fr)
            with open(os.path.join(a.out_dir, "test_asv_only.csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(asv)
        by = Counter((r["source"], r["label"]) for r in rows)
        print(f"{split:5s}: {len(rows):5d} clips | " + " | ".join(f"{s}/{l}={c}" for (s, l), c in sorted(by.items())) + f" -> {out}")
    print("\nNext: train (see instructions).")


if __name__ == "__main__":
    main()