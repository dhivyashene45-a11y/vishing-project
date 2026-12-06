"""
VoIP evaluation of a model on audio received through Agora.

Clips:  data/voip_batch/received.csv (Simulated caller, batch mode; dev and test groups)
        data/voip_eval/manifest.csv  (Recording checklist: live human calls and single AI clips, both groups)
Same steps as the live check (StreamingSession, voip profile): a 6 s buffer every 2 s; an update is skipped
when the newest 2 s are quiet (RMS < 0.002) or the buffer is poor audio (speech-to-noise < 12 dB);
each scored update adds its newest 4 s window. Score of a call = MEDIAN log-odds of those windows.
Calls with heavy packet loss (mean Agora frame loss > 5%) are counted as poor audio, not scored.
Threshold = EER point of the dev calls (dev only). Test calls are used once, for the numbers below.
Live alert rule: median of the call so far >= threshold, after at least 20 s of good speech.

  python evaluate_voip.py --name v3
  python evaluate_voip.py --name v4 --model-dir models/spoof_w2v2_v4 --write-profile
  python evaluate_voip.py --name v3-clean --pool      (pipeline check on the clean pool clips, no Agora)
"""
import argparse
import csv
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

import real_vs_ai as rv
from spoof_detector import SpoofDetector, _trim

SR = 16000
GATE = 0.002
MIN_SNR_DB = 12.0
MAX_LOSS_PCT = 5.0
MIN_GOOD_SECONDS = 20.0
BATCH = Path("data/voip_batch")
LIVE = Path("data/voip_eval")
_det = None
_args = None


def calls(pool_only):
    """[(call_id, group, label 0/1, kind, source/tool, path, mean packet loss % or None)]"""
    out = []
    if pool_only:
        for r in csv.DictReader(open(BATCH / "pool" / "pool.csv", encoding="utf-8")):
            if r["group"] in ("dev", "test"):
                out.append((r["clip_id"], r["group"], int(r["label"] == "ai"), "clean pool clip",
                            f"{r['source']} / {r['tool']}", BATCH / "pool" / r["file"], None))
        return out
    if (BATCH / "received.csv").exists():
        for r in csv.DictReader(open(BATCH / "received.csv", encoding="utf-8")):
            if r["valid"] == "yes" and r["group"] in ("dev", "test"):
                out.append((f"{r['clip_id']}@{r['call_id']}", r["group"], int(r["label"] == "ai"),
                            "batch (simulated caller)", f"{r['source']} / {r['tool']}", BATCH / r["file"],
                            float(r["loss_pct_mean"]) if r.get("loss_pct_mean") else None))
    if (LIVE / "manifest.csv").exists():
        for r in csv.DictReader(open(LIVE / "manifest.csv", encoding="utf-8")):
            if r["valid"] == "yes":
                kind = "live human call" if r["label"] == "real" else "checklist AI clip"
                out.append((f"{r['call_id']}:{r.get('direction', '')}", r["group"], int(r["label"] == "ai"),
                            kind, r["tool"] or "real person", LIVE / r["audio_path"],
                            float(r["loss_pct_mean"]) if r.get("loss_pct_mean") else None))
    return out


def _init(onnx, cal):
    global _det
    _det = SpoofDetector(onnx, cal)


def score(job):
    from app.models.wav2vec2_model import StreamingSession
    call_id, group, y, kind, source, path, loss = job
    base = {"call": call_id, "group": group, "y": y, "kind": kind, "source": source, "loss": loss}
    if loss is not None and loss > MAX_LOSS_PCT:
        return {**base, "median": float("nan"), "mean": float("nan"), "windows": 0, "scored": 0,
                "poor": "packet loss", "los": [], "ts": [], "good_seconds": 0.0}
    x, sr = sf.read(path, dtype="float32", always_2d=False)
    x = x if x.ndim == 1 else x.mean(axis=1)
    los, ts, good, poor, n = [], [], 0.0, 0, 0
    for end in range(4 * SR, len(x) + 1, 2 * SR):
        n += 1
        buf = x[max(0, end - 6 * SR):end]
        if float(np.sqrt(np.mean(buf[-2 * SR:] ** 2))) < GATE:
            continue
        if StreamingSession.speech_to_noise_db(buf) < MIN_SNR_DB:
            poor += 1
            continue
        w = _trim(buf, _det.trim_db)[-_det.win:]
        if float(np.sqrt(np.mean(w ** 2))) < GATE:
            continue
        los.append(_det._score_window(w)[1])
        ts.append(end / SR)
        good += (len(buf) if len(los) == 1 else 2 * SR) / SR
    return {**base, "median": float(np.median(los)) if los else float("nan"),
            "mean": float(np.mean(los)) if los else float("nan"), "windows": n, "scored": len(los),
            "poor": "" if los else "no good speech", "poor_updates": poor, "los": los, "ts": ts,
            "good_seconds": good}


def alert_time(los, ts, thr):
    """Live rule: first update with >= 20 s of good speech and the median so far >= thr (seconds of audio)."""
    good = 0.0
    for k in range(len(los)):
        good += 4.0 if k == 0 else 2.0
        if good >= MIN_GOOD_SECONDS and np.median(los[:k + 1]) >= thr:
            return ts[k]
    return None


def auc_fast(y, s):
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    for v in np.unique(s):                                 # ties
        m = s == v
        ranks[m] = ranks[m].mean()
    n1, n0 = int(y.sum()), int((1 - y).sum())
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def eer_threshold(y, s):
    """EER point; the threshold is placed between neighbouring scores."""
    xs = np.unique(s)
    cands = np.r_[xs[0] - 1, (xs[:-1] + xs[1:]) / 2, xs[-1] + 1]
    def cost(t):
        far, miss = np.mean(s[y == 0] >= t), np.mean(s[y == 1] < t)
        return round(abs(far - miss), 9), round(far + miss, 9)
    lowest = min(cost(t) for t in cands)
    best_set = [t for t in cands if cost(t) == lowest]
    # several thresholds equally good (e.g. a gap between real and AI): take the middle, not the edge
    best = (min(best_set) + max(best_set)) / 2
    if cost(best) != lowest:                         # the equally good thresholds were not one range
        best = min(best_set, key=lambda t: abs(t - best))
    return float(best), float((np.mean(s[y == 0] >= best) + np.mean(s[y == 1] < best)) / 2)


def bootstrap(y, s, fn, n=1000, seed=0):
    rng = np.random.default_rng(seed)
    i0, i1 = np.where(y == 0)[0], np.where(y == 1)[0]
    vals = []
    for _ in range(n):
        idx = np.r_[rng.choice(i0, len(i0)), rng.choice(i1, len(i1))]
        vals.append(fn(y[idx], s[idx]))
    return np.percentile(vals, [2.5, 97.5])


def block(rows, thr, title):
    y = np.array([r["y"] for r in rows])
    s = np.array([r["median"] for r in rows])
    if len(rows) == 0 or len(set(y)) < 2:
        return [f"### {title}", "", f"Not enough calls of both kinds ({int((y == 0).sum())} real, "
                f"{int((y == 1).sum())} AI).", ""]
    fa, det = int((s[y == 0] >= thr).sum()), int((s[y == 1] >= thr).sum())
    a = auc_fast(y, s)
    a_ci = bootstrap(y, s, auc_fast)
    e = eer_threshold(y, s)[1]
    e_ci = bootstrap(y, s, lambda yy, ss: eer_threshold(yy, ss)[1])
    alerts = [alert_time(r["los"], r["ts"], thr) for r in rows]
    live_fa = sum(t is not None for t, r in zip(alerts, rows) if r["y"] == 0)
    live_det = [t for t, r in zip(alerts, rows) if r["y"] == 1 and t is not None]
    return [f"### {title}", "",
            "| Measure | Result (95% CI) |", "|---|---|",
            f"| Calls | {int((y == 0).sum())} real, {int((y == 1).sum())} AI |",
            f"| Real calls judged AI (false alarm) | {rv.rate(fa, int((y == 0).sum()))} |",
            f"| AI calls detected | {rv.rate(det, int((y == 1).sum()))} |",
            f"| Accuracy | {rv.rate(int((s[y == 0] < thr).sum()) + det, len(y))} |",
            f"| AUC | {a:.3f} ({a_ci[0]:.3f}-{a_ci[1]:.3f}) |",
            f"| EER (threshold chosen on these calls) | {100 * e:.1f}% ({100 * e_ci[0]:.1f}-{100 * e_ci[1]:.1f}%) |",
            f"| Live rule (median, >= 20 s good speech): real calls with an alert | {rv.rate(live_fa, int((y == 0).sum()))} |",
            f"| Live rule: AI calls with an alert | {rv.rate(len(live_det), int((y == 1).sum()))} |",
            f"| Live rule: median time to alert (seconds of audio) | {np.median(live_det):.0f} s |" if live_det else
            "| Live rule: median time to alert | - |", ""]


def main():
    global _args
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--model-dir", default="models/spoof_w2v2_v3")
    ap.add_argument("--pool", action="store_true", help="clean pool clips instead of received audio")
    ap.add_argument("--write-profile", action="store_true", help="save the dev threshold as a VoIP profile proposal")
    ap.add_argument("--workers", type=int, default=3)
    a = _args = ap.parse_args()
    onnx = str(Path(a.model_dir) / "onnx" / "model_fp32.onnx")
    cal = str(Path(a.model_dir) / "onnx" / "calibration.json")
    jobs = calls(a.pool)
    if not jobs:
        raise SystemExit("No labelled VoIP calls yet. Run the batch first.")
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(onnx, cal)) as pool:
        scored = list(pool.map(score, jobs, chunksize=2))
    rows = [r for r in scored if not math.isnan(r["median"])]
    poor_calls = [r for r in scored if math.isnan(r["median"])]

    dev = [r for r in rows if r["group"] == "dev"]
    test = [r for r in rows if r["group"] == "test"]
    yd = np.array([r["y"] for r in dev])
    if len(set(yd)) < 2:
        raise SystemExit("The dev group needs real and AI calls to choose a threshold.")
    thr, dev_eer = eer_threshold(yd, np.array([r["median"] for r in dev]))
    lines = [f"# VoIP evaluation: {a.name}", "",
             f"Model: `{onnx}`. Audio: {'clean pool clips (no Agora) - pipeline check only' if a.pool else 'received through Agora'}.",
             "Call score = median log-odds of the 4 s windows that pass the speech gate (RMS >= 0.002).",
             f"Threshold chosen on dev only: log-odds {thr:.2f} = P(AI) {rv.prob(thr):.4f} "
             f"(dev EER {100 * dev_eer:.1f}%). Ranges are 95% Wilson intervals (rates) or bootstrap (AUC, EER).",
             f"Poor audio, not scored: {len(poor_calls)} calls "
             f"({sum(r['poor'] == 'packet loss' for r in poor_calls)} packet loss, "
             f"{sum(r['poor'] == 'no good speech' for r in poor_calls)} no good speech); "
             f"{sum(r.get('poor_updates', 0) for r in rows)} updates skipped for low speech-to-noise in scored calls.",
             "Live human calls are the final test; batch clips skip the phone microphone.", ""]
    lines += block(dev, thr, "Dev (used to choose the threshold - optimistic)")
    lines += block(test, thr, "Test - all calls")
    for kind in sorted({r["kind"] for r in test}):
        lines += block([r for r in test if r["kind"] == kind], thr, f"Test - {kind}")
    lines += ["### Test - by source / tool (AI detected, or real calls judged AI)", "",
              "| Source / tool | Label | Calls | Judged AI | Median score |", "|---|---|---|---|---|"]
    for src in sorted({(r["source"], r["y"]) for r in test}):
        rs = [r for r in test if (r["source"], r["y"]) == src]
        k = sum(r["median"] >= thr for r in rs)
        lines.append(f"| {src[0]} | {'AI' if src[1] else 'real'} | {len(rs)} | {rv.rate(k, len(rs))} | "
                     f"{np.median([r['median'] for r in rs]):+.1f} |")
    out = BATCH / f"eval_{a.name}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with open(BATCH / f"eval_{a.name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["call", "group", "label", "kind", "source", "median_log_odds", "mean_log_odds", "windows", "scored"])
        for r in rows:
            w.writerow([r["call"], r["group"], "ai" if r["y"] else "real", r["kind"], r["source"],
                        round(r["median"], 4), round(r["mean"], 4), r["windows"], r["scored"]])
    if a.write_profile and not a.pool:
        prof = {"threshold": rv.prob(thr), "threshold_log_odds": thr, "aggregation": "median of window log-odds",
                "min_rms": GATE, "min_window_rms": GATE, "verdict_enabled": False,
                "calibrated_on": f"{len(dev)} dev VoIP calls ({int(yd.sum())} AI)", "dev_eer": dev_eer,
                "note": "Proposal. verdict_enabled stays false until you approve it."}
        p = Path(a.model_dir) / "calibration_voip_proposed.json"
        p.write_text(json.dumps(prof, indent=2), encoding="utf-8")
        lines.append(f"Profile proposal written: {p}")
    print("\n".join(lines))
    print("written:", out)


if __name__ == "__main__":
    main()
