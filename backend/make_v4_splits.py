"""
Training splits for v4 (VoIP channel), from the v3 splits plus the clips received through Agora.

  train  v3 train rows (dataset audio: Opus / low-level augmentation is applied in training)
         + Agora train clips, each listed --repeat times (training takes a random 4 s piece each time)
  dev    Agora dev clips cut into 4 s windows (choosing the best checkpoint; channel of interest)
  test   Agora test clips cut into 4 s windows (window-level numbers; call-level: evaluate_voip.py)
  test_dataset   the v3 test rows unchanged (does v4 still work on the original data?)

Live human calls (Recording checklist) are not used here; they are kept for the final evaluation.

  python make_v4_splits.py
"""
import argparse
import csv
from collections import Counter
from pathlib import Path

import soundfile as sf

OUT = Path("data/splits_v4")
BATCH = Path("data/voip_batch")
COLUMNS = ["audio_path", "label", "speaker_id", "utterance_id", "codec", "attack_id", "source", "start_s", "end_s"]


def agora_rows(group, repeat=1, windows=False):
    out = []
    for r in csv.DictReader(open(BATCH / "received.csv", encoding="utf-8")):
        if r["valid"] != "yes" or r["group"] != group:
            continue
        path = str((BATCH / r["file"]).resolve())
        base = {"audio_path": path, "label": "bonafide" if r["label"] == "real" else "spoof",
                "speaker_id": r["speaker"] if r["source"] != "FoR" else "FOR", "codec": "agora",
                "attack_id": "bonafide" if r["label"] == "real" else r["tool"], "source": "AgoraVoIP"}
        if windows:
            seconds = sf.info(path).duration
            for k, s in enumerate(range(0, int(seconds) - 3, 4)):
                out.append({**base, "utterance_id": f"{r['clip_id']}@{r['call_id']}#{k}",
                            "start_s": s, "end_s": s + 4})
        else:
            for k in range(repeat):
                out.append({**base, "utterance_id": f"{r['clip_id']}@{r['call_id']}", "start_s": "", "end_s": ""})
    return out


def v3(split):
    return [{**r, "start_s": "", "end_s": ""}
            for r in csv.DictReader(open(f"data/splits_v3/{split}.csv", encoding="utf-8-sig"))]


def write(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    c = Counter((r["source"], r["label"]) for r in rows)
    print(f"{name:13s} {len(rows):6d} rows  {dict(sorted(c.items()))}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=6, help="times each Agora train clip is listed")
    a = ap.parse_args()
    if not (BATCH / "received.csv").exists():
        raise SystemExit("No received clips yet (data/voip_batch/received.csv). Run the batch first.")
    agora_train = agora_rows("train", repeat=a.repeat)
    if not agora_train:
        raise SystemExit("No Agora train clips yet.")
    # no ASVspoof speaker of the Agora dev/test clips may be in train (pool groups follow the v3 split)
    train_spk = {r["speaker_id"] for r in v3("train") + agora_train if r["source"] != "FoR"}
    dev, test = agora_rows("dev", windows=True), agora_rows("test", windows=True)
    leak = {r["speaker_id"] for r in dev + test if r["speaker_id"] != "FOR"} & train_spk
    assert not leak, f"speakers in train and dev/test: {sorted(leak)[:5]}"
    write("train", v3("train") + agora_train)
    write("dev", dev)
    write("test", test)
    write("test_dataset", v3("test"))
    print("speaker check: no ASVspoof speaker of dev/test is in train")


if __name__ == "__main__":
    main()
