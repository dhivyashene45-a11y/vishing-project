"""
Real vs AI voices through the same pipeline as a live VoIP call (clean audio, no call channel).

Real:  ASVspoof 2021 LA bona fide speakers that were NOT used for training (dev/test speakers, no codec),
       FoR real test clips (FoR does not say who is speaking), and the phone-speaker recordings.
AI:    the same kinds of clips from the datasets, plus your 52 TTS clips (data/ai_clips/manifest.csv).
Each clip is about 40 s, made by joining short files (0.25 s gap). Clips played into the phone
sessions that were used for training are left out.

Score of a clip = mean log-odds of the model over 4 s windows (not rounded, so it never sticks at 1.0).
Alerts are simulated with the live rule (6 s buffer, update every 2 s, smoothing, 2 in a row), for any threshold.

  python real_vs_ai.py           (about 15-25 min on CPU)
"""
import csv
import json
import math
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 16000
CLIP_S = 40
OUT = Path("data/ai_clips")
CURRENT_PROB = 0.009727723430842161                 # VoIP threshold in use
CURRENT_LO = math.log(CURRENT_PROB / (1 - CURRENT_PROB))


# ------------------------------------------------------------------ build clips
def name(p):
    return p.replace("\\", "/").split("/")[-1].lower()


def trained_device_clips():
    """Clips that were played into phone recordings which went into training."""
    train_blocks = set()
    for r in csv.DictReader(open("data/splits_v3/train.csv", encoding="utf-8-sig")):
        if r["source"] == "Device":
            train_blocks.add(int(r["speaker_id"].split("block")[1]))
    blocks = json.load(open("data/sessions/session1_schedule.json"))["blocks"]
    return {name(c) for b in blocks if b["index"] in train_blocks for c in b["clips"]}


def join(files, seconds=CLIP_S):
    parts, used, total = [], [], 0
    for f in files:
        try:
            x, sr = sf.read(f, dtype="float32")
        except Exception:                  # a few dataset files are damaged
            used.append(f)
            continue
        assert sr == SR, f
        parts += [x, np.zeros(SR // 4, np.float32)]
        used.append(f)
        total += len(x) + SR // 4
        if total >= seconds * SR:
            return np.concatenate(parts), used
    return None, used


def dataset_clips():
    """[(clip_id, group, label, speaker, audio)]"""
    skip = trained_device_clips()
    split_speakers = defaultdict(set)
    for s in ("train", "dev", "test"):
        for r in csv.DictReader(open(f"data/splits_v3/{s}.csv", encoding="utf-8-sig")):
            if r["source"] == "ASVspoof2021LA":
                split_speakers[s].add(r["speaker_id"])
    unseen = (split_speakers["dev"] | split_speakers["test"]) - split_speakers["train"]
    root = "data/raw/ASVspoof2021_LA_eval/flac"
    by_key = defaultdict(list)
    for line in open("data/raw/keys/LA/CM/trial_metadata.txt"):
        spk, fid, codec, _, attack, label = line.split()[:6]
        if codec == "none" and spk in unseen and fid.lower() + ".flac" not in skip:
            by_key[(spk, label)].append(f"{root}/{fid}.flac")
    clips = []
    for (spk, label), files in sorted(by_key.items()):
        files.sort()
        for k in range(2):                                     # up to 2 clips per speaker, no file shared
            audio, used = join(files)
            if audio is None:
                break
            files = files[len(used):]
            split = "dev" if spk in split_speakers["dev"] else "test"
            clips.append((f"asv_{spk}_{label}_{k}", f"ASVspoof ({split} speakers)",
                          "real" if label == "bonafide" else "ai", spk, audio))
    for sub, label in (("real", "real"), ("fake", "ai")):
        folder = f"data/raw/for_dataset/testing/{sub}"
        files = sorted(f"{folder}/{f}" for f in os.listdir(folder) if f.lower() not in skip)
        k = 0
        while True:
            audio, used = join(files)
            if audio is None:
                break
            files = files[len(used):]
            clips.append((f"for_{sub}_{k:02d}", "FoR (speaker unknown)", label, "unknown", audio))
            k += 1
    return clips


def phone_clips():
    """Phone-speaker recordings of dataset clips (not clean audio), cut into 40 s pieces."""
    train = {int(r["speaker_id"].split("block")[1])
             for r in csv.DictReader(open("data/splits_v3/train.csv", encoding="utf-8-sig"))
             if r["source"] == "Device"}
    clips = []
    for sub, label in (("real", "real"), ("fake", "ai")):
        for p in sorted(Path("data/device", sub).glob("*.wav")):
            x = sf.read(p, dtype="float32")[0]
            block = int(p.stem[-2:])
            for k, i in enumerate(range(0, len(x) - CLIP_S * SR + 1, CLIP_S * SR)):
                group = "Phone speaker (block used in training)" if block in train else "Phone speaker (not trained on)"
                clips.append((f"phone_b{block:02d}_{k}", group, label, f"block{block:02d}", x[i:i + CLIP_S * SR]))
    return clips


def tts_clips():
    out = []
    for r in csv.DictReader(open(OUT / "manifest.csv", encoding="utf-8")):
        x, sr = sf.read(r["file"], dtype="float32")
        x = np.tile(x, 2)[:max(len(x), 30 * SR)]                  # short clips loop, as on the phone
        out.append((Path(r["file"]).stem, f"Your TTS: {r['tool']}", "ai", r["voice"], x))
    return out


# ------------------------------------------------------------------ scoring (same steps as the backend)
_det = None


def _detector():
    global _det
    if _det is None:
        from app.models.wav2vec2_model import get_shared_detector
        _det = get_shared_detector()
    return _det


def mean_log_odds(core, wav):
    """Same as SpoofDetector.analyze_array, but returns the mean log-odds without rounding."""
    from spoof_detector import _repeat_pad, _trim
    wav = _trim(wav, core.trim_db)
    if len(wav) <= core.win:
        windows = [_repeat_pad(wav, core.win)]
    else:
        starts = list(range(0, len(wav) - core.win + 1, core.hop))
        if starts[-1] + core.win < len(wav):
            starts.append(len(wav) - core.win)
        windows = [wav[s:s + core.win] for s in starts]
    return float(np.mean([core._score_window(w)[1] for w in windows])), len(wav) / SR


def score_clip(clip):
    clip_id, group, label, speaker, audio = clip
    core = _detector().core
    whole, _ = mean_log_odds(core, audio)
    # live buffer: last 6 s, from 4 s on, a new result every 2 s; silent buffers are skipped
    updates = []
    for end in range(4 * SR, len(audio) + 1, 2 * SR):
        buf = audio[max(0, end - 6 * SR):end]
        if float(np.sqrt(np.mean(buf ** 2))) < 0.003:
            continue
        lo, speech = mean_log_odds(core, buf)
        updates.append((end / SR, lo, speech >= 2.0))
    return {"clip": clip_id, "group": group, "label": label, "speaker": speaker,
            "seconds": round(len(audio) / SR, 1), "score": whole, "updates": updates}


def alert(updates, threshold_lo, alpha=0.5, needed=2):
    """The live alert rule (StreamingSession) for any threshold: returns time of first alert or None."""
    ema, run = None, 0
    for t, lo, enough in updates:
        margin = lo - threshold_lo
        ema = margin if ema is None else alpha * margin + (1 - alpha) * ema
        run = run + 1 if ema >= 0 and enough else 0
        if run == needed:
            return t
    return None


# ------------------------------------------------------------------ metrics
def roc(y, s):
    order = np.argsort(-s)
    y, s = y[order], s[order]
    tpr = np.r_[0, np.cumsum(y) / y.sum()]
    fpr = np.r_[0, np.cumsum(1 - y) / (1 - y).sum()]
    return fpr, tpr, np.r_[np.inf, s]


def auc(y, s):
    pos, neg = s[y == 1], s[y == 0]
    return float(np.mean([(p > n) + 0.5 * (p == n) for p in pos for n in neg]))


def eer(y, s):
    """Threshold where false alarms = misses; returned as log-odds."""
    best = None
    for t in np.unique(s):
        far, miss = np.mean(s[y == 0] >= t), np.mean(s[y == 1] < t)
        if best is None or abs(far - miss) < best[0]:
            best = (abs(far - miss), (far + miss) / 2, float(t))
    return best[1], best[2]


def wilson(k, n):
    if n == 0:
        return (float("nan"), float("nan"))
    p, z = k / n, 1.96
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def rate(k, n):
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% ({100 * max(lo, 0.0):.0f}-{100 * min(hi, 1.0):.0f}%)" if n else "-"


def prob(lo):
    return 1 / (1 + math.exp(-lo))


# ------------------------------------------------------------------ main
def main():
    print("Building clips ...")
    clips = dataset_clips() + phone_clips() + tts_clips()
    print(f"{len(clips)} clips. Scoring (this takes a while) ...")
    with ProcessPoolExecutor(3) as pool:
        rows = []
        for i, r in enumerate(pool.map(score_clip, clips, chunksize=2), 1):
            rows.append(r)
            if i % 10 == 0:
                print(f"  {i}/{len(clips)}", flush=True)
    clean = [r for r in rows if not r["group"].startswith("Phone")]
    y = np.array([r["label"] == "ai" for r in clean], dtype=int)
    s = np.array([r["score"] for r in clean])
    the_eer, eer_lo = eer(y, s)

    def summary(rs, t_lo):
        real = [r for r in rs if r["label"] == "real"]
        ai = [r for r in rs if r["label"] == "ai"]
        times = [alert(r["updates"], t_lo) for r in ai]
        return {
            "real_clip": rate(sum(r["score"] >= t_lo for r in real), len(real)),
            "ai_clip": rate(sum(r["score"] >= t_lo for r in ai), len(ai)),
            "real_alert": rate(sum(alert(r["updates"], t_lo) is not None for r in real), len(real)),
            "ai_alert": rate(sum(t is not None for t in times), len(ai)),
            "time": f"{np.median([t for t in times if t is not None]):.0f} s" if any(t is not None for t in times) else "-",
        }

    lines = [
        "# Real vs AI voices (clean audio, no call channel)",
        "",
        "Model: wav2vec2-base-asv-ft-v3, FP32 ONNX (the file the backend loads). Same steps as a live VoIP call. "
        "Clip score = mean log-odds over 4 s windows. Ranges in brackets are 95% Wilson intervals.",
        "",
        f"**Clean audio, all real vs all AI clips ({len(clean)} clips):** AUC {auc(y, s):.3f}, EER {100 * the_eer:.1f}% "
        f"at log-odds {eer_lo:.2f} (probability {prob(eer_lo):.4f}). Current VoIP threshold: log-odds {CURRENT_LO:.2f} "
        f"(probability {CURRENT_PROB:.4f}).",
        "",
        "False alarm = a real voice judged AI. Detection = an AI voice judged AI. "
        "'Clip' = one decision on the whole 40 s; 'alert' = the live rule raised an alert during the clip.",
        "",
    ]
    for title, t_lo in (("Current threshold (0.0097)", CURRENT_LO), (f"EER threshold ({prob(eer_lo):.4f})", eer_lo)):
        lines += [f"## {title}", "",
                  "| Group | Real clips: false alarm (clip) | Real: false alarm (alert) | AI clips: detected (clip) | AI: detected (alert) | Median time to alert |",
                  "|---|---|---|---|---|---|"]
        for g in list(dict.fromkeys(r["group"] for r in rows)) + ["All clean audio"]:
            rs = clean if g == "All clean audio" else [r for r in rows if r["group"] == g]
            m = summary(rs, t_lo)
            lines.append(f"| {g} | {m['real_clip']} | {m['real_alert']} | {m['ai_clip']} | {m['ai_alert']} | {m['time']} |")
        lines.append("")
    lines += ["## Score ranges (log-odds)", "", "| Group | Label | Clips | Min | Median | Max |", "|---|---|---|---|---|---|"]
    for g in dict.fromkeys(r["group"] for r in rows):
        for lab in ("real", "ai"):
            v = [r["score"] for r in rows if r["group"] == g and r["label"] == lab]
            if v:
                lines.append(f"| {g} | {lab} | {len(v)} | {min(v):.1f} | {np.median(v):.1f} | {max(v):.1f} |")
    lines += ["", "![Scores](real_vs_ai_scores.png)", ""]
    (OUT / "real_vs_ai_results.md").write_text("\n".join(lines), encoding="utf-8")

    with open(OUT / "real_vs_ai_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["clip", "group", "label", "speaker", "seconds", "mean_log_odds", "probability",
                    "alert_s_at_current", "alert_s_at_eer"])
        for r in rows:
            w.writerow([r["clip"], r["group"], r["label"], r["speaker"], r["seconds"], round(r["score"], 3),
                        f"{prob(r['score']):.6f}", alert(r["updates"], CURRENT_LO), alert(r["updates"], eer_lo)])

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 8))
    bins = np.linspace(min(s.min(), -15), max(s.max(), 15), 60)
    groups = [("Real: datasets", lambda r: r["label"] == "real" and not r["group"].startswith("Phone"), "#1b9e77"),
              ("AI: datasets", lambda r: r["label"] == "ai" and not r["group"].startswith(("Phone", "Your")), "#7570b3"),
              ("AI: your TTS clips", lambda r: r["group"].startswith("Your"), "#d95f02")]
    for lab, pick, color in groups:
        a1.hist([r["score"] for r in rows if pick(r)], bins=bins, alpha=0.6, label=lab, color=color)
    for t, txt, st in ((CURRENT_LO, "current 0.0097", "--"), (eer_lo, f"EER {prob(eer_lo):.4f}", ":")):
        a1.axvline(t, color="black", linestyle=st, label=f"threshold: {txt}")
    a1.set_xlabel("Clip score (mean log-odds, higher = more AI-like)")
    a1.set_ylabel("Clips")
    a1.set_title("Clean audio: do real and AI voices separate?")
    a1.legend(fontsize=8)
    for lab, pick, color in groups:
        a2.hist([prob(r["score"]) for r in rows if pick(r)], bins=np.linspace(0, 1, 41), alpha=0.6, label=lab, color=color)
    a2.set_xlabel("Same scores as a probability (0..1): values near 1.0 all look the same here")
    a2.set_ylabel("Clips")
    a2.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "real_vs_ai_scores.png", dpi=120)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
