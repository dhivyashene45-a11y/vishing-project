from pathlib import Path
import sys
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, roc_auc_score, roc_curve

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
  sys.path.insert(0, str(BACKEND_DIR))

from app.models.wav2vec2_model import VoiceSpoofDetector  # noqa: E402


class ModelEvaluator:

  def __init__(
      self,
      test_corpus_path: str = "data/synthetic_test",
      threshold: float = 0.5173,
      spoof_index: int = 0,
  ):
    self.test_path = Path(test_corpus_path)
    self.detector = VoiceSpoofDetector(
        threshold=threshold, spoof_index=spoof_index
    )

  def _compute_eer(self, labels, scores):
    fpr, tpr, thresholds = roc_curve(labels, scores)
    fnr = 1.0 - tpr
    idx = int(np.nanargmin(np.abs(fnr - fpr)))
    return float(fpr[idx]), float(thresholds[idx])

  def evaluate_csv(
      self, csv_path: str = "data/processed/eval_subset_1000_clean.csv"
  ):
    csv_file = Path(csv_path)
    if not csv_file.is_absolute():
      csv_file = BACKEND_DIR / csv_file

    df = pd.read_csv(csv_file)
    predictions = []
    ground_truth = []
    valid_rows = []
    clean_manifest_rows = []
    skipped_count = 0

    for _, row in df.iterrows():
      audio_file = Path(str(row["audio_path"]))
      if not audio_file.exists():
        print(f"⚠️ Missing file, skipping: {audio_file}")
        skipped_count += 1
        continue

      label_str = str(row["label"]).strip().lower()
      gt = 1 if label_str == "spoof" else 0

      try:
        result = self.detector.predict(str(audio_file))
        score = float(result["spoof_probability"])
      except Exception as exc:
        skipped_count += 1
        print(
            f"⚠️ Corrupted/unreadable audio ({row.get('utterance_id', 'unknown')}):"
            f" {audio_file} | {exc}"
        )
        continue

      pred = 1 if score >= self.detector.threshold else 0
      predictions.append(score)
      ground_truth.append(gt)

      clean_manifest_rows.append(row.to_dict())
      row_dict = row.to_dict()
      row_dict["gt_label"] = gt
      row_dict["spoof_probability"] = score
      row_dict["pred_label"] = pred
      valid_rows.append(row_dict)

    if skipped_count > 0:
      print(f"\nℹ️ Skipped {skipped_count} unreadable/missing file(s).")

    clean_csv = csv_file.with_name(
        csv_file.stem.replace("_clean", "") + "_clean.csv"
    )
    pd.DataFrame(clean_manifest_rows).to_csv(clean_csv, index=False)

    pred_stem = csv_file.stem.replace("_clean", "")
    pred_df = pd.DataFrame(valid_rows)
    out_pred_csv = csv_file.with_name(f"{pred_stem}_predictions.csv")
    pred_df.to_csv(out_pred_csv, index=False)
    print(f"💾 Saved per-file predictions to: {out_pred_csv}")

    results = self._summarize_metrics(ground_truth, predictions)

    if "codec" in pred_df.columns and len(pred_df) > 0:
      print("\n📡 Accuracy by codec:")
      for codec, grp in pred_df.groupby("codec"):
        acc = accuracy_score(grp["gt_label"], grp["pred_label"])
        print(f"  {codec}: {acc:.3f} (n={len(grp)})")

    return results

  def _summarize_metrics(self, ground_truth, predictions):
    if not ground_truth:
      print("⚠️ No valid audio samples evaluated.")
      return {
          "accuracy": float("nan"),
          "f1_score": float("nan"),
          "auc_roc": float("nan"),
          "eer": float("nan"),
          "eer_threshold": float("nan"),
          "confusion_matrix": [],
      }

    thresh = self.detector.threshold
    pred_at_thresh = [1 if p >= thresh else 0 for p in predictions]
    eer, eer_thresh = self._compute_eer(ground_truth, predictions)
    pred_at_eer = [1 if p >= eer_thresh else 0 for p in predictions]

    accuracy = accuracy_score(ground_truth, pred_at_thresh)
    f1 = f1_score(ground_truth, pred_at_thresh, zero_division=0)
    auc = (
        roc_auc_score(ground_truth, predictions)
        if len(set(ground_truth)) > 1
        else float("nan")
    )
    cm = confusion_matrix(ground_truth, pred_at_thresh)

    acc_eer = accuracy_score(ground_truth, pred_at_eer)
    f1_eer = f1_score(ground_truth, pred_at_eer, zero_division=0)
    cm_eer = confusion_matrix(ground_truth, pred_at_eer)

    print(
        f"📊 Evaluation Results (spoof_index={self.detector.spoof_index},"
        f" threshold={thresh:.4f}):"
    )
    print(f"  Accuracy: {accuracy:.3f}")
    print(f"  F1-Score: {f1:.3f}")
    print(f"  AUC-ROC:  {auc:.3f}")
    print(f"  EER:      {eer:.3f} (at threshold {eer_thresh:.4f})")
    print(f"  Confusion Matrix:\n{cm}")

    print(f"\n🎯 At EER Threshold ({eer_thresh:.4f}):")
    print(f"  Accuracy: {acc_eer:.3f} | F1-Score: {f1_eer:.3f}")
    print(f"  Confusion Matrix:\n{cm_eer}")

    return {
        "accuracy": accuracy,
        "f1_score": f1,
        "auc_roc": auc,
        "eer": eer,
        "eer_threshold": eer_thresh,
        "confusion_matrix": cm.tolist(),
    }


if __name__ == "__main__":
  clean_path = (
      BACKEND_DIR / "data" / "processed" / "eval_subset_1000_clean.csv"
  )
  raw_path = BACKEND_DIR / "data" / "processed" / "eval_subset_1000.csv"
  target_csv = clean_path if clean_path.exists() else raw_path

  evaluator = ModelEvaluator(threshold=0.5173, spoof_index=0)
  evaluator.evaluate_csv(str(target_csv))