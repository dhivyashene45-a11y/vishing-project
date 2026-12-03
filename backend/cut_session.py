"""
cut_session.py - automatically cut and label a recorded collection call.

Finds the beep markers in the phone recording, aligns them with the schedule from
make_session_audio.py, cuts out every real/fake block and saves each block as one
"call" file in data/device/real or data/device/fake (ready for prepare_device_data.py).

Usage (from backend folder):
  python cut_session.py --recording data\\device_raw\\vs_recordings\\session_XXXX.pcm --schedule data\\sessions\\session1_schedule.json
(.pcm = raw 16 kHz 16-bit mono from the app's collection mode; .wav also accepted)
"""
import argparse, json
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 16000


def load_recording(path):
    p = Path(path)
    if p.suffix.lower() == ".pcm":
        x = np.fromfile(p, dtype="<i2").astype(np.float32) / 32768.0
        return x
    x, sr = sf.read(str(p), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        raise SystemExit(f"Expected 16 kHz audio, got {sr}")
    return x


def find_markers(x, hz=1000, frame=512, hop=160):
    """Times (s) where a 3-pip 1 kHz marker starts."""
    n = 1 + (len(x) - frame) // hop
    if n <= 0:
        return []
    win = np.hanning(frame)
    freqs = np.fft.rfftfreq(frame, 1 / SR)
    band = (freqs > hz - 60) & (freqs < hz + 60)
    tone = np.zeros(n, bool)
    for i in range(n):
        seg = x[i * hop: i * hop + frame] * win
        spec = np.abs(np.fft.rfft(seg)) ** 2
        tot = spec.sum() + 1e-12
        tone[i] = spec[band].sum() / tot > 0.5 and np.sqrt((seg ** 2).mean()) > 0.001
    # runs of tonal frames >= 0.12 s = one pip
    pips, i = [], 0
    while i < n:
        if tone[i]:
            j = i
            while j < n and tone[j]:
                j += 1
            if (j - i) * hop / SR >= 0.12:
                pips.append(i * hop / SR)
            i = j
        else:
            i += 1
    # group pips that are within 1.5 s -> one marker (needs >= 2 pips)
    markers, k = [], 0
    while k < len(pips):
        grp = [pips[k]]
        while k + 1 < len(pips) and pips[k + 1] - grp[0] < 1.5:
            k += 1; grp.append(pips[k])
        if len(grp) >= 2:
            markers.append(grp[0])
        k += 1
    return markers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recording", required=True)
    ap.add_argument("--schedule", required=True)
    ap.add_argument("--out-dir", default="data/device")
    ap.add_argument("--edge", type=float, default=1.0, help="seconds trimmed at each block edge")
    ap.add_argument("--min-rms", type=float, default=0.003)
    a = ap.parse_args()

    x = load_recording(a.recording)
    sched = json.load(open(a.schedule))
    blocks = sched["blocks"]
    print(f"Recording: {len(x) / SR / 60:.1f} min | schedule: {len(blocks)} blocks")

    markers = find_markers(x)
    print(f"Beep markers found: {len(markers)} (expected {len(blocks)})")

    # Anchor: choose the time offset that makes the MOST detected beeps line up with the
    # schedule (robust when early beeps were missed, e.g. speaker switched on late).
    if markers:
        # Every block has a slightly different length, so only the TRUE offset makes all
        # detected beeps line up tightly (tolerance 0.4 s). Score = matches, then smallest error.
        best = None
        for m in markers:
            for b in blocks:
                cand = m - b["marker_start_s"]
                errs = []
                for mm in markers:
                    d = min(abs(mm - (bb["marker_start_s"] + cand)) for bb in blocks)
                    if d < 0.4:
                        errs.append(d)
                key = (len(errs), -sum(errs))
                if best is None or key > best[0]:
                    best = (key, cand)
        assert best is not None  # markers is non-empty, so best is always set
        offset = best[1]
        n_match = best[0][0]
        print(f"Alignment: {n_match} of {len(markers)} beeps match the schedule (offset {offset:.2f} s)")
        if n_match < max(2, len(markers) // 2):
            raise SystemExit("Alignment is not reliable - labels could be wrong, so nothing was saved. "
                             "Send this output to Claude.")
    else:
        fr = 160
        env = np.sqrt(np.convolve(x ** 2, np.ones(fr) / fr, "same"))
        loud = np.where(env > 0.01)[0]
        if len(loud) == 0:
            raise SystemExit("Recording is silent - nothing to cut. Was the accessibility service ON?")
        offset = loud[0] / SR - blocks[0]["marker_start_s"]
        print("WARNING: no beeps found, aligning on the first loud sound instead.")

    rec_name = Path(a.recording).stem
    saved = {"real": 0, "fake": 0}
    for b in blocks:
        expected = b["marker_start_s"] + offset
        near = [m for m in markers if abs(m - expected) < 0.4]
        m0 = min(near, key=lambda m: abs(m - expected)) if near else expected
        start = m0 + (b["block_start_s"] - b["marker_start_s"]) + a.edge
        end = start + b["block_seconds"] - 2 * a.edge
        s, e = int(start * SR), int(end * SR)
        if s >= len(x):
            print(f"  block {b['index']:2d} {b['label']:4s}: beyond end of recording (call ended early) - skipped")
            continue
        seg = x[max(0, s):min(len(x), e)]
        rms = float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0
        status = "aligned" if near else "estimated"
        if len(seg) < 20 * SR or rms < a.min_rms:
            print(f"  block {b['index']:2d} {b['label']:4s}: {len(seg) / SR:5.1f}s rms={rms:.4f} - too short/silent, skipped")
            continue
        out = Path(a.out_dir, b["label"]); out.mkdir(parents=True, exist_ok=True)
        f = out / f"{rec_name}_block{b['index']:02d}.wav"
        sf.write(str(f), seg, SR, subtype="PCM_16")
        saved[b["label"]] += 1
        print(f"  block {b['index']:2d} {b['label']:4s}: {len(seg) / SR:5.1f}s rms={rms:.4f} ({status}) -> {f}")

    print(f"\nSaved {saved['real']} real and {saved['fake']} fake blocks into {a.out_dir}\\real and \\fake")
    print(f"Totals now: real={len(list(Path(a.out_dir, 'real').glob('*.wav')))}, "
          f"fake={len(list(Path(a.out_dir, 'fake').glob('*.wav')))}")


if __name__ == "__main__":
    main()