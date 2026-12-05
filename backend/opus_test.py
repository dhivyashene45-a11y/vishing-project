"""
Does the Opus codec alone push real voices towards "AI"?

The same clean dataset clips as real_vs_ai.py (real and AI, 40 s each) are encoded with Opus
(libsndfile, 16 kHz) at about 32, 24 and 16 kbps, decoded, and scored with the current model.
This copies the codec only, not Agora's echo/noise/gain processing or network loss.

  python opus_test.py          (about 10-15 min on CPU)
"""
import io
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

import real_vs_ai as rv

OUT = Path("data/ai_clips")
# libsndfile has no bitrate setting; these levels gave about 32 / 24 / 16 kbps on speech here.
LEVELS = {"clean (no codec)": None, "Opus ~32 kbps": 0.90, "Opus ~24 kbps": 0.93, "Opus ~16 kbps": 0.96}
EER_LO = 5.27            # EER threshold found on clean audio (real_vs_ai_results.md)


def opus(audio, level):
    buf = io.BytesIO()
    sf.write(buf, audio, 16000, format="OGG", subtype="OPUS", compression_level=level)
    kbps = len(buf.getvalue()) * 8 / (len(audio) / 16000) / 1000
    buf.seek(0)
    back, sr = sf.read(buf, dtype="float32")
    assert sr == 16000
    return back[:len(audio)], kbps


def score(job):
    clip_id, group, label, condition, audio = job
    kbps = None
    if LEVELS[condition] is not None:
        audio, kbps = opus(audio, LEVELS[condition])
    lo, _ = rv.mean_log_odds(rv._detector().core, audio)
    return {"clip": clip_id, "group": group, "label": label, "condition": condition, "kbps": kbps, "score": lo}


def main():
    clips = rv.dataset_clips()
    jobs = [(c[0], c[1], c[2], cond, c[4]) for c in clips for cond in LEVELS]
    print(f"{len(clips)} clips x {len(LEVELS)} conditions")
    with ProcessPoolExecutor(3) as pool:
        rows = list(pool.map(score, jobs, chunksize=4))

    lines = ["# Opus codec test (dataset clips, 40 s, current model)", "",
             "Real = ASVspoof bona fide speakers not used in training + FoR real test clips. "
             "AI = ASVspoof and FoR AI clips from the same groups. Codec only: no Agora processing, no packet loss.",
             "False alarm = real clip judged AI. Ranges are 95% Wilson intervals.", "",
             "| Condition | Bitrate | Real: median score | Real: highest | AI: lowest | AUC | "
             f"False alarm at 0.0097 | False alarm at {rv.prob(EER_LO):.4f} | AI detected at {rv.prob(EER_LO):.4f} |",
             "|---|---|---|---|---|---|---|---|---|"]
    for cond in LEVELS:
        rs = [r for r in rows if r["condition"] == cond]
        real = np.array([r["score"] for r in rs if r["label"] == "real"])
        ai = np.array([r["score"] for r in rs if r["label"] == "ai"])
        y = np.r_[np.zeros(len(real)), np.ones(len(ai))].astype(int)
        kb = [r["kbps"] for r in rs if r["kbps"]]
        lines.append(
            f"| {cond} | {f'{np.mean(kb):.0f} kbps' if kb else '-'} | {np.median(real):.1f} | {real.max():.1f} | "
            f"{ai.min():.1f} | {rv.auc(y, np.r_[real, ai]):.3f} | "
            f"{rv.rate(int((real >= rv.CURRENT_LO).sum()), len(real))} | "
            f"{rv.rate(int((real >= EER_LO).sum()), len(real))} | {rv.rate(int((ai >= EER_LO).sum()), len(ai))} |")
    lines += ["", "Scores are mean log-odds (higher = more AI-like). 0.0097 = log-odds "
              f"{rv.CURRENT_LO:.2f}; {rv.prob(EER_LO):.4f} = log-odds {EER_LO:.2f}.", ""]
    (OUT / "opus_test_results.md").write_text("\n".join(lines), encoding="utf-8")
    import csv
    with open(OUT / "opus_test_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["clip", "group", "label", "condition", "kbps", "score"])
        w.writeheader()
        w.writerows(rows)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
