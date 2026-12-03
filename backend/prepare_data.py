"""
prepare_data.py - Step 1: build clean, balanced, SPEAKER-DISJOINT train/dev/test splits
from an ASVspoof protocol file and its audio folder.

Why speaker-disjoint: if the same speaker appears in train and test, the model can
memorise voices instead of learning spoofing artefacts, which inflates results.

Supports:
  * ASVspoof 2021 LA/DF keys  (trial_metadata.txt / ASVspoof2021.LA.cm.eval.trl.txt)
      speaker  file_id  codec  transmission  attack  label  trim  phase
  * ASVspoof 2019 LA          (ASVspoof2019.LA.cm.train.trn.txt etc.)
      speaker  file_id  -  attack  label

Every file is fully decoded once; unreadable/corrupt files are skipped and reported.

Usage (one line, from backend folder):
  python prepare_data.py --protocol "data\\raw\\ASVspoof2021_LA_eval\\ASVspoof2021.LA.cm.eval.trl.txt" --audio-dir "data\\raw\\ASVspoof2021_LA_eval\\flac" --out-dir data\\splits --per-class 3000
"""
import argparse, csv, os, random, sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import soundfile as sf


def parse_protocol(path):
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            p = line.split()
            if len(p) < 2:
                continue
            label = next((x for x in p if x in ("bonafide", "spoof")), None)
            if label is None:
                continue
            if len(p) >= 8:   # 2021 format
                spk, fid, codec, attack = p[0], p[1], p[2], p[4]
            else:             # 2019 format
                spk, fid, codec, attack = p[0], p[1], "none", p[3] if len(p) > 3 else "-"
            items.append({"speaker_id": spk, "utterance_id": fid, "codec": codec,
                          "attack_id": attack, "label": label})
    return items


def find_audio(audio_dir, fid):
    for ext in (".flac", ".wav"):
        c = os.path.join(audio_dir, fid + ext)
        if os.path.exists(c):
            return os.path.abspath(c)
    return None


def decodes(path):
    try:
        x, sr = sf.read(path, dtype="float32")
        return len(x) > sr * 0.5  # at least 0.5 s of audio
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocol", required=True)
    ap.add_argument("--audio-dir", required=True)
    ap.add_argument("--out-dir", default="data/splits")
    ap.add_argument("--per-class", type=int, default=3000, help="clips per class in total (0 = all available)")
    ap.add_argument("--split", default="0.70,0.15,0.15", help="train,dev,test speaker fractions")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    random.seed(a.seed)
    items = parse_protocol(a.protocol)
    print(f"Protocol entries: {len(items)}  {dict(Counter(i['label'] for i in items))}")

    for it in items:
        it["audio_path"] = find_audio(a.audio_dir, it["utterance_id"])
    on_disk = [it for it in items if it["audio_path"]]
    print(f"Audio files present on disk: {len(on_disk)} (missing: {len(items) - len(on_disk)})")
    if not on_disk:
        sys.exit("No audio found - check --audio-dir.")

    # Decode-check in shuffled order, stopping once each class has enough clean clips.
    random.shuffle(on_disk)
    target = a.per_class if a.per_class > 0 else 10**12
    kept, bad = {"bonafide": [], "spoof": []}, 0
    with ThreadPoolExecutor(a.workers) as ex:
        chunk = 512
        for start in range(0, len(on_disk), chunk):
            batch = [it for it in on_disk[start:start + chunk] if len(kept[it["label"]]) < target]
            if not batch:
                if all(len(v) >= target for v in kept.values()):
                    break
                continue
            for it, ok in zip(batch, ex.map(lambda i: decodes(i["audio_path"]), batch)):
                if ok and len(kept[it["label"]]) < target:
                    kept[it["label"]].append(it)
                elif not ok:
                    bad += 1
            print(f"  checked {min(start + chunk, len(on_disk))}/{len(on_disk)} | "
                  f"clean bonafide={len(kept['bonafide'])} spoof={len(kept['spoof'])} | corrupt={bad}")
            if all(len(v) >= target for v in kept.values()):
                break

    n = min(len(kept["bonafide"]), len(kept["spoof"]))
    clips = kept["bonafide"][:n] + kept["spoof"][:n]
    print(f"\nBalanced clean set: {n} bonafide + {n} spoof = {2 * n} clips (corrupt skipped: {bad})")

    # Speaker-disjoint split
    fr = [float(x) for x in a.split.split(",")]
    by_spk = defaultdict(list)
    for c in clips:
        by_spk[c["speaker_id"]].append(c)
    spks = sorted(by_spk)
    random.shuffle(spks)
    n1 = int(len(spks) * fr[0]); n2 = n1 + int(len(spks) * fr[1])
    groups = {"train": spks[:n1], "dev": spks[n1:n2], "test": spks[n2:]}

    os.makedirs(a.out_dir, exist_ok=True)
    cols = ["audio_path", "label", "speaker_id", "utterance_id", "codec", "attack_id"]
    for name, sp in groups.items():
        rows = [c for s in sp for c in by_spk[s]]
        random.shuffle(rows)
        out = os.path.join(a.out_dir, f"{name}.csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader(); w.writerows(rows)
        lc = Counter(r["label"] for r in rows)
        cc = Counter(r["codec"] for r in rows)
        print(f"{name:5s}: {len(rows):5d} clips | speakers={len(sp)} | {dict(lc)} | codecs={dict(cc)} -> {out}")

    print("\nNext: python train_spoof_detector.py --train-csv data\\splits\\train.csv --dev-csv data\\splits\\dev.csv --test-csv data\\splits\\test.csv")


if __name__ == "__main__":
    main()