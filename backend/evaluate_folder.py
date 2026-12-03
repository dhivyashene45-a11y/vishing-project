"""
evaluate_folder.py - cross-dataset evaluation of the deployed ONNX detector on a folder
dataset laid out as <root>/<real-folder>/**/*.wav and <root>/<fake-folder>/**/*.wav
(e.g. the Fake-or-Real "FoR" dataset). Uses the exact backend pipeline (SpoofDetector):
silence trim, 4 s windows, calibrated threshold from calibration.json.

Usage (one line, from backend folder):
  python evaluate_folder.py --root data\\raw\\for_dataset --real-dir Real --fake-dir Fake --per-class 300 --out for_eval
Outputs: for_eval_predictions.csv, for_eval_metrics.json
"""
import argparse, csv, json, math, random, time
from pathlib import Path

import numpy as np
import soundfile as sf
from sklearn.metrics import confusion_matrix, roc_auc_score, roc_curve

from spoof_detector import SpoofDetector

AUDIO_EXT = {".wav", ".flac", ".ogg", ".mp3"}


def list_audio(folder):
    return sorted(p for p in Path(folder).rglob("*") if p.suffix.lower() in AUDIO_EXT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None, help="folder dataset root (use this OR --csv)")
    ap.add_argument("--csv", default=None, help="CSV with audio_path,label columns (use this OR --root)")
    ap.add_argument("--real-dir", default="Real")
    ap.add_argument("--fake-dir", default="Fake")
    ap.add_argument("--per-class", type=int, default=300, help="0 = all files")
    ap.add_argument("--onnx", default="models/spoof_w2v2/onnx/model_int8.onnx")
    ap.add_argument("--calibration", default="models/spoof_w2v2/onnx/calibration.json")
    ap.add_argument("--out", default="for_eval")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    random.seed(a.seed)
    sets = {}
    if a.csv:
        root = Path(a.csv)
        with open(a.csv, newline="", encoding="utf-8-sig") as fh:
            rows_in = list(csv.DictReader(fh))
        for label in ("bonafide", "spoof"):
            files = [Path(r["audio_path"]) for r in rows_in if r["label"].strip().lower() == label]
            random.shuffle(files)
            sets[label] = files if a.per_class <= 0 else files[:a.per_class]
            print(f"{label}: using {len(sets[label])} of {len(files)} files from {a.csv}")
    elif not a.root:
        raise SystemExit("Give --root (folder dataset) or --csv (manifest).")
    else:
        root = Path(a.root)
    for label, sub in (() if a.csv else (("bonafide", a.real_dir), ("spoof", a.fake_dir))):
        files = list_audio(root / sub)
        if not files:
            raise SystemExit(f"No audio found in {root / sub}. Check --root / --real-dir / --fake-dir.")
        random.shuffle(files)
        sets[label] = files if a.per_class <= 0 else files[:a.per_class]
        print(f"{label}: using {len(sets[label])} of {len(files)} files from {root / sub}")

    det = SpoofDetector(a.onnx, a.calibration)
    rows, t0 = [], time.time()
    total = sum(len(v) for v in sets.values())
    for label, files in sets.items():
        for f in files:
            try:
                wav, sr = sf.read(str(f), dtype="float32", always_2d=False)
                r = det.analyze_array(wav, sr)
            except Exception as e:
                print(f"  skip {f.name}: {e}")
                continue
            rows.append({"file": str(f), "label": label, "y": int(label == "spoof"),
                         "risk_score": r["risk_score"], "is_spoof": int(r["is_spoof"]),
                         "raw_spoof_probability": r["spoof_probability"], "confidence": r["confidence"],
                         "speech_seconds": r["speech_seconds_analyzed"], "num_windows": r["num_windows"],
                         "sufficient_audio": int(r["sufficient_audio"])})
            if len(rows) % 50 == 0:
                print(f"  scored {len(rows)}/{total} ({(time.time() - t0) / 60:.1f} min)")

    y = np.array([r["y"] for r in rows]); s = np.array([r["risk_score"] for r in rows])
    pred = np.array([r["is_spoof"] for r in rows])
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    fpr, tpr, _ = roc_curve(y, s); k = np.nanargmin(np.abs((1 - tpr) - fpr))
    m = {
        "dataset": str(root), "n": int(len(y)), "n_bonafide": int((y == 0).sum()), "n_spoof": int((y == 1).sum()),
        "auc": float(roc_auc_score(y, s)), "eer": float((fpr[k] + 1 - tpr[k]) / 2),
        "accuracy_at_calibrated_threshold": float((pred == y).mean()),
        "false_positive_rate_real_flagged": float(fp / max(1, fp + tn)),
        "false_negative_rate_fake_missed": float(fn / max(1, fn + tp)),
        "precision_spoof": float(tp / max(1, tp + fp)),
        "recall_spoof": float(tp / max(1, tp + fn)),
        "confusion_matrix[[tn,fp],[fn,tp]]": [[int(tn), int(fp)], [int(fn), int(tp)]],
        "mean_speech_seconds": float(np.mean([r["speech_seconds"] for r in rows])),
        "share_insufficient_audio": float(np.mean([1 - r["sufficient_audio"] for r in rows])),
    }
    with open(f"{a.out}_predictions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    json.dump(m, open(f"{a.out}_metrics.json", "w"), indent=2)

    print(f"\n[CROSS-DATASET] {root}  n={m['n']} ({m['n_bonafide']} real / {m['n_spoof']} fake)")
    print(f"  AUC={m['auc']:.4f}  EER={m['eer']:.4f}")
    print(f"  At calibrated threshold: accuracy={m['accuracy_at_calibrated_threshold']:.4f}  "
          f"real flagged (FPR)={m['false_positive_rate_real_flagged']:.4f}  "
          f"fakes missed (FNR)={m['false_negative_rate_fake_missed']:.4f}")
    print(f"  Confusion [[TN,FP],[FN,TP]] = {m['confusion_matrix[[tn,fp],[fn,tp]]']}")
    print(f"  Saved {a.out}_predictions.csv and {a.out}_metrics.json")


if __name__ == "__main__":
    main()