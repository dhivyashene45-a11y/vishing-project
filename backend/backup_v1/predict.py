from fastapi import APIRouter, UploadFile, File, HTTPException
import tempfile
import os
from pathlib import Path
import librosa
import numpy as np
from app.models.wav2vec2_model import VoiceSpoofDetector

router = APIRouter()

# Initialize detector (will load model)
detector = None

def get_detector():
    global detector
    if detector is None:
        # Resolve path to backend/models/vishing_model_quantized.onnx
        BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
        model_path = os.path.join(BASE_DIR, "models", "vishing_model_quantized.onnx")
        
        # Check if model exists
        if not os.path.exists(model_path):
            raise HTTPException(
                status_code=503,
                detail=f"Model not found at {model_path}. Please place your quantized ONNX model in the backend/models/ folder."
            )
        detector = VoiceSpoofDetector()
    return detector

@router.post("/predict")
async def predict_audio(file: UploadFile = File(...)):
    """Predict if uploaded audio is synthetic or human"""
    tmp_path = None
    try:
        # Save uploaded file temporarily
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            content = await file.read()
            if len(content) == 0:
                raise HTTPException(status_code=400, detail="Empty file uploaded")
            tmp.write(content)
            tmp_path = tmp.name
        
        # Check audio duration
        try:
            audio, sr = librosa.load(tmp_path, sr=16000, duration=10)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid audio file: {str(e)}")
        
        # Run prediction
        det = get_detector()
        result = det.predict(tmp_path)
        
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Prediction error: {str(e)}")
    finally:
        # Clean up temp file
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except:
                pass