"""
app/models/wav2vec2_model.py - backend-facing voice spoof detector (v2).

Wraps spoof_detector.SpoofDetector (the trained + calibrated ONNX model) behind the
SAME class name and methods the rest of the backend already uses:

    VoiceSpoofDetector().predict(path)                 -> dict
    VoiceSpoofDetector().predict_from_array(wav, sr)   -> dict

Key semantics (v2):
  * "spoof_probability" is now the CALIBRATED risk score (0-1, 0.5 = decision boundary
    calibrated on the dev set). Existing code comparing it with 0.5 / 0.75 keeps working.
    The raw, overconfident model output is in "raw_spoof_probability".
  * threshold / spoof_index are read from calibration.json; values passed by old callers
    are ignored (with a warning) so a stale hard-coded threshold can never be used again.
  * One shared model instance per process: use get_shared_detector().
  * StreamingSession buffers short real-time chunks into >= 4 s windows (the model was
    trained on 4 s windows) and smooths the score over time before raising an alert.
"""
from __future__ import annotations

import logging
import math
import sys
import threading
import time
from pathlib import Path

import numpy as np
import soundfile as sf

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from spoof_detector import SR, SpoofDetector, _resample  # noqa: E402

logger = logging.getLogger("vishing.detector")

MODEL_DIR = BACKEND_DIR / "models" / "spoof_w2v2" / "onnx"
DEFAULT_ONNX = MODEL_DIR / "model_fp32.onnx"
DEFAULT_CALIBRATION = MODEL_DIR / "calibration.json"
MODEL_VERSION = "wav2vec2-base-asv-ft-v3"


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x)) if x > -500 else 0.0


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def load_audio_file(path: str | Path) -> tuple[np.ndarray, int]:
    """soundfile first (wav/flac/ogg); librosa fallback for formats like mp3/m4a."""
    try:
        wav, sr = sf.read(str(path), dtype="float32", always_2d=False)
    except Exception as first_err:
        try:
            import librosa  # fallback only; m4a/aac additionally need ffmpeg installed
            wav, sr = librosa.load(str(path), sr=None, mono=True)
        except Exception as second_err:
            raise ValueError(f"Unsupported or corrupt audio ({first_err}; fallback: {second_err}). "
                             "Send WAV/FLAC 16-bit PCM, or install ffmpeg for m4a/mp3.") from second_err
    wav = np.asarray(wav, dtype=np.float32)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if wav.size == 0:
        raise ValueError("Audio file contains no samples.")
    return wav, int(sr)


class VoiceSpoofDetector:
    def __init__(
        self,
        model_path: str | Path | None = None,
        calibration_path: str | Path | None = None,
        model_filename: str | None = None,
        hop_seconds: float = 2.0,
        min_flagged_ratio: float = 0.5,
        threads: int = 4,
        threshold: float | None = None,     # legacy, ignored
        spoof_index: int | None = None,     # legacy, ignored
        **_legacy_kwargs,
    ):
        if threshold is not None or spoof_index is not None:
            logger.warning("threshold/spoof_index arguments are ignored; using calibration.json")
        if model_path:
            onnx = Path(model_path)
        elif model_filename and (MODEL_DIR / model_filename).exists():
            onnx = MODEL_DIR / model_filename
        else:
            onnx = DEFAULT_ONNX
        cal = Path(calibration_path) if calibration_path else onnx.parent / "calibration.json"
        if not onnx.exists():
            raise FileNotFoundError(f"ONNX model not found: {onnx}. Run export_onnx.py first.")
        if not cal.exists():
            raise FileNotFoundError(f"Calibration file not found: {cal}")

        self.model_path = onnx
        self.calibration_path = cal
        self.core = SpoofDetector(str(onnx), str(cal), hop_seconds=hop_seconds,
                                  min_flagged_ratio=min_flagged_ratio, threads=threads)
        self.threshold = 0.5          # decision boundary on the calibrated risk scale
        self.raw_threshold = self.core.threshold
        self.spoof_index = self.core.spoof_index
        self.sample_rate = SR

    # ------------------------------------------------------------------ info
    def info(self) -> dict:
        c = self.core.cal
        return {
            "model_version": MODEL_VERSION,
            "model_file": self.model_path.name,
            "raw_threshold": round(self.raw_threshold, 6),
            "dev_eer": c.get("dev_eer"),
            "dev_auc": c.get("dev_auc"),
            "window_seconds": c.get("window_seconds"),
            "labels": c.get("id2label"),
        }

    # ------------------------------------------------------------------ core
    @staticmethod
    def _compat(res: dict) -> dict:
        """Add the legacy keys (spoof_probability, human_probability, verdict, confidence)."""
        risk = float(res["risk_score"])
        out = dict(res)
        out["raw_spoof_probability"] = res["spoof_probability"]
        out["spoof_probability"] = round(risk, 4)
        out["human_probability"] = round(1.0 - risk, 4)
        out["verdict"] = "SPOOF" if res["is_spoof"] else "BONAFIDE"
        out["confidence_level"] = res["confidence"]
        out["confidence"] = round(risk if res["is_spoof"] else 1.0 - risk, 4)
        out["model_version"] = MODEL_VERSION
        return out

    def analyze(self, waveform: np.ndarray, sample_rate: int) -> dict:
        return self._compat(self.core.analyze_array(waveform, sample_rate))

    def predict_from_array(self, waveform: np.ndarray, sample_rate: int | None = None) -> dict:
        return self.analyze(np.asarray(waveform, dtype=np.float32), int(sample_rate or SR))

    def predict(self, audio_path: str | Path) -> dict:
        wav, sr = load_audio_file(audio_path)
        return self.analyze(wav, sr)


# ---------------------------------------------------------------------- shared instance
_shared: VoiceSpoofDetector | None = None
_shared_lock = threading.Lock()


def get_shared_detector() -> VoiceSpoofDetector:
    """Load the model once per process and reuse it everywhere (REST, WebSocket, chunk API)."""
    global _shared
    if _shared is None:
        with _shared_lock:
            if _shared is None:
                _shared = VoiceSpoofDetector()
                logger.info("VoiceSpoofDetector loaded: %s", _shared.info())
    return _shared


# ---------------------------------------------------------------------- real-time streaming
class StreamingSession:
    """
    Real-time (Module 2) scoring of a live call delivered in short chunks.

    * Keeps a rolling buffer of the last `buffer_seconds` of audio.
    * Scores only once >= `min_seconds` of audio is buffered (model expects 4 s windows).
    * Smooths the log-odds margin with an exponential moving average.
    * Raises `alert` only after `alert_consecutive` consecutive flagged updates,
      which suppresses one-off false alarms on real voices.
    """

    def __init__(self, detector: VoiceSpoofDetector, buffer_seconds: float = 6.0,
                 min_seconds: float = 4.0, ema_alpha: float = 0.5, alert_consecutive: int = 2):
        self.det = detector
        self.max_len = int(buffer_seconds * SR)
        self.min_len = int(min_seconds * SR)
        self.alpha = ema_alpha
        self.alert_consecutive = alert_consecutive
        self.buf = np.zeros(0, dtype=np.float32)
        self.total_seconds = 0.0
        self.ema: float | None = None
        self.consecutive = 0
        self.updates = 0
        self.alerted = False
        self.peak_risk = 0.0
        self.history: list[dict] = []
        self.last_seen = time.time()
        self._lock = threading.Lock()

    def add_chunk(self, chunk: np.ndarray, sample_rate: int = SR) -> dict:
        with self._lock:
            self.last_seen = time.time()
            x = np.asarray(chunk, dtype=np.float32).reshape(-1)
            if sample_rate != SR:
                x = _resample(x, sample_rate)
            self.total_seconds += len(x) / SR
            self.buf = np.concatenate([self.buf, x])[-self.max_len:]
            if len(self.buf) < self.min_len:
                return {"status": "BUFFERING", "buffered_seconds": round(len(self.buf) / SR, 2),
                        "call_seconds": round(self.total_seconds, 2)}

            res = self.det.analyze(self.buf, SR)
            margin = _logit(res["risk_score"])
            self.ema = margin if self.ema is None else self.alpha * margin + (1 - self.alpha) * self.ema
            smoothed = _sigmoid(self.ema)
            flagged = smoothed >= 0.5 and res["sufficient_audio"]
            self.consecutive = self.consecutive + 1 if flagged else 0
            new_alert = self.consecutive == self.alert_consecutive
            self.alerted = self.alerted or new_alert
            self.updates += 1
            self.peak_risk = max(self.peak_risk, smoothed)
            self.history.append({"t": round(self.total_seconds, 2), "risk": round(smoothed, 4),
                                 "instant_risk": res["risk_score"]})
            res.update({
                "status": "SCORED",
                "smoothed_risk_score": round(smoothed, 4),
                "is_vishing": bool(self.consecutive >= self.alert_consecutive),
                "alert": bool(new_alert),
                "ever_alerted": bool(self.alerted),
                "consecutive_flagged": self.consecutive,
                "call_seconds": round(self.total_seconds, 2),
                "updates": self.updates,
                "peak_risk_score": round(self.peak_risk, 4),
            })
            res.pop("window_scores", None)
            return res

    def summary(self) -> dict:
        return {"call_seconds": round(self.total_seconds, 2), "updates": self.updates,
                "ever_alerted": self.alerted, "peak_risk_score": round(self.peak_risk, 4),
                "risk_timeline": self.history[-300:]}


class SessionStore:
    """Thread-safe store of StreamingSessions keyed by session id, with idle expiry."""

    def __init__(self, idle_timeout_s: float = 600.0):
        self.sessions: dict[str, StreamingSession] = {}
        self.idle = idle_timeout_s
        self._lock = threading.Lock()

    def get(self, session_id: str) -> StreamingSession:
        with self._lock:
            now = time.time()
            for k in [k for k, s in self.sessions.items() if now - s.last_seen > self.idle]:
                del self.sessions[k]
            if session_id not in self.sessions:
                self.sessions[session_id] = StreamingSession(get_shared_detector())
            return self.sessions[session_id]

    def close(self, session_id: str) -> dict | None:
        with self._lock:
            s = self.sessions.pop(session_id, None)
        return s.summary() if s else None


session_store = SessionStore()
