"""Run from backend folder:  python -m pytest tests -q"""
import sys
from pathlib import Path

import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.models.wav2vec2_model import DEFAULT_ONNX, StreamingSession, get_shared_detector  # noqa: E402

pytestmark = pytest.mark.skipif(not DEFAULT_ONNX.exists(), reason="trained ONNX model not exported yet")


def _speechlike(seconds=5.0, sr=16000, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * sr)) / sr
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * t)
    return (0.2 * env * (np.sin(2 * np.pi * 150 * t) + 0.3 * rng.standard_normal(len(t)))).astype(np.float32)


def test_model_initialization():
    det = get_shared_detector()
    info = det.info()
    assert info["labels"] in ({"0": "bonafide", "1": "spoof"}, {0: "bonafide", 1: "spoof"})
    assert 0 < det.raw_threshold < 1


def test_prediction_format():
    r = get_shared_detector().predict_from_array(_speechlike(), 16000)
    for key in ("is_spoof", "spoof_probability", "risk_score", "verdict", "confidence",
                "confidence_level", "sufficient_audio", "window_scores"):
        assert key in r
    assert 0.0 <= r["spoof_probability"] <= 1.0
    assert r["verdict"] in ("SPOOF", "BONAFIDE")
    assert r["is_spoof"] == (r["verdict"] == "SPOOF")


def test_resampling_8k_input():
    r = get_shared_detector().predict_from_array(_speechlike(sr=8000), 8000)
    assert r["num_windows"] >= 1


def test_streaming_buffers_then_scores():
    s = StreamingSession(get_shared_detector())
    audio = _speechlike(seconds=6.0)
    statuses = [s.add_chunk(audio[i:i + 16000], 16000)["status"] for i in range(0, len(audio), 16000)]
    assert statuses[:3] == ["BUFFERING"] * 3
    assert statuses[-1] == "SCORED"
