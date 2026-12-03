"""
check_recordings.py - list every pulled call recording with its length and loudness,
so you can see which ones are usable (not silent, long enough).

Usage (from backend folder):
  python check_recordings.py data\\device_raw\\vs_recordings
"""
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "data/device_raw/vs_recordings")
files = sorted(folder.glob("*.wav"))
if not files:
    sys.exit(f"No .wav files in {folder}")

print(f"{'file':45s} {'seconds':>8s} {'loudness':>9s}  verdict")
for f in files:
    x, sr = sf.read(str(f), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    sec = len(x) / sr
    rms = float(np.sqrt((x ** 2).mean())) if len(x) else 0.0
    if rms < 0.003:
        verdict = "SILENT - do not use"
    elif sec < 20:
        verdict = "short - usable but weak"
    else:
        verdict = "OK"
    print(f"{f.name:45s} {sec:8.1f} {rms:9.4f}  {verdict}")