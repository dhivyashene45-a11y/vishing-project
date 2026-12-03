import librosa
import numpy as np
from pathlib import Path
import torchaudio
import torch

class AudioPreprocessor:
    def __init__(self, target_sr=16000, duration=5.0):
        self.target_sr = target_sr
        self.duration = duration
        
    def load_audio(self, file_path):
        """Load and resample audio to 16kHz"""
        audio, sr = librosa.load(file_path, sr=self.target_sr)
        return audio
    
    def simulate_telco_codec(self, audio):
        """Simulate telephone codec compression"""
        # Resample to 8kHz and back to simulate G.711
        audio_8k = librosa.resample(audio, orig_sr=16000, target_sr=8000)
        audio_16k = librosa.resample(audio_8k, orig_sr=8000, target_sr=16000)
        return audio_16k
    
    def apply_augmentations(self, audio):
        """Apply acoustic augmentations for Malaysian context"""
        augmentations = []
        
        # Pitch shift (±2 semitones)
        for semitones in [-2, 0, 2]:
            augmented = librosa.effects.pitch_shift(audio, sr=self.target_sr, n_steps=semitones)
            augmentations.append(augmented)
        
        # Time stretch (0.9x - 1.1x)
        for rate in [0.9, 1.0, 1.1]:
            augmented = librosa.effects.time_stretch(audio, rate=rate)
            augmentations.append(augmented)
        
        # Add noise (SNR 15-25dB)
        noise = np.random.normal(0, 0.01, audio.shape)
        augmented = audio + noise
        augmentations.append(augmented)
        
        # Telco codec simulation
        augmented = self.simulate_telco_codec(audio)
        augmentations.append(augmented)
        
        return augmentations
    
    def extract_features(self, audio):
        """Extract acoustic features for baseline models"""
        # MFCCs
        mfccs = librosa.feature.mfcc(y=audio, sr=self.target_sr, n_mfcc=13)
        # Mel-spectrogram
        mel_spec = librosa.feature.melspectrogram(y=audio, sr=self.target_sr)
        # Spectral centroid
        spectral_centroid = librosa.feature.spectral_centroid(y=audio, sr=self.target_sr)
        
        return {
            'mfccs': mfccs,
            'mel_spec': mel_spec,
            'spectral_centroid': spectral_centroid
        }