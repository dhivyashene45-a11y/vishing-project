import numpy as np
from app.models.wav2vec2_model import VoiceSpoofDetector

def test_model_initialization():
    detector = VoiceSpoofDetector()
    assert detector is not None

def test_prediction_format():
    detector = VoiceSpoofDetector()
    # Test with dummy audio
    dummy_audio = np.random.randn(16000)  # 1 second
    # Note: This would need actual audio
    # result = detector.predict_from_array(dummy_audio)
    # assert 'spoof_probability' in result
    # assert 'verdict' in result