"""
spoof_detector.py - backend inference module for main.py.

Uses EXACTLY the same preprocessing as training (silence trim, 16 kHz mono,
zero-mean/unit-variance normalisation, repeat padding) so scores are consistent.

A call recording is split into overlapping windows (default 4 s, hop 2 s).
Each window gets P(spoof); the call-level score is the mean, and the per-window
scores are returned for the forensic report (Module 3).

Usage in main.py:
    from spoof_detector import SpoofDetector
    detector = SpoofDetector("models/spoof_w2v2/onnx/model_int8.onnx",
                             "models/spoof_w2v2/onnx/calibration.json")
    result = detector.analyze_file(path)          # or detector.analyze_array(wav, sr)
"""
import json, math
import numpy as np
import onnxruntime as ort
import soundfile as sf

SR = 16000


def _resample(x, sr):
    if sr == SR:
        return x
    from scipy.signal import resample_poly
    g = math.gcd(sr, SR)
    return resample_poly(x, SR // g, sr // g).astype(np.float32)


def _trim(x, top_db=35.0, frame=400, hop=160):
    return x[slice(*_trim_bounds(x, top_db, frame, hop))]


def _trim_bounds(x, top_db=35.0, frame=400, hop=160):
    """(start, end) of the part of x that _trim keeps."""
    if top_db <= 0 or len(x) < frame:
        return 0, len(x)
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    rms = np.sqrt((x[idx] ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms / (rms.max() + 1e-12) + 1e-12)
    v = np.where(db > -top_db)[0]
    if len(v) == 0:
        return 0, len(x)
    s, e = v[0] * hop, min(len(x), v[-1] * hop + frame)
    return (s, e) if e - s > SR // 4 else (0, len(x))


def _repeat_pad(x, n):
    if len(x) >= n:
        return x[:n]
    return np.tile(x, int(np.ceil(n / max(1, len(x)))))[:n]


def _norm(x):
    return ((x - x.mean()) / np.sqrt(x.var() + 1e-7)).astype(np.float32)


class SpoofDetector:
    def __init__(self, onnx_path, calibration_path, hop_seconds=2.0, min_flagged_ratio=0.5, threads=4,
                 min_speech_seconds=2.0):
        self.cal = json.load(open(calibration_path, encoding="utf-8"))
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(onnx_path, so, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.spoof_index = int(self.cal.get("spoof_index", 1))
        self.threshold = float(self.cal["threshold"])
        self.win = int(float(self.cal.get("window_seconds", 4.0)) * SR)
        self.hop = int(hop_seconds * SR)
        self.trim_db = float(self.cal.get("trim_db", 35.0))
        self.min_flagged_ratio = min_flagged_ratio
        self.min_speech_seconds = min_speech_seconds

    def _score_window(self, w):
        """Returns (P(spoof), log-odds of spoof) for one window."""
        logits = self.sess.run(None, {self.inp: _norm(w)[None, :]})[0][0].astype(np.float64)
        e = np.exp(logits - logits.max())
        p = float((e / e.sum())[self.spoof_index])
        log_odds = float(logits[self.spoof_index] - logits[1 - self.spoof_index])
        return p, log_odds

    REUSE_SAMPLES = 160      # one trim frame hop (10 ms): the same call audio for the model

    def analyze_array(self, wav, sr, threshold=None, min_window_rms=0.0, cache=None, offset=None):
        """threshold: raw P(spoof) boundary; None = the one in calibration.json.
        cache, offset: used by a live session (offset = position of wav[0] in the call, in samples).
        A window that covers the same call audio as the newest window of the previous update (start
        within one 10 ms trim frame) reuses that score instead of running the model again. The cache
        then holds this update's newest window."""
        thr = self.threshold if threshold is None else float(threshold)
        wav = np.asarray(wav, dtype=np.float32)
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        wav = _resample(wav, sr)
        t0, t1 = _trim_bounds(wav, self.trim_db)
        wav = wav[t0:t1]
        duration = len(wav) / SR
        if len(wav) <= self.win:
            windows = [(0.0, _repeat_pad(wav, self.win))]
        else:
            starts = list(range(0, len(wav) - self.win + 1, self.hop))
            if starts[-1] + self.win < len(wav):
                starts.append(len(wav) - self.win)
            windows = [(s / SR, wav[s:s + self.win]) for s in starts]

        # Speech gate: each window is scaled to the same loudness before scoring, so a
        # near-silent window turns into plain noise, which the model calls "spoof".
        rms = [float(np.sqrt(np.mean(w ** 2))) for _, w in windows]
        quiet = sum(r < min_window_rms for r in rms)
        kept = [(t, w) for (t, w), r in zip(windows, rms) if r >= min_window_rms]
        if not kept:
            return {"is_spoof": False, "risk_score": 0.0, "confidence": "low", "spoof_probability": 0.0,
                    "threshold": round(thr, 4), "flagged_window_ratio": 0.0, "num_windows": 0,
                    "quiet_windows": quiet, "speech_seconds_analyzed": 0.0, "sufficient_audio": False,
                    "raw_log_odds": None, "window_scores": []}
        rms = [r for r in rms if r >= min_window_rms]
        windows = kept
        if cache is None or offset is None or len(wav) <= self.win:
            out = [self._score_window(w) for _, w in windows]
            reuse = [False] * len(windows)
            cached = 0
        else:
            starts = [int(offset + t0 + round(t * SR)) for t, _ in windows]
            prev = cache.get("start")
            reuse = [bool(prev is not None and abs(a - prev) <= self.REUSE_SAMPLES) for a in starts]
            out = [cache["score"] if r else self._score_window(w) for r, (_, w) in zip(reuse, windows)]
            cached = int(sum(reuse))
            cache.clear()
            cache.update(start=starts[-1], score=out[-1])
        scores = [p for p, _ in out]
        # Calibrated risk: log-odds shifted so the dev-calibrated threshold maps to 0.5.
        # Works on the log-odds scale, so a tiny threshold (e.g. 0.0118) still gives a readable 0-1 score.
        thr_lo = math.log(thr / (1 - thr))
        margins = [lo - thr_lo for _, lo in out]
        mean_margin = float(np.mean(margins))
        risk = 1.0 / (1.0 + math.exp(-mean_margin))
        flagged = [m >= 0 for m in margins]
        ratio = float(np.mean(flagged))
        is_spoof = mean_margin >= 0 and ratio >= self.min_flagged_ratio
        am = abs(mean_margin)
        return {
            "is_spoof": bool(is_spoof),
            "risk_score": round(risk, 4),                 # 0-1, 0.5 = decision boundary; show this to users
            "confidence": "high" if am >= 2.0 else "medium" if am >= 1.0 else "low",
            "spoof_probability": round(float(np.mean(scores)), 4),   # raw model output (overconfident)
            "threshold": round(thr, 4),
            "flagged_window_ratio": round(ratio, 3),
            "num_windows": len(scores),
            "cached_windows": cached,                     # windows reused from the previous update
            "quiet_windows": quiet,
            "raw_log_odds": round(float(np.mean([lo for _, lo in out])), 4),   # before calibration
            "speech_seconds_analyzed": round(duration, 2),
            "sufficient_audio": duration >= self.min_speech_seconds,
            "window_scores": [{"start_s": round(t, 2), "spoof_probability": round(p, 6),
                               "log_odds": round(lo, 3), "rms": round(r, 5),
                               "risk_score": round(1.0 / (1.0 + math.exp(-m)), 4),
                               # True: score taken from the previous update's newest window (same audio,
                               # start within 10 ms), not computed again for this exact window
                               "reused": bool(u)}
                              for (t, _), p, (_, lo), m, r, u in zip(windows, scores, out, margins, rms, reuse)],
        }

    def analyze_file(self, path):
        wav, sr = sf.read(path, dtype="float32", always_2d=False)
        return self.analyze_array(wav, sr)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--calibration", required=True)
    ap.add_argument("audio", nargs="+")
    a = ap.parse_args()
    det = SpoofDetector(a.onnx, a.calibration)
    for p in a.audio:
        r = det.analyze_file(p)
        r.pop("window_scores")
        print(p, json.dumps(r))