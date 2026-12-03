"""
diagnose_model.py - pinpoint WHY the vishing model scores ~0.5 on everything.

Checks:
  1. FLAC decode audit (soundfile) -> are the 438 "corrupt" files really corrupt?
  2. FP32 vs INT8 ONNX: does quantization collapse the scores, or was the model already weak?
  3. Normalized vs raw input: is there a train/inference preprocessing mismatch?

Manifest CSV columns expected: path,label   (label = bonafide | spoof)

Usage (one line, run from backend folder):
  python diagnose_model.py --manifest eval_manifest.csv --fp32 vishing_model.onnx --int8 vishing_model_quantized.onnx --spoof-index 0
"""
import argparse, csv, sys
import numpy as np
import soundfile as sf
import onnxruntime as ort
from sklearn.metrics import roc_auc_score, roc_curve

SR = 16000
CLIP = 4 * SR  # 4-second window


def load(path):
    wav, sr = sf.read(path, dtype="float32", always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if sr != SR:
        import librosa
        wav = librosa.resample(wav, orig_sr=sr, target_sr=SR)
    if len(wav) < CLIP:
        wav = np.pad(wav, (0, CLIP - len(wav)))
    return wav[:CLIP]


def normalize(w):
    return (w - w.mean()) / np.sqrt(w.var() + 1e-7)


def softmax(x):
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def run(sess, wav):
    name = sess.get_inputs()[0].name
    logits = sess.run(None, {name: wav[None, :].astype(np.float32)})[0][0]
    return logits


def eer(y, s):
    fpr, tpr, thr = roc_curve(y, s)
    fnr = 1 - tpr
    i = np.nanargmin(np.abs(fnr - fpr))
    return (fpr[i] + fnr[i]) / 2, thr[i]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--fp32", required=True)
    ap.add_argument("--int8", required=True)
    ap.add_argument("--spoof-index", type=int, default=0)
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--path-col", default=None)
    ap.add_argument("--label-col", default=None)
    ap.add_argument("--audio-dir", default=None, help="fallback folder if manifest holds bare file IDs")
    ap.add_argument("--spoof-label", default="1", help="if labels are numeric: which value means spoof (0 or 1)")
    a = ap.parse_args()

    raw_rows = list(csv.DictReader(open(a.manifest, newline="", encoding="utf-8-sig")))
    cols = list(raw_rows[0].keys())
    print(f"Manifest rows: {len(raw_rows)} | columns: {cols}")

    def pick(cands, given):
        if given:
            return given
        low = {c.lower().strip(): c for c in cols}
        for c in cands:
            if c in low:
                return low[c]
        sys.exit(f"Could not find column among {cands}. Columns are {cols}. Pass --path-col / --label-col.")

    pcol = pick(["path", "filepath", "file_path", "audio_path", "wav_path", "flac_path", "file", "filename", "audio"], a.path_col)
    lcol = pick(["label", "key", "class", "target", "y", "is_spoof", "gt"], a.label_col)
    print(f"Using path column '{pcol}', label column '{lcol}'")

    import os
    mdir = os.path.dirname(os.path.abspath(a.manifest))
    search_roots = [os.getcwd(), mdir, os.path.dirname(mdir), os.path.dirname(os.path.dirname(mdir))]

    def resolve(p):
        p = p.strip()
        if os.path.isabs(p):
            return p
        for root in search_roots:
            cand = os.path.join(root, p)
            if os.path.exists(cand):
                return cand
        if a.audio_dir:
            for ext in ("", ".flac", ".wav"):
                cand = os.path.join(a.audio_dir, os.path.basename(p) + ext)
                if os.path.exists(cand):
                    return cand
        return p

    def norm_label(v):
        v = str(v).strip().lower()
        if v in ("spoof", "fake", "synthetic", "1") and not (v == "1" and a.spoof_label == "0"):
            return "spoof"
        if v in ("bonafide", "bona-fide", "real", "genuine", "0") and not (v == "0" and a.spoof_label == "0"):
            return "bonafide"
        if v == "0" and a.spoof_label == "0":
            return "spoof"
        if v == "1" and a.spoof_label == "0":
            return "bonafide"
        return None

    rows = []
    for r in raw_rows:
        lab = norm_label(r[lcol])
        if lab:
            rows.append({"path": resolve(r[pcol]), "label": lab})
    print(f"Usable rows: {len(rows)} ({sum(r['label']=='bonafide' for r in rows)} bonafide / {sum(r['label']=='spoof' for r in rows)} spoof)")
    print(f"Example path: {rows[0]['path']}  exists={os.path.exists(rows[0]['path'])}")

    # ---- 1. Decode audit ----
    ok, bad = [], []
    for r in rows:
        try:
            sf.read(r["path"], dtype="float32")  # full decode, catches mid-file sync errors
            ok.append(r)
        except Exception as e:
            bad.append((r["path"], type(e).__name__, str(e)[:80]))
    print(f"\n[1] Decode audit: {len(ok)} OK, {len(bad)} failed (soundfile {sf.__version__}, libsndfile {sf.__libsndfile_version__})")
    for p, t, m in bad[:10]:
        print(f"    FAIL {p} -> {t}: {m}")
    if bad:
        print("    If many fail: re-extract the ASVspoof tar.gz and upgrade soundfile>=0.12 before blaming the files.")

    # balanced subset
    bona = [r for r in ok if r["label"] == "bonafide"][: a.limit // 2]
    spoof = [r for r in ok if r["label"] == "spoof"][: a.limit // 2]
    subset = bona + spoof
    y = np.array([1 if r["label"] == "spoof" else 0 for r in subset])

    sessions = {
        "fp32": ort.InferenceSession(a.fp32, providers=["CPUExecutionProvider"]),
        "int8": ort.InferenceSession(a.int8, providers=["CPUExecutionProvider"]),
    }

    print(f"\n[2/3] Scoring {len(subset)} clips ({len(bona)} bonafide / {len(spoof)} spoof)...")
    results = {}
    for mname, sess in sessions.items():
        for prep in ("raw", "normalized"):
            scores, logit_gaps = [], []
            for r in subset:
                w = load(r["path"])
                if prep == "normalized":
                    w = normalize(w)
                lg = run(sess, w)
                p = softmax(lg)[a.spoof_index]
                scores.append(p)
                logit_gaps.append(abs(lg[0] - lg[1]))
            s = np.array(scores)
            auc = roc_auc_score(y, s)
            e, t = eer(y, s)
            results[(mname, prep)] = s
            print(f"  {mname:5s} | {prep:10s} | AUC={auc:.3f}  EER={e:.3f} @thr={t:.4f} | "
                  f"score range [{s.min():.3f},{s.max():.3f}] std={s.std():.4f} | mean |logit gap|={np.mean(logit_gaps):.3f}")

    # agreement fp32 vs int8
    for prep in ("raw", "normalized"):
        d = np.abs(results[("fp32", prep)] - results[("int8", prep)])
        print(f"  fp32 vs int8 ({prep}): mean |diff| = {d.mean():.4f}, max = {d.max():.4f}")

    print("""
HOW TO READ THIS
  * fp32 AUC also ~0.65 and logit gap < 0.5   -> model is under-trained; quantization is NOT the cause. Retrain.
  * fp32 AUC much higher than int8            -> quantization is hurting; ship FP32 or use per-channel QInt8.
  * 'normalized' AUC >> 'raw' AUC (or reverse) -> preprocessing mismatch: make main.py match the training feature extractor.
  * AUC < 0.5 anywhere                         -> spoof-index / label mapping is flipped for that setup.
""")


if __name__ == "__main__":
    sys.exit(main())