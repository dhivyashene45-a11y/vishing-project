"""
compare_models.py - does v4 still work on non-VoIP audio? Scores data/splits_v4/test_dataset.csv
(the v3 test rows: ASVspoof 2021 LA, FoR, Device = SIM/speakerphone recordings) with v3 and v4,
using the backend pipeline (SpoofDetector: trim, 4 s windows, 2 s hop, mean log-odds).

No clip in test_dataset is in the v3 or v4 train/dev splits (checked by path).

Each model is judged at its own dev threshold:
  v3  P(AI) 0.00973  (splits_v3 dev, the dataset threshold; calibration.backup.json)
  v4  P(AI) 0.10844  (splits_v4 dev = Agora windows)
and, for the SIM/speakerphone rows, v3 at the live speaker profile 0.731 (recalibrated on device dev).
AUC and EER do not depend on a threshold; they are the fair comparison.

Usage:  python compare_models.py                                   (scores are cached in data/compare/)
        python compare_models.py --csv data/splits_v4/test.csv      (Agora test windows, start_s/end_s)
Output: data/compare/compare_v3_v4_<csv name>.md
"""
import argparse
import csv
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

import real_vs_ai as rv
from evaluate_voip import auc_fast, bootstrap, eer_threshold
from spoof_detector import SpoofDetector

OUT = Path("data/compare")
MODELS = {
    "v3": ("models/spoof_w2v2_v3/onnx/model_fp32.onnx", "models/spoof_w2v2_v3/onnx/calibration.backup.json"),
    "v4": ("models/spoof_w2v2_v4/onnx/model_fp32.onnx", "models/spoof_w2v2_v4/onnx/calibration.json"),
}
SPEAKER_LIVE_THR = 0.7310585786300049     # models/spoof_w2v2/onnx/calibration.json (v3, device recalibration)


def _init(onnx, cal):
    global _det
    _det = SpoofDetector(onnx, cal)


def _score(row):
    try:
        x, sr = sf.read(row["audio_path"], dtype="float32", always_2d=False)
        if row.get("start_s"):                               # splits_v4 dev/test: 4 s windows of a clip
            x = x[int(float(row["start_s"]) * sr):int(float(row["end_s"]) * sr)]
        r = _det.analyze_array(x, sr)
        return key(row), r["raw_log_odds"], r["num_windows"], ""
    except Exception as e:                                   # unreadable file: report, do not guess
        return key(row), None, 0, str(e)[:120]


def key(row):
    return f'{row["audio_path"]}|{row.get("start_s", "")}'


def scores(name, rows, workers, tag):
    cache = OUT / f"scores_{name}_{tag}.csv"
    if cache.exists():
        got = {r["key"]: r for r in csv.DictReader(open(cache, encoding="utf-8"))}
        if all(key(r) in got for r in rows):
            return got
    onnx, cal = MODELS[name]
    print(f"Scoring {len(rows)} clips with {name} ({onnx}) ...", flush=True)
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(onnx, cal)) as pool:
        res = list(pool.map(_score, rows, chunksize=8))
    with open(cache, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["key", "log_odds", "windows", "error"])
        w.writerows(res)
    return {k: {"key": k, "log_odds": lo, "windows": n, "error": e} for k, lo, n, e in res}


def lo(p):
    return math.log(p / (1 - p))


def metrics(y, s):
    if len(set(y)) < 2:
        return None
    a, a_ci = auc_fast(y, s), bootstrap(y, s, auc_fast)
    e, e_ci = eer_threshold(y, s)[1], bootstrap(y, s, lambda yy, ss: eer_threshold(yy, ss)[1])
    return a, a_ci, e, e_ci


def fmt(m):
    if m is None:
        return "-", "-"
    a, a_ci, e, e_ci = m
    return (f"{a:.3f} ({a_ci[0]:.3f}-{a_ci[1]:.3f})",
            f"{100 * e:.1f}% ({100 * e_ci[0]:.1f}-{100 * e_ci[1]:.1f}%)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/splits_v4/test_dataset.csv")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(a.csv, encoding="utf-8-sig")))
    tag = Path(a.csv).stem
    sc = {m: scores(m, rows, a.workers, tag) for m in MODELS}
    bad = {key(r) for r in rows for m in MODELS if sc[m][key(r)]["log_odds"] in (None, "")}
    rows = [r for r in rows if key(r) not in bad]
    for r in rows:
        r["y"] = int(r["label"] == "spoof")
        for m in MODELS:
            r[m] = float(sc[m][key(r)]["log_odds"])
    own = {"v3": lo(0.009727723430842161), "v4": lo(0.10844262316823006)}

    def table(groups, title):
        out = [f"### {title}", "",
               "| Group | Real / AI | AUC v3 | AUC v4 | EER v3 | EER v4 |", "|---|---|---|---|---|---|"]
        for g, rs in groups:
            y = np.array([r["y"] for r in rs])
            m3 = fmt(metrics(y, np.array([r["v3"] for r in rs])))
            m4 = fmt(metrics(y, np.array([r["v4"] for r in rs])))
            out.append(f"| {g} | {int((y == 0).sum())} / {int(y.sum())} | {m3[0]} | {m4[0]} | {m3[1]} | {m4[1]} |")
        return out + [""]

    def rates(groups, title):
        out = [f"### {title}", "",
               "| Group | Model @ threshold | Real judged AI (false alarm) | AI detected |", "|---|---|---|---|"]
        for g, rs in groups:
            real, ai = [r for r in rs if r["y"] == 0], [r for r in rs if r["y"] == 1]
            setups = [("v3", "v3 @ 0.0097 (v3 dataset dev)", own["v3"]), ("v4", "v4 @ 0.108 (v4 Agora dev)", own["v4"])]
            if g.startswith("Device"):
                setups.insert(1, ("v3", "v3 @ 0.731 (live speaker profile)", lo(SPEAKER_LIVE_THR)))
            for m, label, t in setups:
                out.append(f"| {g} | {label} | {rv.rate(sum(r[m] >= t for r in real), len(real))} | "
                           f"{rv.rate(sum(r[m] >= t for r in ai), len(ai))} |")
        return out + [""]

    by_source = [("All", rows)] + [(s, [r for r in rows if r["source"] == s]) for s in sorted({r["source"] for r in rows})]
    by_codec = [(c, [r for r in rows if r["codec"] == c]) for c in sorted({r["codec"] for r in rows})]
    agora_only = all(r["source"] == "AgoraVoIP" for r in rows)
    title = "Agora VoIP test windows" if agora_only else "the dataset test set (non-VoIP audio)"
    lines = [f"# v3 vs v4 on {title}", "",
             f"File: `{a.csv}` ({len(rows)} clips or windows scored, {len(bad)} unreadable and left out). "
             "Not in any train or dev split of v3 or v4.",
             "Both models: fp32 ONNX, backend pipeline (trim 35 dB, 4 s windows, 2 s hop, clip score = mean log-odds).",
             "AUC and EER are threshold-free (EER uses the best threshold on these clips, so it is optimistic). "
             "Ranges: 95% bootstrap (AUC, EER) or Wilson (rates). 'Device' = SIM/speakerphone recordings.", ""]
    lines += table(by_source, "By source")
    lines += table(by_codec, "By codec (telephone channel simulation)")
    lines += rates(by_source, "At each model's own dev threshold")
    lines += ["### By attack / tool, at each model's own dev threshold", "",
              "| Source | Attack / tool | Label | n | Judged AI v3 | Judged AI v4 |", "|---|---|---|---|---|---|"]
    for src, att, y in sorted({(r["source"], r["attack_id"] or "-", r["y"]) for r in rows}):
        rs = [r for r in rows if (r["source"], r["attack_id"] or "-", r["y"]) == (src, att, y)]
        lines.append(f"| {src} | {att} | {'AI' if y else 'real'} | {len(rs)} | "
                     f"{rv.rate(sum(r['v3'] >= own['v3'] for r in rs), len(rs))} | "
                     f"{rv.rate(sum(r['v4'] >= own['v4'] for r in rs), len(rs))} |")
    lines.append("")
    (OUT / f"compare_v3_v4_{tag}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with open(OUT / f"compare_v3_v4_{tag}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["audio_path", "start_s", "label", "source", "codec", "attack_id", "v3_log_odds", "v4_log_odds"])
        for r in rows:
            w.writerow([r["audio_path"], r.get("start_s", ""), r["label"], r["source"], r["codec"], r["attack_id"],
                        round(r["v3"], 4), round(r["v4"], 4)])
    print("\n".join(lines))


if __name__ == "__main__":
    main()
