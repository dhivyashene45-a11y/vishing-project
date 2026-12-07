"""
Chapter 4 baselines: handcrafted features + classic classifiers on the SAME v4 splits as the wav2vec2 v4 model.

Data (no new split):
  train  data/splits_v4/train.csv   one 4 s window per row (random 4 s piece of the trimmed clip, fixed seed;
                                    Agora train clips are listed 6 times, so they give 6 different pieces)
  dev    data/splits_v4/dev.csv     4 s windows of the Agora dev clips  -> hyper-parameters and thresholds
  test   data/splits_v4/test.csv    4 s windows of the Agora test clips -> window-level results (used once)
  calls  the dev/test calls of evaluate_voip.py (received.csv), with the SAME live loop: 6 s buffer every 2 s,
         skip quiet (RMS < 0.002) or poor (speech-to-noise < 12 dB) updates, packet loss > 5 % not scored,
         call score = MEDIAN window score, live alert after >= 20 s of good speech.
Each window gets the backend preprocessing (trim 35 dB, repeat-pad to 4 s, zero mean / unit variance).

Features per window (frame 25 ms, hop 10 ms; mean and std over frames unless stated):
  MFCC 20 + delta + delta-delta, LFCC 20 + delta, spectral centroid / roll-off (85 %) / flatness / flux,
  zero-crossing rate, F0 (pYIN 60-400 Hz): mean, std, median, min, max of voiced frames + voiced fraction.
Models: Random Forest, SVM (RBF), Gradient Boosting (sklearn HistGradientBoosting; LightGBM is not installed).
Hyper-parameters chosen on dev window AUC only. Window threshold = dev window EER point; call threshold = dev
call EER point (the procedure used for v4). v4 is scored on exactly the same windows.

  python chapter4_baselines.py            (features and v4 scores are cached in data/chapter4/)
Output: data/chapter4/baselines.md (+ baselines_windows.csv, baselines_calls.csv)
"""
import argparse
import csv
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

import evaluate_voip as ev
import real_vs_ai as rv
from spoof_detector import SR, SpoofDetector, _norm, _repeat_pad, _resample, _trim

OUT = Path("data/chapter4")
SPLITS = Path("data/splits_v4")
V4 = ("models/spoof_w2v2_v4/onnx/model_fp32.onnx", "models/spoof_w2v2_v4/onnx/calibration.json")
WIN = 4 * SR
SEED = 20261207


# ---------------------------------------------------------------- windows (same steps as the backend)

def load(path):
    x, sr = sf.read(path, dtype="float32", always_2d=False)
    x = x if x.ndim == 1 else x.mean(axis=1)
    return _resample(x, sr)


def prep(x):
    """analyze_array for one window: trim, repeat-pad / cut to 4 s."""
    x = _trim(x, 35.0)
    return _repeat_pad(x, WIN) if len(x) <= WIN else x[:WIN]


def train_window(args):
    i, row = args
    x = _trim(load(row["audio_path"]), 35.0)
    if len(x) <= WIN:
        return _repeat_pad(x, WIN)
    s = np.random.default_rng(SEED + i).integers(0, len(x) - WIN + 1)
    return x[s:s + WIN]


def split_window(row):
    x = load(row["audio_path"])
    return prep(x[int(float(row["start_s"]) * SR):int(float(row["end_s"]) * SR)])


def call_windows(job):
    """The windows evaluate_voip.score would send to the model, with their times (s of audio)."""
    from app.models.wav2vec2_model import StreamingSession
    call_id, group, y, kind, source, path, loss = job
    base = {"call": call_id, "group": group, "y": y, "kind": kind, "source": source}
    if loss is not None and loss > ev.MAX_LOSS_PCT:
        return {**base, "poor": "packet loss", "w": [], "ts": [], "path": str(path)}
    x = load(path)
    ws, ts = [], []
    for end in range(4 * SR, len(x) + 1, 2 * SR):
        buf = x[max(0, end - 6 * SR):end]
        if float(np.sqrt(np.mean(buf[-2 * SR:] ** 2))) < ev.GATE:
            continue
        if StreamingSession.speech_to_noise_db(buf) < ev.MIN_SNR_DB:
            continue
        w = _trim(buf, 35.0)[-WIN:]
        if float(np.sqrt(np.mean(w ** 2))) < ev.GATE:
            continue
        ws.append(end)                               # window = window_at(x, end); audio is not passed around
        ts.append(end / SR)
    return {**base, "poor": "" if ws else "no good speech", "w": ws, "ts": ts, "path": str(path)}


def window_at(x, end):
    return _trim(x[max(0, end - 6 * SR):end], 35.0)[-WIN:]


# ---------------------------------------------------------------- features

def _lfcc_fb(n_fft=512, n_filt=40):
    freqs = np.linspace(0, SR / 2, n_fft // 2 + 1)
    edges = np.linspace(0, SR / 2, n_filt + 2)
    fb = np.zeros((n_filt, len(freqs)))
    for k in range(n_filt):
        lo, c, hi = edges[k:k + 3]
        fb[k] = np.clip(np.minimum((freqs - lo) / (c - lo), (hi - freqs) / (hi - c)), 0, None)
    return fb


_FB = _lfcc_fb()


def features(w):
    import librosa
    import scipy.fftpack
    x = _norm(w).astype(np.float32)
    kw = dict(n_fft=512, hop_length=160, win_length=400)
    S = np.abs(librosa.stft(x, **kw)) ** 2
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(librosa.feature.melspectrogram(S=S, sr=SR, n_mels=40)),
                                n_mfcc=20)
    lfcc = scipy.fftpack.dct(np.log(_FB @ S + 1e-10), axis=0, norm="ortho")[:20]
    mag = np.sqrt(S)
    flux = np.r_[0.0, np.sqrt((np.diff(mag, axis=1) ** 2).sum(axis=0))]
    frame = [mfcc, librosa.feature.delta(mfcc), librosa.feature.delta(mfcc, order=2),
             lfcc, librosa.feature.delta(lfcc),
             librosa.feature.spectral_centroid(S=mag, sr=SR), librosa.feature.spectral_rolloff(S=mag, sr=SR),
             librosa.feature.spectral_flatness(S=mag), flux[None, :],
             librosa.feature.zero_crossing_rate(x, frame_length=400, hop_length=160)]
    v = [np.r_[f.mean(axis=1), f.std(axis=1)] for f in frame]
    f0, voiced, _ = librosa.pyin(x, fmin=60, fmax=400, sr=SR, frame_length=1024, hop_length=320)
    f0 = f0[voiced & np.isfinite(f0)] if voiced is not None else np.array([])
    v.append(np.array([f0.mean(), f0.std(), np.median(f0), f0.min(), f0.max(), len(f0) / max(1, len(voiced))])
             if len(f0) else np.zeros(6))
    return np.concatenate(v).astype(np.float32)


FEATURE_NAMES = ([f"mfcc{k}_{s}" for s in ("mean", "std") for k in range(20)]
                 + [f"dmfcc{k}_{s}" for s in ("mean", "std") for k in range(20)]
                 + [f"ddmfcc{k}_{s}" for s in ("mean", "std") for k in range(20)]
                 + [f"lfcc{k}_{s}" for s in ("mean", "std") for k in range(20)]
                 + [f"dlfcc{k}_{s}" for s in ("mean", "std") for k in range(20)]
                 + [f"{n}_{s}" for n in ("centroid", "rolloff", "flatness", "flux", "zcr") for s in ("mean", "std")]
                 + ["f0_mean", "f0_std", "f0_median", "f0_min", "f0_max", "voiced_fraction"])


def _feat_job(args):
    kind, payload = args
    if kind == "call":                               # (path, [ends]) -> one feature row per window
        x = load(payload[0])
        return [features(window_at(x, e)) for e in payload[1]]
    w = train_window(payload) if kind == "train" else split_window(payload)
    return [features(w)]


def feature_matrix(name, jobs, workers):
    cache = OUT / f"features_{name}.npy"
    n = sum(len(p[1]) if k == "call" else 1 for k, p in jobs)
    if cache.exists():
        X = np.load(cache)
        if len(X) == n:
            return X
    t = time.time()
    with ProcessPoolExecutor(workers) as pool:
        X = np.stack([f for part in pool.map(_feat_job, jobs, chunksize=4) for f in part])
    np.save(cache, X)
    print(f"features {name}: {X.shape} in {time.time() - t:.0f} s", flush=True)
    return X


# ---------------------------------------------------------------- v4 on the same windows

def _v4_init():
    global _det
    _det = SpoofDetector(*V4)


def _v4_job(args):
    kind, payload = args
    if kind == "call":
        x = load(payload[0])
        return [_det._score_window(window_at(x, e))[1] for e in payload[1]]
    return [_det._score_window(split_window(payload))[1]]


def v4_scores(name, jobs, workers):
    cache = OUT / f"v4_{name}.npy"
    n = sum(len(p[1]) if k == "call" else 1 for k, p in jobs)
    if cache.exists():
        s = np.load(cache)
        if len(s) == n:
            return s
    t = time.time()
    with ProcessPoolExecutor(workers, initializer=_v4_init) as pool:
        s = np.array([v for part in pool.map(_v4_job, jobs, chunksize=4) for v in part])
    np.save(cache, s)
    print(f"v4 {name}: {len(s)} windows in {time.time() - t:.0f} s", flush=True)
    return s


# ---------------------------------------------------------------- models

def logit(p, eps=1e-4):
    p = np.clip(p, eps, 1 - eps)
    return np.log(p / (1 - p))


def candidates():
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC
    rf = [dict(n_estimators=500, max_features=mf, min_samples_leaf=leaf, max_depth=d)
          for mf in ("sqrt", 0.2) for leaf in (1, 5) for d in (None, 20)]
    svm = [dict(C=c, gamma=g) for c in (0.1, 1, 10, 100) for g in ("scale", 0.001, 0.01)]
    gb = [dict(learning_rate=lr, max_leaf_nodes=n, l2_regularization=l2, max_iter=500)
          for lr in (0.05, 0.1) for n in (15, 31, 63) for l2 in (0.0, 1.0)]
    return {
        "Random Forest": [(p, lambda p=p: RandomForestClassifier(**p, n_jobs=-1, random_state=SEED)) for p in rf],
        "SVM (RBF)": [(p, lambda p=p: make_pipeline(StandardScaler(), SVC(kernel="rbf", **p))) for p in svm],
        "Gradient Boosting": [(p, lambda p=p: HistGradientBoostingClassifier(**p, early_stopping=False,
                                                                             random_state=SEED)) for p in gb],
    }


def score_fn(model, X):
    """Score on a log-odds-like scale (higher = AI)."""
    if hasattr(model, "decision_function") and not hasattr(model, "predict_proba"):
        return model.decision_function(X)
    if hasattr(model, "predict_proba"):
        return logit(model.predict_proba(X)[:, 1])
    return model.decision_function(X)


# ---------------------------------------------------------------- metrics

def classify(y, s, thr):
    pred = s >= thr
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else float("nan")
    return dict(tp=tp, fp=fp, fn=fn, tn=tn, acc=(tp + tn) / len(y), prec=prec, rec=rec, f1=f1, fpr=fp / (fp + tn),
                bal=(rec + tn / (tn + fp)) / 2)


def summary(y, s, thr, boot=True):
    m = classify(y, s, thr)
    m["auc"] = ev.auc_fast(y, s)
    m["eer"] = ev.eer_threshold(y, s)[1]
    if boot:
        m["auc_ci"] = ev.bootstrap(y, s, ev.auc_fast)
        m["eer_ci"] = ev.bootstrap(y, s, lambda yy, ss: ev.eer_threshold(yy, ss)[1])
    return m


def call_scores(calls, per_window):
    """per_window: flat scores in the order of the windows of `calls` -> median per call + per-call lists."""
    out, k = [], 0
    for c in calls:
        n = len(c["w"])
        out.append(per_window[k:k + n])
        k += n
    return out


def live(los_list, ts_list, thr):
    return [ev.alert_time(list(l), t, thr) for l, t in zip(los_list, ts_list)]


# ---------------------------------------------------------------- report

def pct(v):
    return "-" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{100 * v:.1f} %"


def ci(m, k, scale=1.0, unit=""):
    lo, hi = m[f"{k}_ci"]
    return f"{scale * m[k]:.3f} ({scale * lo:.3f}-{scale * hi:.3f})" if scale == 1 else \
        f"{scale * m[k]:.1f}{unit} ({scale * lo:.1f}-{scale * hi:.1f})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=10, help="processes for feature extraction")
    ap.add_argument("--v4-workers", type=int, default=3)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rd = lambda s: list(csv.DictReader(open(SPLITS / f"{s}.csv", encoding="utf-8-sig")))
    train, dev, test = rd("train"), rd("dev"), rd("test")
    y_tr = np.array([int(r["label"] == "spoof") for r in train])
    y_dv = np.array([int(r["label"] == "spoof") for r in dev])
    y_te = np.array([int(r["label"] == "spoof") for r in test])

    # calls (same jobs as evaluate_voip.py)
    jobs = ev.calls(False)
    with ProcessPoolExecutor(a.workers) as pool:
        calls = list(pool.map(call_windows, jobs, chunksize=2))
    scored = [c for c in calls if c["w"]]
    poor = [c for c in calls if not c["w"]]
    cw = [("call", (c["path"], c["w"])) for c in scored]
    print(f"calls: {len(scored)} scored ({sum(len(c['w']) for c in scored)} windows), {len(poor)} poor", flush=True)

    X_tr = feature_matrix("train", [("train", (i, r)) for i, r in enumerate(train)], a.workers)
    X_dv = feature_matrix("dev", [("split", r) for r in dev], a.workers)
    X_te = feature_matrix("test", [("split", r) for r in test], a.workers)
    X_cw = feature_matrix("calls", cw, a.workers)
    for name, X in (("train", X_tr), ("dev", X_dv), ("test", X_te), ("calls", X_cw)):
        assert np.isfinite(X).all(), f"non-finite features in {name}"

    s4_dv = v4_scores("dev", [("split", r) for r in dev], a.v4_workers)
    s4_te = v4_scores("test", [("split", r) for r in test], a.v4_workers)
    s4_cw = v4_scores("calls", cw, a.v4_workers)

    # ---- tune on dev windows
    results, tuning = {}, []
    for name, cands in candidates().items():
        best = None
        for params, make in cands:
            t = time.time()
            m = make().fit(X_tr, y_tr)
            auc = ev.auc_fast(y_dv, score_fn(m, X_dv))
            tuning.append((name, json.dumps(params), auc, time.time() - t))
            print(f"  {name:18s} {params} dev AUC {auc:.4f} ({time.time() - t:.0f} s)", flush=True)
            if best is None or auc > best[0]:
                best = (auc, params, m)
        results[name] = best
    models = {"wav2vec2 v4 (fp32 ONNX)": None, **{k: v[2] for k, v in results.items()}}

    def all_scores(name):
        if models[name] is None:
            return s4_dv, s4_te, s4_cw
        m = models[name]
        return score_fn(m, X_dv), score_fn(m, X_te), score_fn(m, X_cw)

    groups = np.array([c["group"] for c in scored])
    yc = np.array([c["y"] for c in scored])
    ts_list = [c["ts"] for c in scored]
    win_rows, call_rows, per_model = [], [], {}
    for name in models:
        sd, st, sc = all_scores(name)
        thr_w = ev.eer_threshold(y_dv, sd)[0]
        if models[name] is None:                     # v4 keeps its calibrated window threshold (dev EER point)
            thr_w = math.log(0.10844262316823006 / (1 - 0.10844262316823006))
        win = summary(y_te, st, thr_w)
        los = call_scores(scored, sc)
        med = np.array([float(np.median(l)) for l in los])
        dv, te = groups == "dev", groups == "test"
        thr_c = ev.eer_threshold(yc[dv], med[dv])[0]
        call = summary(yc[te], med[te], thr_c)
        alerts = live([l for l, t in zip(los, te) if t], [x for x, t in zip(ts_list, te) if t], thr_c)
        yt = yc[te]
        call["live_fa"] = sum(t is not None for t, y in zip(alerts, yt) if y == 0)
        det_t = [t for t, y in zip(alerts, yt) if y == 1 and t is not None]
        call["live_det"], call["alert_s"] = len(det_t), (float(np.median(det_t)) if det_t else None)
        per_model[name] = dict(win=win, call=call, thr_w=thr_w, thr_c=thr_c)
        for r, s in zip(test, st):
            win_rows.append([name, r["utterance_id"], r["label"], r["attack_id"], round(float(s), 4)])
        for c, m_ in zip(scored, med):
            call_rows.append([name, c["call"], c["group"], "ai" if c["y"] else "real", c["source"],
                              len(c["w"]), round(float(m_), 4)])

    n_r, n_a = int((y_te == 0).sum()), int(y_te.sum())
    ct = groups == "test"
    cr, ca = int((yc[ct] == 0).sum()), int(yc[ct].sum())
    L = ["# Baselines vs v4 on the v4 splits", "",
         f"Train: `data/splits_v4/train.csv` ({len(train)} windows: {int((y_tr == 0).sum())} real, {int(y_tr.sum())} AI). "
         f"Dev: {len(dev)} Agora windows. Test: {len(test)} Agora windows ({n_r} real, {n_a} AI).",
         f"Calls (evaluate_voip.py loop): {int((groups == 'dev').sum())} dev, {int(ct.sum())} test ({cr} real, {ca} AI); "
         f"{len(poor)} poor-audio calls not scored.",
         f"Features: {X_tr.shape[1]} per window ({', '.join(['MFCC+Δ+ΔΔ', 'LFCC+Δ', 'centroid', 'roll-off', 'flatness', 'flux', 'ZCR', 'F0 stats'])}).",
         "AI = positive class. Window threshold: dev window EER point (v4: its calibrated 0.108, also the dev EER point). "
         "Call threshold: dev call EER point on the median score. Test used once. 95 % bootstrap ranges for AUC and EER; "
         "EER uses the best threshold on the test set itself, so it is optimistic.", "",
         "## Window level (test, 4 s windows)", "",
         "| Model | Accuracy | Balanced accuracy | Precision | Recall (AI detected) | F1 | False-alarm rate (real judged AI) | AUC | EER |",
         "|---|---|---|---|---|---|---|---|---|"]
    for name, m in per_model.items():
        w = m["win"]
        L.append(f"| {name} | {pct(w['acc'])} | {pct(w['bal'])} | {pct(w['prec'])} | {pct(w['rec'])} ({w['tp']}/{w['tp'] + w['fn']}) | "
                 f"{w['f1']:.3f} | {rv.rate(w['fp'], w['fp'] + w['tn'])} | {ci(w, 'auc')} | {ci(w, 'eer', 100, ' %')} |")
    L += ["", "## Call level (test calls, median of window scores; same live loop as the app)", "",
          "| Model | Accuracy | Balanced accuracy | Precision | Recall (AI calls detected) | F1 | Real calls judged AI | AUC | EER | "
          "Live rule: real calls with alert | Live rule: AI calls with alert | Median time to alert |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, m in per_model.items():
        c = m["call"]
        L.append(f"| {name} | {pct(c['acc'])} | {pct(c['bal'])} | {pct(c['prec'])} | {c['tp']}/{c['tp'] + c['fn']} | {c['f1']:.3f} | "
                 f"{rv.rate(c['fp'], c['fp'] + c['tn'])} | {ci(c, 'auc')} | {ci(c, 'eer', 100, ' %')} | "
                 f"{rv.rate(c['live_fa'], cr)} | {rv.rate(c['live_det'], ca)} | "
                 f"{'-' if c['alert_s'] is None else f'{c['alert_s']:.0f} s'} |")
    L += ["", "## Chosen hyper-parameters (best dev window AUC) and thresholds", "",
          "| Model | Parameters | Dev window AUC | Window threshold | Call threshold |", "|---|---|---|---|---|"]
    for name, m in per_model.items():
        p = "-" if models[name] is None else json.dumps(results[name][1])
        auc = ev.auc_fast(y_dv, s4_dv) if models[name] is None else results[name][0]
        L.append(f"| {name} | {p} | {auc:.4f} | {m['thr_w']:+.3f} | {m['thr_c']:+.3f} |")
    L += ["", "Scores: v4 = log-odds; RF and Gradient Boosting = logit of P(AI) (clipped at 1e-4); SVM = decision value.",
          "", "## Tuning runs (dev windows)", "", "| Model | Parameters | Dev AUC | Fit time |", "|---|---|---|---|"]
    L += [f"| {n} | `{p}` | {auc:.4f} | {t:.0f} s |" for n, p, auc, t in tuning]
    (OUT / "baselines.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    with open(OUT / "baselines_windows.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["model", "window", "label", "attack", "score"]] + win_rows)
    with open(OUT / "baselines_calls.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["model", "call", "group", "label", "source", "windows", "median_score"]] + call_rows)
    print("\n".join(L))


if __name__ == "__main__":
    main()
