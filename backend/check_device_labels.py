"""
Checks the labels of the phone recordings against the audio that was really played.

Each 2-minute recording is matched with every place in session1.wav by its sound pattern
(not by the beeps and not by the model). The best place must be where the schedule says it is.

  python check_device_labels.py
"""
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import correlate, stft

SR, HOP = 16000, 320
BLOCKS = json.load(open("data/sessions/session1_schedule.json"))["blocks"]


def pattern(x):
    """Loudness over time in 12 bands, each with its slow changes and average removed."""
    f, _, z = stft(x, SR, nperseg=640, noverlap=640 - HOP, boundary=None, padded=False)
    p = np.abs(z) ** 2
    edges = np.geomspace(250, 3400, 13)
    bands = np.stack([np.log(p[(f >= a) & (f < b)].sum(0) + 1e-8) for a, b in zip(edges[:-1], edges[1:])])
    kernel = np.ones(51) / 51
    return bands - np.stack([np.convolve(b, kernel, "same") for b in bands])


def best_match(part, whole):
    """(time in seconds, similarity -1..1, best similarity at any place over 5 s away)."""
    n = part.shape[1]
    num = sum(correlate(w, p, "valid", "fft") for w, p in zip(whole, part))
    energy = np.cumsum(np.r_[0, (whole ** 2).sum(0)])
    score = num / np.sqrt((part ** 2).sum() * (energy[n:] - energy[:-n]) + 1e-9)
    k = int(score.argmax())
    away = np.abs(np.arange(len(score)) - k) > 5 * SR / HOP
    return k * HOP / SR, float(score[k]), float(score[away].max())


def main():
    whole = pattern(sf.read("data/sessions/session1.wav", dtype="float32")[0])
    start = {b["index"]: (b["block_start_s"] + 1.0, b["label"]) for b in BLOCKS}    # 1 s was cut at the edge
    wrong = 0
    print("block | folder | label in schedule | found at minus expected (s) | match | next best")
    for folder in ("real", "fake"):
        for p in sorted(Path("data/device", folder).glob("*.wav")):
            block = int(p.stem[-2:])
            expected, label = start[block]
            t, score, other = best_match(pattern(sf.read(p, dtype="float32")[0]), whole)
            ok = abs(t - expected) < 0.2 and label == folder
            wrong += not ok
            print(f"{block:2d} | {folder} | {label} | {t - expected:+.2f} | {score:.2f} | {other:.2f}{'' if ok else '  CHECK'}")
    print("All labels are correct." if not wrong else f"{wrong} need a closer look.")


if __name__ == "__main__":
    main()
