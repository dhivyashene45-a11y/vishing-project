import logging
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google.api_core.exceptions import ResourceExhausted
from pydantic import BaseModel

# Output redirected to a file or pipe uses the Windows code page (cp1252), which has no emoji: a status
# print below would raise UnicodeEncodeError and stop the server before it starts. Never fail on that.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("vishing-api")

# --- Path Setup & Credentials Initialization ---
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BASE_DIR / ".env")

# Import through the package path only, so every module shares ONE loaded model.
from app.core.firebase import QUOTA_MESSAGE, current_user, get_db, verify_bearer  # noqa: E402
from app.services.call_logs import user_call_logs  # noqa: E402
from app.models.wav2vec2_model import CHANNELS, NO_VERDICT_CHANNELS, VoiceSpoofDetector, get_shared_detector  # noqa: E402

cred_path = BASE_DIR / "vishing-project-fyp-firebase-adminsdk-fbsvc-a6016a9d49.json"
if cred_path.exists():
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(cred_path)

app = FastAPI(
    title="Vishing Detection ML API",
    description="Synthetic-voice (spoof) detection with a fine-tuned, calibrated Wav2Vec2 ONNX model, "
                "plus caller-ID risk signals",
    version="2.0.0",
)



@app.exception_handler(ResourceExhausted)
async def quota_reached(_request: Request, _exc: ResourceExhausted):
    """Firestore daily quota used up (RESOURCE_EXHAUSTED): a clear 503 instead of a bare 500."""
    return JSONResponse(status_code=503, content={"detail": QUOTA_MESSAGE}, headers={"Retry-After": "3600"})


from app.core import timing  # noqa: E402

timing.install()


@app.middleware("http")
async def server_timing(request: Request, call_next):
    """Server-Timing header: backend time, Firestore and Firebase Auth time (dashboard speed)."""
    if request.url.path.endswith("/investigator/events"):
        return await call_next(request)            # a stream that stays open: no total time
    t = timing.start()
    response = await call_next(request)
    response.headers["Server-Timing"] = timing.header(t)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Voice model (threshold & label mapping come from calibration.json) ---
spoof_detector: Optional[VoiceSpoofDetector] = None
try:
    spoof_detector = get_shared_detector()
    print(f"✅ VoiceSpoofDetector loaded: {spoof_detector.info()}")
except Exception as exc:
    spoof_detector = None
    print(f"⚠️ Failed to initialize VoiceSpoofDetector: {exc}")

# --- Optional routers (real-time WebSocket + /predict); skipped if they fail to import ---
try:
    from app.api.websocket.detection import router as ws_router
    app.include_router(ws_router)
    print("✅ WebSocket route enabled: /ws/detect/{session_id}")
except Exception as exc:
    print(f"ℹ️ WebSocket router not loaded: {exc}")
try:
    from app.api.endpoints.predict import router as predict_router
    app.include_router(predict_router, prefix="/api/v1")
    print("✅ Route enabled: /api/v1/predict")
except Exception as exc:
    print(f"ℹ️ Predict router not loaded: {exc}")


from app.api.endpoints.investigator import router as investigator_router  # noqa: E402
from app.api.endpoints.live import router as live_router  # noqa: E402
from app.api.endpoints.voip import router as voip_router  # noqa: E402

from app.api.endpoints.otp import router as otp_router  # noqa: E402
from app.api.endpoints.phone import router as phone_router  # noqa: E402
from app.api.endpoints.voip_batch import router as voip_batch_router  # noqa: E402
from app.api.endpoints.sharing import router as sharing_router  # noqa: E402

app.include_router(voip_router, prefix="/api/v1")
app.include_router(otp_router, prefix="/api/v1")
app.include_router(phone_router, prefix="/api/v1")
app.include_router(voip_batch_router, prefix="/api/v1")
app.include_router(investigator_router, prefix="/api/v1")
app.include_router(live_router, prefix="/api/v1")
app.include_router(sharing_router, prefix="/api/v1")


@app.get("/api/v1/call-logs")
def get_call_logs(is_spoofed: Optional[bool] = Query(None), user: dict = Depends(current_user)):
    """The signed-in user's own call logs, and nobody else's."""
    logs = user_call_logs(get_db(), user["uid"], user.get("email"), bool(user.get("email_verified")))
    if is_spoofed is not None:
        logs = [x for x in logs if bool(x.get("isSpoofed")) == is_spoofed]
    return logs


def verify_token(authorization: Optional[str] = Header(None)):
    # NOTE: authentication is not enforced yet (accepts every request).
    if not authorization or not authorization.startswith("Bearer "):
        pass
    return True


# Android android.telecom.Connection caller-number verification codes (STIR/SHAKEN)
VERIFICATION_NOT_VERIFIED = 0
VERIFICATION_PASSED = 1
VERIFICATION_FAILED = 2
HIDDEN_NUMBERS = {"unknown", "unknown number", "private", "anonymous", "withheld", "restricted"}


def evaluate_caller_id_risk(phone_number: str, verification_status: int = 0) -> tuple[float, List[str]]:
    """
    Caller-ID risk in [0, 1] plus human-readable flags. Kept SEPARATE from the voice model:
    a hidden or odd number is a warning sign, not proof of a synthetic voice.
    Saved contacts are deliberately not treated as safe (spoofed caller ID can mimic them).
    """
    cleaned = (phone_number or "").strip()
    digits = re.sub(r"[^0-9]", "", cleaned)
    risk, flags = 0.0, []

    if not cleaned or cleaned.lower() in HIDDEN_NUMBERS:
        risk += 0.5
        flags.append("NUMBER_HIDDEN")
    elif len(digits) < 6 or len(digits) > 15:
        risk += 0.4
        flags.append("UNUSUAL_NUMBER_FORMAT")

    if verification_status == VERIFICATION_FAILED:
        risk += 0.5
        flags.append("CARRIER_VERIFICATION_FAILED")

    return min(risk, 1.0), flags


VOICE_WEIGHT = 0.8      # overall risk = 0.8 x voice + 0.2 x caller-ID
CALLER_WEIGHT = 0.2


class WindowScore(BaseModel):
    start_s: float
    risk_score: float
    spoof_probability: float


class AnalysisResponse(BaseModel):
    # --- fields used by the existing Flutter app (unchanged names) ---
    phone_number: str
    risk_score: float                 # overall risk 0-1 (voice + caller-ID)
    is_vishing: bool                  # decided by the voice model
    label: str                        # SYNTHETIC_VOICE_DETECTED | LEGITIMATE_VOICE
    status: str
    # --- new detail fields ---
    voice_risk_score: float = 0.0     # calibrated: 0.5 = decision boundary
    voice_confidence: str = "low"     # low | medium | high
    voice_verdict: str = "BONAFIDE"   # SPOOF | BONAFIDE
    raw_spoof_probability: float = 0.0
    caller_id_risk: float = 0.0
    caller_id_flags: List[str] = []
    caller_id_warning: bool = False
    sufficient_audio: bool = True
    speech_seconds_analyzed: float = 0.0
    num_windows: int = 0
    flagged_window_ratio: float = 0.0
    warnings: List[str] = []
    model_version: str = ""
    calibration_profile: str = "speaker"
    window_scores: Optional[List[WindowScore]] = None


@app.post("/api/v1/calls/analyze", response_model=AnalysisResponse)
async def analyze_call(
    phone_number: str = Form(""),
    is_saved_contact: str = Form("false"),
    caller_verification_status: int = Form(0),
    include_windows: bool = Form(False),
    channel: str = Form("speaker"),
    authorization: Optional[str] = Header(None),
    audio: UploadFile = File(...),
    authenticated: bool = Depends(verify_token),
):
    """
    Analyse a call recording: the voice model decides synthetic vs human;
    caller-ID signals are reported separately and only add to the overall risk score.
    """
    if channel not in CHANNELS:
        raise HTTPException(status_code=400, detail=f"channel must be one of: {', '.join(CHANNELS)}")
    if channel == "voip":
        verify_bearer(authorization)
    if spoof_detector is None:
        raise HTTPException(status_code=503, detail="VoiceSpoofDetector is not loaded.")

    temp_file_path = None
    try:
        # Only uploaded audio is read. A path on the server is never accepted.
        suffix = Path(audio.filename or "chunk.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(audio.file, tmp)
            temp_file_path = tmp.name

        try:
            voice = spoof_detector.predict(temp_file_path, channel)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=f"Could not read audio: {exc}")

        caller_risk, caller_flags = evaluate_caller_id_risk(phone_number, caller_verification_status)
        voice_risk = float(voice["risk_score"])
        overall = round(VOICE_WEIGHT * voice_risk + CALLER_WEIGHT * caller_risk, 4)
        uncertain = channel in NO_VERDICT_CHANNELS
        is_vishing = bool(voice["is_spoof"]) and not uncertain

        warnings = []
        if not voice["sufficient_audio"]:
            warnings.append(f"Less than {spoof_detector.core.min_speech_seconds:.0f} s of speech detected "
                            f"({voice['speech_seconds_analyzed']:.2f} s after removing silence); "
                            "the result is less reliable. Analyse a longer recording if possible.")
        if uncertain:
            warnings.append("Speakerphone mode cannot reliably judge this voice; verify the caller.")
        if caller_flags and not is_vishing:
            warnings.append("Caller ID shows risk signals: " + ", ".join(caller_flags))

        return AnalysisResponse(
            phone_number=phone_number if phone_number else "Unknown",
            risk_score=overall,
            is_vishing=is_vishing,
            label="UNCERTAIN" if uncertain else "SYNTHETIC_VOICE_DETECTED" if is_vishing else "LEGITIMATE_VOICE",
            status="SUCCESS",
            voice_risk_score=voice_risk,
            voice_confidence=voice["confidence_level"],
            voice_verdict="UNCERTAIN" if uncertain else voice["verdict"],
            raw_spoof_probability=float(voice["raw_spoof_probability"]),
            caller_id_risk=caller_risk,
            caller_id_flags=caller_flags,
            caller_id_warning=bool(caller_flags),
            sufficient_audio=bool(voice["sufficient_audio"]),
            speech_seconds_analyzed=float(voice["speech_seconds_analyzed"]),
            num_windows=int(voice["num_windows"]),
            flagged_window_ratio=float(voice["flagged_window_ratio"]),
            warnings=warnings,
            model_version=voice["model_version"],
            calibration_profile=voice["calibration_profile"],
            window_scores=[WindowScore(**w) for w in voice["window_scores"]] if include_windows else None,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Inference error")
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
        "model": spoof_detector.info() if spoof_detector else None,
    }