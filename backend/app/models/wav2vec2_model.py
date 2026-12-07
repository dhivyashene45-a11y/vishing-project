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
MODEL_VERSION = "wav2vec2-base-asv-ft-v3"      # the default (speaker) model

# Decision settings per audio channel. "speaker" is calibration.json itself, so recalibrate.py
# keeps working as before. A profile may name its own model ("model", relative to backend/, with
# its calibration.json next to it for the preprocessing settings) and "model_version";
# otherwise it uses the default model.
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
        self.cores = {DEFAULT_CHANNEL: self.core}
        self.model_files = {DEFAULT_CHANNEL: onnx}
        self.versions = {DEFAULT_CHANNEL: MODEL_VERSION}
        for name, path in PROFILE_FILES.items():
            prof = json.loads(path.read_text(encoding="utf-8"))
            self.profiles[name] = prof
            model = (BACKEND_DIR / prof["model"]).resolve() if prof.get("model") else onnx
            if model == onnx.resolve():
                self.cores[name] = self.core
            else:
                if not model.exists():
                    raise FileNotFoundError(f"Model of the '{name}' profile not found: {model}")
                self.cores[name] = SpoofDetector(str(model), str(model.parent / "calibration.json"),
                                                 hop_seconds=hop_seconds,
                                                 min_flagged_ratio=min_flagged_ratio, threads=threads)
            self.model_files[name] = model
            self.versions[name] = prof.get("model_version", MODEL_VERSION)

    def profile(self, channel: str) -> dict:
        if channel not in self.profiles:
            raise ValueError(f"Unknown channel '{channel}'. Use one of: {', '.join(self.profiles)}")
        return self.profiles[channel]

    def model_version(self, channel: str = DEFAULT_CHANNEL) -> str:
        return self.versions.get(channel, MODEL_VERSION)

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
            "models": {n: f"{self.versions[n]} ({self.model_files[n].parent.parent.name}/"
                          f"{self.model_files[n].name})" for n in self.profiles},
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

    def analyze(self, waveform: np.ndarray, sample_rate: int, channel: str = DEFAULT_CHANNEL,
                cache: dict | None = None, offset: int | None = None) -> dict:
        """cache, offset: a live session's window-score cache (see SpoofDetector.analyze_array)."""
        prof = self.profile(channel)
        core = self.cores.get(channel, self.core)
        out = self._compat(core.analyze_array(waveform, sample_rate, float(prof["threshold"]),
                                              float(prof.get("min_window_rms", 0.0)), cache=cache,
                                              offset=offset))
        out["calibration_profile"] = channel
        out["model_version"] = self.model_version(channel)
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
    * Not evidence (not scored): quiet audio (RMS of the newest 2 s below min_rms), and
      "poor audio": speech-to-noise of the buffer below min_snr_db, or Agora frame loss above max_loss_pct.
    * Call-level decision: the MEDIAN margin (log-odds minus threshold) of the newest window of every
      scored update. An alert needs at least `min_good_seconds` of good speech and a median >= 0.
      (A single 6 s stretch alerted on 43% of clean real clips; the whole-call median on none.)
    * The EMA-smoothed score is still reported, for display and logs only.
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
        prof = detector.profile(channel)
        self.min_rms = float(prof.get("min_rms", 0.0))
        self.min_snr_db = float(prof.get("min_snr_db", 0.0))          # 0 = no speech-to-noise check
        self.max_loss_pct = float(prof.get("max_loss_pct", 101.0))    # 101 = no packet-loss check
        self.min_good_seconds = float(prof.get("min_good_seconds", 20.0))
        self.poor_updates = 0
        self.good_seconds = 0.0
        self.margins: list[float] = []                 # newest-window margin of every scored update
        self.net: dict = {}                            # latest Agora remote audio stats from the phone
        self.net_reports: list[dict] = []
        self.alert_seconds: float | None = None
        self.alert_wall_seconds: float | None = None
        self.started = time.time()
        self.max_len = int(buffer_seconds * SR)
        self.min_len = int(min_seconds * SR)
        self.alpha = ema_alpha
        self.alert_consecutive = alert_consecutive
        self.buf = np.zeros(0, dtype=np.float32)
        # score of the previous update's newest window: the window that overlaps it is not re-run
        # (None = score every window, as before)
        self.window_cache: dict | None = {}
        self.samples_seen = 0
        self.total_seconds = 0.0
        self.ema: float | None = None
        self.consecutive = 0
        self.updates = 0
        self.alerted = False
        self.peak_risk = 0.0
        self.history: list[dict] = []
        self.last_seen = time.time()
        self._lock = threading.Lock()

    def set_network(self, stats: dict) -> None:
        """Agora remote audio stats reported by the phone (every 2 s)."""
        with self._lock:
            keep = {k: stats.get(k) for k in ("loss", "frozenRate", "mos", "jitter", "delay", "quality",
                                              "bitrate", "e2e")}
            self.net = {**keep, "t": round(self.total_seconds, 2)}
            if len(self.net_reports) < 2000:
                self.net_reports.append(self.net)

    @staticmethod
    def speech_to_noise_db(buf: np.ndarray) -> float:
        """Loud frames (90th pct) minus quiet frames (10th pct), 20 ms frames, in dB."""
        n = len(buf) // 320
        if n < 10:
            return 0.0
        f = buf[:n * 320].reshape(n, 320)
        d = 20 * np.log10(np.sqrt((f ** 2).mean(axis=1)) + 1e-9)
        return float(np.percentile(d, 90) - np.percentile(d, 10))

    def call_margin(self) -> float | None:
        return float(np.median(self.margins)) if self.margins else None

    def verdict(self) -> str:
        """Call verdict shown to the user. 'AI likely' stays once the alert was given (the alert rule
        fires once); 'Human likely' needs the same amount of good speech as an alert would."""
        if not self.can_alert:
            return "Uncertain"
        if self.alerted:
            return "AI likely"
        if self.margins and self.good_seconds >= self.min_good_seconds:
            return "Human likely"
        return "Uncertain"

    def add_chunk(self, chunk: np.ndarray, sample_rate: int = SR) -> dict:
        with self._lock:
            self.last_seen = time.time()
            x = np.asarray(chunk, dtype=np.float32).reshape(-1)
            if sample_rate != SR:
                x = _resample(x, sample_rate)
            self.total_seconds += len(x) / SR
            self.samples_seen += len(x)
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

            # Poor audio is not evidence either: too little speech above the noise, or lost packets.
            snr = self.speech_to_noise_db(self.buf) if self.min_snr_db > 0 else None
            loss = self.net.get("loss")
            reason = ("speech too close to the noise" if snr is not None and snr < self.min_snr_db else
                      "packet loss" if loss is not None and loss > self.max_loss_pct else None)
            if reason:
                self.poor_updates += 1
                return {"status": "POOR", "reason": reason, "rms": round(rms, 5),
                        "snr_db": None if snr is None else round(snr, 1), "loss": loss,
                        "call_seconds": round(self.total_seconds, 2), "calibration_profile": self.channel}

            res = self.det.analyze(self.buf, SR, self.channel, cache=self.window_cache,
                                   offset=self.samples_seen - len(self.buf))
            if res["num_windows"] == 0:                   # every window was too quiet
                self.quiet_updates += 1
                self.consecutive = 0
                return {"status": "SILENT", "rms": round(rms, 5), "call_seconds": round(self.total_seconds, 2),
                        "calibration_profile": self.channel}
            margin = _logit(res["risk_score"])
            self.ema = margin if self.ema is None else self.alpha * margin + (1 - self.alpha) * self.ema
            smoothed = _sigmoid(self.ema)
            # newest window: the 2 s of new audio this update added (raw log-odds, not rounded)
            thr_lo = _logit(float(self.det.profile(self.channel).get("threshold", 0.5)))
            self.margins.append(res["window_scores"][-1]["log_odds"] - thr_lo if res["window_scores"]
                                else margin)
            self.good_seconds += (len(self.buf) if self.updates == 0 else len(x)) / SR
            call_margin = self.call_margin()
            flagged = call_margin >= 0 and self.good_seconds >= self.min_good_seconds
            self.consecutive = self.consecutive + 1 if smoothed >= 0.5 else 0
            new_alert = self.can_alert and flagged and not self.alerted
            if new_alert:
                self.alert_seconds = round(self.total_seconds, 2)
                self.alert_wall_seconds = round(time.time() - self.started, 2)
            self.alerted = self.alerted or new_alert
            self.updates += 1
            call_risk = _sigmoid(call_margin)
            self.peak_risk = max(self.peak_risk, call_risk)
            self.history.append({"t": round(self.total_seconds, 2), "risk": round(call_risk, 4),
                                 "instant_risk": res["risk_score"], "smoothed_risk": round(smoothed, 4),
                                 "raw_log_odds": res["raw_log_odds"], "good_seconds": round(self.good_seconds, 1),
                                 "window_margin": round(self.margins[-1], 3),
                                 "snr_db": None if snr is None else round(snr, 1), "net": self.net or None})
            res.update({
                "status": "SCORED",
                "smoothed_risk_score": round(smoothed, 4),
                "call_risk_score": round(call_risk, 4),
                "good_speech_seconds": round(self.good_seconds, 1),
                "snr_db": None if snr is None else round(snr, 1),
                "is_vishing": bool(self.can_alert and flagged),
                "alert": bool(new_alert),
                "ever_alerted": bool(self.alerted),
                "consecutive_flagged": self.consecutive,
                "call_seconds": round(self.total_seconds, 2),
                "updates": self.updates,
                "rms": round(rms, 5),
                "window_scores": res["window_scores"],
                "peak_risk_score": round(self.peak_risk, 4),
                "call_verdict": self.verdict(),
                "verdict_enabled": bool(self.can_alert),
            })
            return res

    def summary(self) -> dict:
        return {"call_seconds": round(self.total_seconds, 2), "updates": self.updates,
                "ever_alerted": self.alerted, "peak_risk_score": round(self.peak_risk, 4),
                "alert_time_seconds": self.alert_seconds,
                "alert_wall_seconds": self.alert_wall_seconds, "calibration_profile": self.channel,
                "model_version": (self.det.model_version(self.channel) if hasattr(self.det, "model_version")
                                  else MODEL_VERSION), "call_verdict": self.verdict(),
                "verdict_enabled": self.can_alert, "quiet_updates": self.quiet_updates,
                "poor_updates": self.poor_updates, "good_speech_seconds": round(self.good_seconds, 1),
                "call_risk_score": None if not self.margins else round(_sigmoid(self.call_margin()), 4),
                "alert_rule": f"median of the call, at least {self.min_good_seconds:.0f} s of good speech",
                "network": _net_summary(self.net_reports),
                "risk_timeline": self.history[-300:]}


def _net_summary(reports: list[dict]) -> dict | None:
    loss = [r["loss"] for r in reports if r.get("loss") is not None]
    mos = [r["mos"] for r in reports if r.get("mos")]
    if not reports:
        return None
    return {"reports": len(reports), "loss_pct_mean": round(float(np.mean(loss)), 1) if loss else None,
            "loss_pct_max": max(loss) if loss else None,
            "frozen_rate_last": reports[-1].get("frozenRate"),
            "mos_min": min(mos) if mos else None}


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
