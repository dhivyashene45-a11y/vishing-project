"""
Builds the clip pool for automated VoIP data collection (Simulated caller, batch mode).

Each pool clip is about 40 s of ONE speaker or ONE AI tool, joined from dataset files, with a known label.
Phone A plays them into in-app calls; phone B saves each clip as it was received through Agora.

Groups (no speaker and no TTS tool in two groups):
  train  ASVspoof 2021 LA speakers of the v3 train split, FoR "training" folder, gTTS clips
  dev    ASVspoof speakers of the v3 dev split, FoR "validation" folder, Windows SAPI + unknown TTS clips
  test   ASVspoof speakers of the v3 test split, FoR "testing" folder, edge-tts clips (test only)
FoR does not name its speakers, so FoR folders may share speakers (stated as a limitation).
For each source the number of real and AI clips is the same, so the source cannot give away the label.
ASVspoof AI clips use one attack system per clip, spread over the attacks.

Every clip is scaled to the same speech level (RMS -23 dBFS, peak at most -1 dBFS), real and AI alike.

  python voip_batch_pool.py            (writes data/voip_batch/pool/, about 1 GB, 5-10 min)
  python voip_batch_pool.py --check    (only counts, writes nothing)
"""
import argparse
import csv
import hashlib
import os
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

import real_vs_ai as rv

SR = 16000
CLIP_S = 40
GAP_S = 2.0                                     # silence between clips in a call
ROOT = Path("data/voip_batch/pool")
TARGET_RMS = 10 ** (-23 / 20)
PEAK = 10 ** (-1 / 20)
FOR_FOLDER = {"train": "training", "dev": "validation", "test": "testing"}
# own TTS tools (data/ai_clips/manifest.csv) -> group
TTS_GROUP = {"gTTS (Google Translate TTS)": "train",
             "Windows SAPI (System.Speech)": "dev", "unknown TTS (Claude-generated)": "dev",
             "edge-tts (Microsoft neural)": "test"}
FOR_REAL = {"train": 250, "dev": 40, "test": 40}  # FoR clips per class (test: the folder has about 25)
COLUMNS = ["clip_id", "group", "label", "source", "speaker", "tool", "seconds", "files_used", "file", "sha256"]


def level(x):
    """Same speech level for every clip."""
    rms = float(np.sqrt(np.mean(x ** 2))) + 1e-9
    y = x * (TARGET_RMS / rms)
    peak = float(np.abs(y).max())
    return (y * (PEAK / peak) if peak > PEAK else y).astype(np.float32)


def splits():
    """ASVspoof speakers of each v3 split (train speakers used in training stay in train)."""
    spk = defaultdict(set)
    for s in ("train", "dev", "test"):
        for r in csv.DictReader(open(f"data/splits_v3/{s}.csv", encoding="utf-8-sig")):
            if r["source"] == "ASVspoof2021LA":
                spk[s].add(r["speaker_id"])
    spk["dev"] -= spk["train"]
    spk["test"] -= spk["train"] | spk["dev"]
    return spk


def asvspoof(spk_by_group, skip):
    """{group: {"real": [(speaker, tool, files)], "ai": [...]}} - clean (codec 'none') files only."""
    root = "data/raw/ASVspoof2021_LA_eval/flac"
    group_of = {s: g for g, ss in spk_by_group.items() for s in ss}
    files = defaultdict(list)                                   # (spk, attack) -> files
    for line in open("data/raw/keys/LA/CM/trial_metadata.txt"):
        spk, fid, codec, _, attack, label = line.split()[:6]
        if codec == "none" and spk in group_of and fid.lower() + ".flac" not in skip:
            files[(spk, attack if label == "spoof" else "bonafide")].append(f"{root}/{fid}.flac")
    out = defaultdict(lambda: {"real": [], "ai": []})
    for (spk, attack), fs in sorted(files.items()):
        fs.sort()
        out[group_of[spk]]["real" if attack == "bonafide" else "ai"].append((spk, attack, fs))
    return out


_dur = {}


def seconds_of(files):
    total = 0.0
    for f in files:
        if f not in _dur:
            try:            # a full read: about a third of the clean ASVspoof files fail to decode
                _dur[f] = len(sf.read(f, dtype="float32")[0]) / SR + 0.25   # join() adds 0.25 s per file
            except Exception:
                _dur[f] = 0.0
        total += _dur[f]
    return total


def split_seconds(files, k):
    """Up to k lists of consecutive files, each at least CLIP_S + 1 s long."""
    out, cur = [], []
    for f in files:
        if seconds_of([f]) == 0:
            continue
        cur.append(f)
        if seconds_of(cur) >= CLIP_S + 1:
            out.append(cur)
            cur = []
            if len(out) == k:
                break
    return out


def build(check):
    rng = random.Random(4)
    skip = rv.trained_device_clips()          # clips played into phone sessions used in training
    plan = []                                 # (clip_id, group, label, source, speaker, tool, files or array)
    asv = asvspoof(splits(), skip)
    for group in ("train", "dev", "test"):
        # ASVspoof real: up to 2 clips per speaker (no file shared); AI: the same number per speaker,
        # one attack per clip, from attacks with enough audio
        real = []
        for spk, _, fs in asv[group]["real"]:
            for part in split_seconds(fs, 2):
                real.append((spk, part))
        ai_by_spk = defaultdict(list)
        for spk, attack, fs in asv[group]["ai"]:
            ai_by_spk[spk].append((attack, fs))
        ai = []
        for spk, real_count in Counter(s for s, _ in real).items():
            attacks = ai_by_spk[spk][:]
            rng.shuffle(attacks)
            for attack, fs in attacks:
                if len([a for a in ai if a[0] == spk]) == real_count:
                    break
                part = split_seconds(fs, 1)
                if part:
                    ai.append((spk, attack, part[0]))
        nth = Counter()
        for spk, fs in real:
            nth[spk] += 1
            plan.append((f"{group}_asv_real_{spk}_{nth[spk] - 1}", group, "real", "ASVspoof2021LA", spk, "bonafide", fs))
        for spk, attack, fs in ai:
            plan.append((f"{group}_asv_ai_{spk}_{attack}", group, "ai", "ASVspoof2021LA", spk, attack, fs))
        # FoR: the same number of real and fake clips
        per = 21                             # 2 s files -> about 40 s
        lists = {}
        for sub in ("real", "fake"):
            folder = f"data/raw/for_dataset/{FOR_FOLDER[group]}/{sub}"
            fs = sorted(f"{folder}/{f}" for f in os.listdir(folder) if f.lower() not in skip)
            rng.shuffle(fs)
            lists[sub] = fs
        n_for = min(FOR_REAL[group], *(len(v) // per for v in lists.values()))
        for sub, label in (("real", "real"), ("fake", "ai")):
            fs = lists[sub]
            for k in range(n_for):
                part = fs[k * per:(k + 1) * per]
                plan.append((f"{group}_for_{sub}_{k:03d}", group, label, "FoR", "unknown",
                             "bonafide" if label == "real" else "FoR fake", part))
    # own TTS clips (AI only)
    for r in csv.DictReader(open("data/ai_clips/manifest.csv", encoding="utf-8")):
        group = TTS_GROUP.get(r["tool"])
        if group:
            plan.append((f"{group}_tts_{Path(r['file']).stem}", group, "ai", "own TTS", r["voice"], r["tool"],
                         [r["file"]]))

    counts = Counter((p[1], p[2]) for p in plan)
    for g in ("train", "dev", "test"):
        n = counts[(g, "real")] + counts[(g, "ai")]
        print(f"{g:5s}: real {counts[(g, 'real')]:3d}, AI {counts[(g, 'ai')]:3d}  "
              f"-> about {n * (CLIP_S + GAP_S) / 3600:.1f} h of calls")
    by_tool = Counter((p[1], p[5]) for p in plan if p[2] == "ai")
    print("AI tools per group:", dict(sorted(by_tool.items())))
    if check:
        return

    rows = []
    ROOT.mkdir(parents=True, exist_ok=True)
    for i, (clip_id, group, label, source, speaker, tool, fs) in enumerate(plan):
        if source == "own TTS":
            x = sf.read(fs[0], dtype="float32")[0]
            used = 1
            x = np.tile(x, int(np.ceil(CLIP_S * SR / len(x))))[:max(len(x), CLIP_S * SR)]
        else:
            x, used_files = rv.join(fs)
            if x is None:
                print("  not enough audio, left out:", clip_id)
                continue
            used = len(used_files)
        x = level(x[:int((CLIP_S + 2) * SR)])
        path = ROOT / group / f"{clip_id}.wav"
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(path, x, SR, subtype="PCM_16")
        rows.append({"clip_id": clip_id, "group": group, "label": label, "source": source, "speaker": speaker,
                     "tool": tool, "seconds": round(len(x) / SR, 2), "files_used": used,
                     "file": path.relative_to(ROOT).as_posix(),
                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        if i % 50 == 0:
            print(f"  {i}/{len(plan)}")
    with open(ROOT / "pool.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    check_separation(rows)
    print(f"written: {ROOT / 'pool.csv'} ({len(rows)} clips)")


def check_separation(rows):
    """No ASVspoof speaker and no TTS tool may appear in two groups."""
    seen = defaultdict(set)
    for r in rows:
        if r["source"] == "ASVspoof2021LA":
            seen[("speaker", r["speaker"])].add(r["group"])
        if r["source"] == "own TTS":
            seen[("tool", r["tool"])].add(r["group"])
    bad = {k: v for k, v in seen.items() if len(v) > 1}
    assert not bad, f"in more than one group: {bad}"
    assert all(r["group"] == "test" for r in rows if r["tool"].startswith("edge-tts")), "edge-tts must be test only"
    print("separation check: no speaker or TTS tool in two groups; edge-tts in test only")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    build(ap.parse_args().check)
