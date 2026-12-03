import base64
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("vishing-server")

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models.wav2vec2_model import VoiceSpoofDetector, get_shared_detector, session_store  # noqa: E402


class AudioChunkRequest(BaseModel):
    audio_base64: str
    sample_rate: int = 16000
    target_samples: int = 0            # 0 = use the whole chunk (no truncation, no zero-padding)
    session_id: Optional[str] = None   # set this for live calls: chunks are buffered and smoothed
    end_session: bool = False


class AudioChunkResponse(BaseModel):
    model_used: str = "wav2vec2_onnx"
    spoof_probability: float           # calibrated risk 0-1 (0.5 = decision boundary)
    verdict: str
    confidence: float
    is_vishing: bool
    # new fields
    status: str = "SCORED"             # SCORED | BUFFERING
    risk_score: float = 0.0
    confidence_level: str = "low"
    alert: bool = False
    buffered_seconds: float = 0.0
    call_seconds: float = 0.0
    sufficient_audio: bool = True
    model_version: str = ""


def decode_pcm16_base64(b64_str: str, target_samples: int = 0) -> np.ndarray:
    """Decode base64 little-endian 16-bit PCM into float32 in [-1, 1]. Never zero-pads."""
    raw_bytes = base64.b64decode(b64_str, validate=True)
    if len(raw_bytes) < 2 or len(raw_bytes) % 2 != 0:
        raise ValueError("Invalid PCM 16-bit audio byte length.")
    audio = np.frombuffer(raw_bytes, dtype="<i2").astype(np.float32) / 32768.0
    audio = np.clip(audio, -1.0, 1.0)
    if target_samples > 0 and len(audio) > target_samples:
        audio = audio[:target_samples]
    return audio


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Loading VoiceSpoofDetector...")
    try:
        app.state.detector = get_shared_detector()
        logger.info("VoiceSpoofDetector initialized: %s", app.state.detector.info())
    except Exception as exc:
        logger.exception("Failed to initialize VoiceSpoofDetector")
        raise RuntimeError(f"Failed to initialize VoiceSpoofDetector: {exc}") from exc
    yield
    app.state.detector = None


app = FastAPI(title="Vishing Shield API", version="2.0.0", lifespan=lifespan)


@app.get("/health")
def health() -> Dict[str, Any]:
    detector = getattr(app.state, "detector", None)
    return {"status": "ok", "detector_loaded": detector is not None,
            "model": detector.info() if detector else None}


@app.post("/api/analyze_audio_chunk", response_model=AudioChunkResponse)
def analyze_audio_chunk(req: AudioChunkRequest) -> AudioChunkResponse:
    detector: VoiceSpoofDetector | None = getattr(app.state, "detector", None)
    if detector is None:
        raise HTTPException(status_code=503, detail="VoiceSpoofDetector is not loaded.")

    try:
        audio = decode_pcm16_base64(req.audio_base64, target_samples=req.target_samples)

        if req.session_id:                                   # live call: buffer + smooth
            r = session_store.get(req.session_id).add_chunk(audio, req.sample_rate)
            if req.end_session:
                session_store.close(req.session_id)
            if r["status"] == "BUFFERING":
                return AudioChunkResponse(spoof_probability=0.0, verdict="PENDING", confidence=0.0,
                                          is_vishing=False, status="BUFFERING",
                                          buffered_seconds=r["buffered_seconds"], call_seconds=r["call_seconds"])
            risk = r["smoothed_risk_score"]
            return AudioChunkResponse(
                spoof_probability=risk, verdict="SPOOF" if r["is_vishing"] else "BONAFIDE",
                confidence=round(risk if r["is_vishing"] else 1 - risk, 4), is_vishing=r["is_vishing"],
                risk_score=r["risk_score"], confidence_level=r["confidence_level"], alert=r["alert"],
                buffered_seconds=r["speech_seconds_analyzed"],
                call_seconds=r["call_seconds"], sufficient_audio=r["sufficient_audio"],
                model_version=r["model_version"])

        r = detector.predict_from_array(audio, req.sample_rate)  # single stand-alone chunk
        return AudioChunkResponse(
            spoof_probability=r["spoof_probability"], verdict=r["verdict"], confidence=r["confidence"],
            is_vishing=r["is_spoof"], risk_score=r["risk_score"], confidence_level=r["confidence_level"],
            alert=r["is_spoof"], call_seconds=round(len(audio) / 16000, 2),
            sufficient_audio=r["sufficient_audio"], model_version=r["model_version"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Inference failed")
        raise HTTPException(status_code=500, detail=f"Inference error: {exc}") from exc
