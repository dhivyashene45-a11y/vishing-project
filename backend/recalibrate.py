"""
recalibrate.py - re-tune the decision threshold of a deployed ONNX model on audio from the
target channel (e.g. your phone's call recordings), WITHOUT retraining.

The threshold is set where false alarms = missed fakes (EER point) on the given dev CSV,
using exactly the backend's scoring (silence trim, 4 s windows, mean log-odds per file).
The old calibration.json is backed up to calibration.backup.json.

Usage (one line, from backend folder):
  python recalibrate.py --onnx models\\spoof_w2v2_v3\\onnx\\model_int8.onnx --calibration models\\spoof_w2v2_v3\\onnx\\calibration.json --dev-csv data\\splits_v3\\dev_device_only.csv
"""
import argparse, csv, json, math, shutil

import numpy as np
import soundfile as sf

from spoof_detector import SpoofDetector
from train_spoof_detector import eer_midpoint_threshold


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--dev-csv", required=True)
    a = ap.parse_args()

    det = SpoofDetector(a.onnx, a.calibration)
    rows = list(csv.DictReader(open(a.dev_csv, newline="", encoding="utf-8-sig")))
    y, lo = [], []
    for r in rows:
        wav, sr = sf.read(r["audio_path"], dtype="float32", always_2d=False)
        res = det.analyze_array(wav, sr)
        # recover mean log-odds from the calibrated risk: risk = sigmoid(mean_lo - logit(thr))
        risk = min(max(res["risk_score"], 1e-6), 1 - 1e-6)
        old_t = det.threshold
        mean_lo = math.log(risk / (1 - risk)) + math.log(old_t / (1 - old_t))
        y.append(1 if r["label"].strip().lower() == "spoof" else 0)
        lo.append(mean_lo)
    y, lo = np.array(y), np.array(lo)

    t_lo = eer_midpoint_threshold(y, lo, is_probability=False)                 # threshold on log-odds scale
    new_thr = 1.0 / (1.0 + math.exp(-t_lo))
    pred = (lo >= t_lo).astype(int)
    fpr = float(((pred == 1) & (y == 0)).sum() / max(1, (y == 0).sum()))
    fnr = float(((pred == 0) & (y == 1)).sum() / max(1, (y == 1).sum()))
    old_pred = (lo >= math.log(det.threshold / (1 - det.threshold))).astype(int)
    old_fpr = float(((old_pred == 1) & (y == 0)).sum() / max(1, (y == 0).sum()))
    old_fnr = float(((old_pred == 0) & (y == 1)).sum() / max(1, (y == 1).sum()))

    print(f"Dev files: {len(y)} ({(y == 0).sum()} real / {(y == 1).sum()} fake)")
    print(f"Old threshold {det.threshold:.6f}: real flagged {old_fpr:.1%}, fakes missed {old_fnr:.1%}")
    print(f"New threshold {new_thr:.6f}: real flagged {fpr:.1%}, fakes missed {fnr:.1%}")

    shutil.copy(a.calibration, a.calibration.replace(".json", ".backup.json"))
    cal = json.load(open(a.calibration))
    cal.update({"threshold": new_thr, "recalibrated_on": a.dev_csv,
                "recalibrated_fpr": fpr, "recalibrated_fnr": fnr})
    json.dump(cal, open(a.calibration, "w"), indent=2)
    print(f"Updated {a.calibration} (backup: {a.calibration.replace('.json', '.backup.json')})")


if __name__ == "__main__":
    main()