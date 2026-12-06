"""
What does a voice received through Agora look like, compared with clean dataset speech?

  python analyze_voip_wav.py data/vs_voip/<file>.wav

Reports level, noise floor, gating (signs of noise suppression), level steadiness (signs of AGC),
bandwidth, and the current model's score per 4 s window (same windows as the backend), next to the
same measurements on 10 clean real dataset clips. Writes <wav>.analysis.md next to the WAV.
"""
import math
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 16000
FRAME = 320          # 20 ms
BANDS = [(0, 300), (300, 1000), (1000, 2000), (2000, 3400), (3400, 4000), (4000, 6000), (6000, 8000)]


def db(x):
    return 20 * math.log10(max(float(x), 1e-9))


def frames(x):
    n = len(x) // FRAME
    return x[:n * FRAME].reshape(n, FRAME)


def level_stats(x):
    f = frames(x)
    rms = np.sqrt((f ** 2).mean(axis=1) + 1e-20)
    fdb = 20 * np.log10(rms + 1e-12)
    speech = fdb > (fdb.max() - 30)                  # within 30 dB of the loudest frame
    floor = np.percentile(fdb, 10)
    # per-second level of speech frames (AGC flattens this)
    per_s = []
    for s in range(0, len(fdb) - 50, 50):
        seg = fdb[s:s + 50][speech[s:s + 50]]
        if len(seg) >= 10:
            per_s.append(np.percentile(seg, 90))
    return {
        "seconds": len(x) / SR,
        "peak dBFS": db(np.abs(x).max()),
        "overall RMS": float(np.sqrt((x ** 2).mean())),
        "overall RMS dBFS": db(np.sqrt((x ** 2).mean())),
        "speech-frame RMS dBFS (median)": float(np.median(fdb[speech])) if speech.any() else float("nan"),
        "noise floor dBFS (10th pct of 20 ms frames)": float(floor),
        "frames below -70 dBFS": float((fdb < -70).mean()),
        "exact digital zero frames": float((np.abs(f).max(axis=1) == 0).mean()),
        "speech share (frames within 30 dB of peak)": float(speech.mean()),
        "speech-to-floor range dB": float(np.median(fdb[speech]) - floor) if speech.any() else float("nan"),
        "per-second speech level spread dB (std)": float(np.std(per_s)) if per_s else float("nan"),
        "clipped samples": float((np.abs(x) > 0.99).mean()),
    }


def spectrum(x):
    """Average power spectrum of the louder frames (512-point, Hann)."""
    n = 512
    hop = 256
    w = np.hanning(n)
    starts = range(0, len(x) - n, hop)
    segs = np.stack([x[s:s + n] * w for s in starts])
    p = np.abs(np.fft.rfft(segs, axis=1)) ** 2
    e = p.sum(axis=1)
    p = p[e > np.percentile(e, 50)]                  # louder half = speech
    return np.fft.rfftfreq(n, 1 / SR), p.mean(axis=0)


def band_report(freqs, p):
    total = p.sum()
    out = {f"{a}-{b} Hz %": 100 * p[(freqs >= a) & (freqs < b)].sum() / total for a, b in BANDS}
    pdb = 10 * np.log10(p + 1e-20)
    peak = pdb[(freqs > 200) & (freqs < 3000)].max()
    above = freqs[pdb > peak - 40]
    out["highest frequency within 40 dB of the speech peak (Hz)"] = float(above.max())
    return out


def window_scores(x):
    sys.path.insert(0, str(Path(__file__).parent))
    from real_vs_ai import _detector
    from spoof_detector import _trim
    core = _detector().core
    x = _trim(x, core.trim_db)
    rows = []
    for s in range(0, max(1, len(x) - core.win + 1), core.hop):
        w = x[s:s + core.win]
        p, lo = core._score_window(w)
        rows.append((s / SR, float(np.sqrt((w ** 2).mean())), lo))
    return rows


def reference_clips(k=10):
    import real_vs_ai as rv
    return [c[4] for c in rv.dataset_clips() if c[2] == "real"][:k]


def main():
    path = Path(sys.argv[1])
    x, sr = sf.read(path, dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    assert sr == SR, f"expected 16 kHz, got {sr}"

    call = level_stats(x)
    call_bands = band_report(*spectrum(x))
    refs = reference_clips()
    ref_levels = [level_stats(r) for r in refs]
    ref_bands = [band_report(*spectrum(r)) for r in refs]

    def med(rows, k):
        return float(np.median([r[k] for r in rows]))

    lines = [f"# Received VoIP audio: {path.name}", "",
             "Reference = 10 clean real dataset clips (40 s each, same as real_vs_ai.py), median.", "",
             "## Level", "", "| Measure | This call | Clean real (median) |", "|---|---|---|"]
    for k, v in call.items():
        lines.append(f"| {k} | {v:.4g} | {med(ref_levels, k):.4g} |")
    lines += ["", "## Spectrum (louder half of the frames)", "", "| Band | This call | Clean real (median) |",
              "|---|---|---|"]
    for k, v in call_bands.items():
        lines.append(f"| {k} | {v:.3g} | {med(ref_bands, k):.3g} |")

    rows = window_scores(x)
    lines += ["", "## Current model, 4 s windows, hop 2 s (after silence trim)", "",
              "| Start s | Window RMS | Log-odds | Speech gate (RMS >= 0.002) |", "|---|---|---|---|"]
    for t, r, lo in rows:
        lines.append(f"| {t:.0f} | {r:.4f} | {lo:+.2f} | {'scored' if r >= 0.002 else 'skipped'} |")
    los = np.array([lo for _, _, lo in rows])
    rms = np.array([r for _, r, _ in rows])
    loud = rms >= np.median(rms)
    lines += ["", f"Windows: {len(rows)}; mean log-odds {los.mean():+.2f}, median {np.median(los):+.2f}; "
              f"louder half {los[loud].mean():+.2f}, quieter half {los[~loud].mean():+.2f}; "
              f"correlation(RMS dB, log-odds) = {np.corrcoef(20 * np.log10(rms + 1e-9), los)[0, 1]:+.2f}", ""]
    out = path.with_suffix(".analysis.md")
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("written:", out)


if __name__ == "__main__":
    main()
