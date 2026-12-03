"""
make_manifest.py - build path,label CSV from an ASVspoof protocol file.

Works with:
  * ASVspoof 2021 LA/DF  trial_metadata.txt  (label = 6th column)
  * ASVspoof 2019 LA     *.trl.txt / *.trn.txt (label = last column)

Usage (one line):
  python make_manifest.py --protocol "D:\\...\\trial_metadata.txt" --audio-dir "D:\\...\\flac" --out eval_manifest.csv --n 1000
"""
import argparse, csv, os, random

ap = argparse.ArgumentParser()
ap.add_argument("--protocol", required=True)
ap.add_argument("--audio-dir", required=True)
ap.add_argument("--out", default="eval_manifest.csv")
ap.add_argument("--n", type=int, default=1000, help="total clips (balanced); 0 = all")
ap.add_argument("--seed", type=int, default=42)
a = ap.parse_args()

rows, missing = [], 0
with open(a.protocol, encoding="utf-8") as f:
    for line in f:
        parts = line.split()
        if len(parts) < 2:
            continue
        file_id = parts[1]
        label = next((p for p in parts if p in ("bonafide", "spoof")), None)
        if label is None:
            continue
        path = None
        for ext in (".flac", ".wav"):
            cand = os.path.join(a.audio_dir, file_id + ext)
            if os.path.exists(cand):
                path = cand
                break
        if path is None:
            missing += 1
            continue
        rows.append((os.path.abspath(path), label))

print(f"Protocol entries with audio found: {len(rows)} | missing on disk: {missing}")

random.seed(a.seed)
bona = [r for r in rows if r[1] == "bonafide"]
spoof = [r for r in rows if r[1] == "spoof"]
random.shuffle(bona); random.shuffle(spoof)
if a.n > 0:
    k = a.n // 2
    bona, spoof = bona[:k], spoof[:k]
out = bona + spoof
random.shuffle(out)

with open(a.out, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["path", "label"])
    w.writerows(out)

print(f"Wrote {len(out)} rows ({len(bona)} bonafide / {len(spoof)} spoof) -> {os.path.abspath(a.out)}")
print(f'Next: python diagnose_model.py --manifest "{os.path.abspath(a.out)}" --fp32 <fp32.onnx> --int8 <quantized.onnx> --spoof-index 0')