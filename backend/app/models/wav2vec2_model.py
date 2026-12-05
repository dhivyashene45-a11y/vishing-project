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

import json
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

# Decision thresholds per audio channel. The model weights are the same for all of them.
# "speaker" is calibration.json itself, so recalibrate.py keeps working as before.
DEFAULT_CHANNEL = "speaker"
PROFILE_FILES = {"voip": BACKEND_DIR / "calibration" / "calibration_voip.json"}
CHANNELS = (DEFAULT_CHANNEL, *PROFILE_FILES)
# Speakerphone audio cannot be judged reliably yet (no good tuning data), so it never
# gives an AI verdict or an alert. Scores are still calculated and saved.
NO_VERDICT_CHANNELS = {"speaker"}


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
        self.profiles = {DEFAULT_CHANNEL: self.core.cal}
        for name, path in PROFILE_FILES.items():
            self.profiles[name] = json.loads(path.read_text(encoding="utf-8"))

    def profile(self, channel: str) -> dict:
        if channel not in self.profiles:
            raise ValueError(f"Unknown channel '{channel}'. Use one of: {', '.join(self.profiles)}")
        return self.profiles[channel]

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
            "calibration_profiles": {n: float(p["threshold"]) for n, p in self.profiles.items()},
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

    def analyze(self, waveform: np.ndarray, sample_rate: int, channel: str = DEFAULT_CHANNEL) -> dict:
        prof = self.profile(channel)
        out = self._compat(self.core.analyze_array(waveform, sample_rate, float(prof["threshold"]),
                                                   float(prof.get("min_window_rms", 0.0))))
        out["calibration_profile"] = channel
        return out

    def predict_from_array(self, waveform: np.ndarray, sample_rate: int | None = None) -> dict:
        return self.analyze(np.asarray(waveform, dtype=np.float32), int(sample_rate or SR))

    def predict(self, audio_path: str | Path, channel: str = DEFAULT_CHANNEL) -> dict:
        wav, sr = load_audio_file(audio_path)
        return self.analyze(wav, sr, channel)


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
                 min_seconds: float = 4.0, ema_alpha: float = 0.5, alert_consecutive: int = 2,
                 channel: str = DEFAULT_CHANNEL):
        self.det = detector
        self.channel = channel
        self.can_alert = (channel not in NO_VERDICT_CHANNELS
                          and detector.profile(channel).get("verdict_enabled", True))
        self.quiet_updates = 0
        self.audio: list | None = None          # set to [] to keep the call audio (evaluation calls)
        self.audio_samples = 0
        # 0 = no volume check (the original speakerphone behaviour)
        self.min_rms = float(detector.profile(channel).get("min_rms", 0.0))
        self.alert_seconds: float | None = None
        self.alert_wall_seconds: float | None = None
        self.started = time.time()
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
            if self.audio is not None and self.audio_samples < 180 * SR:
                self.audio.append(x)
                self.audio_samples += len(x)
            self.buf = np.concatenate([self.buf, x])[-self.max_len:]
            if len(self.buf) < self.min_len:
                return {"status": "BUFFERING", "buffered_seconds": round(len(self.buf) / SR, 2),
                        "call_seconds": round(self.total_seconds, 2)}

            # Gate on the NEWEST audio (last 2 s): old speech in the buffer must not let silence be scored.
            rms = float(np.sqrt(np.mean(self.buf[-2 * SR:] ** 2)))
            if rms < self.min_rms:
                self.quiet_updates += 1
                # Silence is not evidence either way: do not score it.
                self.consecutive = 0
                return {"status": "SILENT", "rms": round(rms, 5),
                        "call_seconds": round(self.total_seconds, 2),
                        "calibration_profile": self.channel}

            res = self.det.analyze(self.buf, SR, self.channel)
            if res["num_windows"] == 0:                   # every window was too quiet
                self.quiet_updates += 1
                self.consecutive = 0
                return {"status": "SILENT", "rms": round(rms, 5), "call_seconds": round(self.total_seconds, 2),
                        "calibration_profile": self.channel}
            margin = _logit(res["risk_score"])
            self.ema = margin if self.ema is None else self.alpha * margin + (1 - self.alpha) * self.ema
            smoothed = _sigmoid(self.ema)
            flagged = smoothed >= 0.5 and res["sufficient_audio"]
            self.consecutive = self.consecutive + 1 if flagged else 0
            new_alert = self.can_alert and self.consecutive == self.alert_consecutive
            if new_alert and not self.alerted:
                self.alert_seconds = round(self.total_seconds, 2)
                self.alert_wall_seconds = round(time.time() - self.started, 2)
            self.alerted = self.alerted or new_alert
            self.updates += 1
            self.peak_risk = max(self.peak_risk, smoothed)
            self.history.append({"t": round(self.total_seconds, 2), "risk": round(smoothed, 4),
                                 "instant_risk": res["risk_score"], "raw_log_odds": res["raw_log_odds"]})
            res.update({
                "status": "SCORED",
                "smoothed_risk_score": round(smoothed, 4),
                "is_vishing": bool(self.can_alert and self.consecutive >= self.alert_consecutive),
                "alert": bool(new_alert),
                "ever_alerted": bool(self.alerted),
                "consecutive_flagged": self.consecutive,
                "call_seconds": round(self.total_seconds, 2),
                "updates": self.updates,
                "rms": round(rms, 5),
                "window_scores": res["window_scores"],
                "peak_risk_score": round(self.peak_risk, 4),
            })
            return res

    def summary(self) -> dict:
        return {"call_seconds": round(self.total_seconds, 2), "updates": self.updates,
                "ever_alerted": self.alerted, "peak_risk_score": round(self.peak_risk, 4),
                "alert_time_seconds": self.alert_seconds,
                "alert_wall_seconds": self.alert_wall_seconds, "calibration_profile": self.channel,
                "model_version": MODEL_VERSION,
                "verdict_enabled": self.can_alert, "quiet_updates": self.quiet_updates,
                "risk_timeline": self.history[-300:]}


class SessionStore:
    """Thread-safe store of StreamingSessions keyed by session id, with idle expiry."""

    def __init__(self, idle_timeout_s: float = 600.0):
        self.sessions: dict[str, StreamingSession] = {}
        self.idle = idle_timeout_s
        self._lock = threading.Lock()

    def get(self, session_id: str, channel: str = DEFAULT_CHANNEL) -> StreamingSession:
        with self._lock:
            now = time.time()
            for k in [k for k, s in self.sessions.items() if now - s.last_seen > self.idle]:
                del self.sessions[k]
            if session_id not in self.sessions:
                self.sessions[session_id] = StreamingSession(get_shared_detector(), channel=channel)
            return self.sessions[session_id]

    def close(self, session_id: str) -> dict | None:
        with self._lock:
            s = self.sessions.pop(session_id, None)
        return s.summary() if s else None


session_store = SessionStore()
