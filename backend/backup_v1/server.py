import base64
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("vishing-server")

BACKEND_DIR = Path(__file__).resolve().parent
APP_MODELS_DIR = BACKEND_DIR / "app" / "models"

# Ensure Python can import wav2vec2_model whether it is in backend/, backend/app/models/, or project root
for candidate_dir in (BACKEND_DIR, APP_MODELS_DIR, BACKEND_DIR.parent):
    if str(candidate_dir) not in sys.path:
        sys.path.insert(0, str(candidate_dir))

from wav2vec2_model import VoiceSpoofDetector  # noqa: E402


class AudioChunkRequest(BaseModel):
    audio_base64: str
    sample_rate: int = 16000
    target_samples: int = 16000


class AudioChunkResponse(BaseModel):
    model_used: str = "wav2vec2_onnx"
    spoof_probability: float
    verdict: str
    confidence: float
    is_vishing: bool


def decode_pcm16_base64(b64_str: str, target_samples: int = 16000) -> np.ndarray:
    """Decode base64-encoded little-endian 16-bit PCM into a 1D float32 array in [-1.0, 1.0]."""
    raw_bytes = base64.b64decode(b64_str, validate=True)
    if len(raw_bytes) < 2 or len(raw_bytes) % 2 != 0:
        raise ValueError("Invalid PCM 16-bit audio byte length.")

    audio = np.frombuffer(raw_bytes, dtype="<i2").astype(np.float32) / 32768.0
    audio = np.clip(audio, -1.0, 1.0)

    if target_samples > 0:
        if len(audio) < target_samples:
            audio = np.pad(audio, (0, target_samples - len(audio)), mode="constant")
        elif len(audio) > target_samples:
            audio = audio[:target_samples]

    return audio


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Loading VoiceSpoofDetector...")
    try:
        app.state.detector = VoiceSpoofDetector(model_filename="vishing_model_quantized.onnx")
        logger.info("VoiceSpoofDetector initialized successfully.")
    except Exception as exc:
        logger.exception("Failed to initialize VoiceSpoofDetector")
        raise RuntimeError(f"Failed to initialize VoiceSpoofDetector: {exc}") from exc

    yield
    app.state.detector = None


app = FastAPI(title="Vishing Shield API", version="1.0.0", lifespan=lifespan)


@app.get("/health")
def health() -> Dict[str, Any]:
    detector = getattr(app.state, "detector", None)
    return {
        "status": "ok",
        "detector_loaded": detector is not None,
    }


@app.post("/api/analyze_audio_chunk", response_model=AudioChunkResponse)
def analyze_audio_chunk(req: AudioChunkRequest) -> AudioChunkResponse:
    detector: VoiceSpoofDetector | None = getattr(app.state, "detector", None)
    if detector is None:
        raise HTTPException(status_code=503, detail="VoiceSpoofDetector is not loaded.")

    try:
        audio = decode_pcm16_base64(req.audio_base64, target_samples=req.target_samples)
        result = detector.predict_from_array(audio)

        spoof_prob = float(result["spoof_probability"])
        verdict = str(result["verdict"])
        confidence = float(result["confidence"])

        return AudioChunkResponse(
            model_used="wav2vec2_onnx",
            spoof_probability=spoof_prob,
            verdict=verdict,
            confidence=confidence,
            is_vishing=spoof_prob > 0.5,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Inference failed")
        raise HTTPException(status_code=500, detail=f"Inference error: {exc}") from exc