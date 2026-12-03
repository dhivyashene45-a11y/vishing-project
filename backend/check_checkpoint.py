"""
check_checkpoint.py - score a PyTorch / Hugging Face wav2vec2 classifier directly (no ONNX),
so we can tell whether YOUR checkpoint learned anything, and compare it with a public
pretrained ASVspoof detector.

Examples (one line each, run from backend folder):
  # your own checkpoint
  python check_checkpoint.py --model "D:\\...\\wav2vec2-finetuned\\checkpoint-222" --manifest data\\processed\\eval_subset_1000_clean.csv

  # public detector trained on ASVspoof 2019 LA (downloads ~380 MB once)
  python check_checkpoint.py --model abhishtagatya/wav2vec2-base-960h-asv19-deepfake --manifest data\\processed\\eval_subset_1000_clean.csv
"""
import argparse, csv, json, os, sys
import numpy as np
import soundfile as sf
import torch
from sklearn.metrics import roc_auc_score, roc_curve
from transformers import AutoFeatureExtractor, AutoModelForAudioClassification
from transformers.utils import logging as hf_logging

SR = 16000

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True, help="local checkpoint folder or HF model id")
ap.add_argument("--manifest", required=True)
ap.add_argument("--processor", default=None, help="folder/id with preprocessor_config.json (auto if omitted)")
ap.add_argument("--limit", type=int, default=200)
ap.add_argument("--seconds", type=float, default=4.0)
ap.add_argument("--spoof-index", type=int, default=None, help="override; otherwise taken from config.id2label")
a = ap.parse_args()

# ---- training history (local checkpoints only) ----
ts = os.path.join(a.model, "trainer_state.json")
if os.path.exists(ts):
    st = json.load(open(ts, encoding="utf-8"))
    print(f"[trainer_state] global_step={st.get('global_step')} epoch={st.get('epoch')} "
          f"best_metric={st.get('best_metric')} best_ckpt={st.get('best_model_checkpoint')}")
    for h in st.get("log_history", []):
        if any(k.startswith("eval_") for k in h):
            keep = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in h.items()
                    if k in ("step", "epoch") or k.startswith("eval_")}
            print("   ", keep)
    losses = [h["loss"] for h in st.get("log_history", []) if "loss" in h]
    if losses:
        print(f"   train loss: first={losses[0]:.4f} last={losses[-1]:.4f} (n={len(losses)} logs)")

# ---- load model, surfacing 'newly initialized' warnings ----
hf_logging.set_verbosity_warning()
model = AutoModelForAudioClassification.from_pretrained(a.model)
model.eval()
cfg = model.config
print(f"\n[config] architectures={cfg.architectures} id2label={cfg.id2label}")

proc_src = a.processor
if proc_src is None:
    cands = [a.model, os.path.dirname(a.model.rstrip("\\/"))] if os.path.isdir(a.model) else [a.model]
    proc_src = next((c for c in cands if os.path.exists(os.path.join(c, "preprocessor_config.json"))), None) \
        or (a.model if not os.path.isdir(a.model) else "facebook/wav2vec2-base")
fe = AutoFeatureExtractor.from_pretrained(proc_src)
print(f"[processor] from {proc_src} | do_normalize={getattr(fe, 'do_normalize', None)}")

spoof_idx = a.spoof_index
if spoof_idx is None:
    for i, name in cfg.id2label.items():
        if str(name).lower() in ("spoof", "fake", "deepfake", "synthetic"):
            spoof_idx = int(i)
    if spoof_idx is None:
        spoof_idx = 1
        print("[warn] id2label has no 'spoof'/'fake' name (generic LABEL_0/1). Assuming spoof_index=1; "
              "if AUC comes out < 0.5, the real index is 0.")
print(f"[spoof_index] {spoof_idx}")

clf = getattr(model, "classifier", None)
if clf is not None:
    w = clf.weight.detach()
    print(f"[classifier head] weight std={w.std():.4f} (random init is ~0.02; trained heads are usually larger)")

# ---- data ----
rows = list(csv.DictReader(open(a.manifest, newline="", encoding="utf-8-sig")))
pcol = next(c for c in rows[0] if c.lower() in ("audio_path", "path", "filepath", "file_path"))
bona = [r for r in rows if r["label"].strip().lower() == "bonafide"][: a.limit // 2]
spoof = [r for r in rows if r["label"].strip().lower() == "spoof"][: a.limit // 2]
subset = bona + spoof
n = int(a.seconds * SR)

def load(p):
    wav, sr = sf.read(p, dtype="float32", always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if sr != SR:
        import librosa
        wav = librosa.resample(wav, orig_sr=sr, target_sr=SR)
    return np.pad(wav, (0, max(0, n - len(wav))))[:n]

y, s, gaps = [], [], []
with torch.no_grad():
    for i, r in enumerate(subset):
        try:
            wav = load(r[pcol])
        except Exception:
            continue
        inp = fe(wav, sampling_rate=SR, return_tensors="pt")
        logits = model(**inp).logits[0]
        p = torch.softmax(logits, -1)[spoof_idx].item()
        y.append(1 if r["label"].strip().lower() == "spoof" else 0)
        s.append(p)
        gaps.append((logits.max() - logits.min()).item())
        if (i + 1) % 50 == 0:
            print(f"  scored {i+1}/{len(subset)}")

y, s = np.array(y), np.array(s)
auc = roc_auc_score(y, s)
fpr, tpr, thr = roc_curve(y, s)
k = np.nanargmin(np.abs((1 - tpr) - fpr))
pred = (s >= 0.5).astype(int)
acc = (pred == y).mean()
print(f"\n[RESULT] n={len(y)} ({(y==0).sum()} bonafide / {(y==1).sum()} spoof)")
print(f"  AUC={auc:.3f}  EER={(fpr[k] + 1 - tpr[k]) / 2:.3f} @thr={thr[k]:.4f}  acc@0.5={acc:.3f}")
print(f"  score range [{s.min():.3f}, {s.max():.3f}]  std={s.std():.4f}  mean logit gap={np.mean(gaps):.3f}")
print("""
READ:
  logit gap < 0.3 and AUC ~0.5  -> classifier never learned (too few steps / lr / imbalance / head not loaded)
  AUC < 0.5                     -> spoof index flipped; rerun with the other --spoof-index
  AUC > 0.9                     -> usable model; export this to ONNX for main.py
""")