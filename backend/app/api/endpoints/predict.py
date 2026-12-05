import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models.wav2vec2_model import get_shared_detector

router = APIRouter()


@router.post("/predict")
async def predict_audio(file: UploadFile = File(...), include_windows: bool = False,
                        channel: str = "speaker"):
    """Score an audio file. channel=voip uses the VoIP profile (speech gate); raw_log_odds and
    window_scores show the model output before calibration."""
    tmp_path = None
    try:
        try:
            det = get_shared_detector()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Model not available: {exc}")

        content = await file.read()
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="Empty file uploaded")
        suffix = Path(file.filename or "audio.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            result = det.predict(tmp_path, channel)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid audio file: {e}")

        if not include_windows:
            result.pop("window_scores", None)
        return result

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Prediction error: {str(e)}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
