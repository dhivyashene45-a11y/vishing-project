import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    from google.cloud import firestore  # type: ignore
except ImportError:
    firestore = None

# --- Path Setup & Credentials Initialization ---
BASE_DIR = Path(__file__).resolve().parent
APP_MODELS_DIR = BASE_DIR / "app" / "models"

for candidate_dir in (BASE_DIR, APP_MODELS_DIR, BASE_DIR.parent):
    if str(candidate_dir) not in sys.path:
        sys.path.insert(0, str(candidate_dir))

from wav2vec2_model import VoiceSpoofDetector  # noqa: E402

cred_path = BASE_DIR / "vishing-project-fyp-firebase-adminsdk-fbsvc-a6016a9d49.json"
if cred_path.exists():
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(cred_path)

try:
    db = firestore.Client() if firestore is not None else None
except Exception as e:
    db = None
    print(f"Warning: Firestore client failed to initialize: {e}")

app = FastAPI(
    title="Vishing Detection ML API",
    description="API endpoint for evaluating call audio and number/mask signals against quantized Wav2Vec2 voice spoofing detection",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Initialize ONNX VoiceSpoofDetector (No ffmpeg Required) ---
spoof_detector: Optional[VoiceSpoofDetector] = None
try:
    spoof_detector = VoiceSpoofDetector(
        model_filename="vishing_model_quantized.onnx",
        threshold=0.5173,
        spoof_index=0,
    )
    print("✅ VoiceSpoofDetector initialized (spoof_index=0, threshold=0.5173)")
except Exception as exc:
    spoof_detector = None
    print(f"⚠️ Failed to initialize VoiceSpoofDetector: {exc}")


@app.get("/api/v1/call-logs")
def get_call_logs(user_email: str = Query(...), is_spoofed: Optional[bool] = Query(None)):
    if db is None:
        raise HTTPException(status_code=503, detail="Firestore is unavailable")

    query = db.collection("call_logs").where("userEmail", "==", user_email)

    if is_spoofed is not None:
        query = query.where("isSpoofed", "==", is_spoofed)

    docs = query.stream()
    logs = []
    for doc in docs:
        data = doc.to_dict() or {}
        data["doc_id"] = doc.id
        logs.append(data)

    return logs


def verify_token(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        pass
    return True


def evaluate_number_mask_risk(phone_number: str, verification_status: int = 0) -> float:
    """
    Evaluates number format/mask anomalies and Android caller verification status
    without treating saved contacts as safe or international numbers alone as spoofed.
    """
    cleaned = (phone_number or "").strip()
    digits = re.sub(r"[^0-9]", "", cleaned)
    mask_risk = 0.0

    if not cleaned or cleaned.lower() in {"unknown", "unknown number", "private", "anonymous", "withheld"}:
        mask_risk += 0.20
    elif len(digits) < 6 or len(digits) > 15:
        mask_risk += 0.15

    # Android Call.Details verification status: 2 = VERIFICATION_STATUS_PASSED
    if verification_status != 0 and verification_status != 2:
        mask_risk += 0.10

    return min(mask_risk, 0.30)


class AnalysisResponse(BaseModel):
    phone_number: str
    risk_score: float
    is_vishing: bool
    label: str
    status: str


@app.post("/api/v1/calls/analyze", response_model=AnalysisResponse)
async def analyze_call(
    phone_number: str = Form(""),
    is_saved_contact: str = Form("false"),
    caller_verification_status: int = Form(0),
    audio_path: Optional[str] = Form(None),
    audio: Optional[UploadFile] = File(None),
    authenticated: bool = Depends(verify_token),
):
    """
    Accepts call audio and number/mask metadata and returns unified vishing classification risk.
    """
    if spoof_detector is None:
        raise HTTPException(status_code=503, detail="VoiceSpoofDetector is not loaded.")

    temp_file_path = None

    try:
        if audio:
            suffix = Path(audio.filename or "chunk.wav").suffix or ".wav"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                shutil.copyfileobj(audio.file, tmp)
                temp_file_path = tmp.name
            file_to_process = temp_file_path
        else:
            file_to_process = audio_path

        if not file_to_process or not os.path.exists(file_to_process):
            raise HTTPException(status_code=400, detail="Valid audio file or audio_path is required.")

        mask_risk = evaluate_number_mask_risk(phone_number, caller_verification_status)
        pred = spoof_detector.predict(file_to_process)

        spoof_prob = float(pred["spoof_probability"])
        combined_score = min(1.0, round(spoof_prob + mask_risk, 4))
        is_vishing = bool(pred["is_spoof"]) or (combined_score >= 0.75)
        label = "SYNTHETIC_VOICE_DETECTED" if is_vishing else "LEGITIMATE_VOICE"

        return AnalysisResponse(
            phone_number=phone_number if phone_number else "Unknown",
            risk_score=combined_score,
            is_vishing=is_vishing,
            label=label,
            status="SUCCESS",
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Inference error: {str(e)}")

    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            os.remove(temp_file_path)


@app.get("/health")
def health_check():
    return {
        "status": "online",
        "service": "Vishing Detection API",
        "detector_loaded": spoof_detector is not None,
    }