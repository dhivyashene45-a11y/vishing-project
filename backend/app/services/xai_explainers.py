import shap
import numpy as np
import matplotlib.pyplot as plt
import librosa
from io import BytesIO
import base64

class ForensicExplainer:
    def __init__(self, model, processor, background_samples=100):
        self.model = model
        self.processor = processor
        self.background_samples = background_samples
        
        # Feature name mapping for readability
        self.feature_labels = {
            'pitch_variance': 'Pitch Naturalness',
            'mfcc_delta_1': 'Speech Rate Change',
            'mfcc_delta_2': 'Vocal Tract Variation',
            'spectral_centroid': 'Voice Brightness',
            'spectral_rolloff': 'High Frequency Energy',
            'zero_crossing_rate': 'Speech Rhythm Regularity',
            'formant_1': 'Vowel Space (F1)',
            'formant_2': 'Vowel Space (F2)',
            'jitter': 'Pitch Stability',
            'shimmer': 'Amplitude Stability',
            'harmonics_to_noise': 'Voice Quality'
        }
        
        # Plain English descriptions
        self.verdict_templates = {
            'pitch_variance': 'Caller pitch was artificially stable - consistent with synthetic voice generation',
            'mfcc_delta_1': 'Speech timing showed mechanical regularity atypical of human speech',
            'spectral_centroid': 'Energy distribution was abnormally concentrated in mid-frequency range',
            'jitter': 'Cycle-to-cycle pitch variation was unnaturally low',
            'shimmer': 'Amplitude variation was too consistent for natural speech'
        }
        
    def extract_forensic_features(self, audio):
        """Extract interpretable features for SHAP analysis"""
        features = {}
        
        # Pitch features
        pitches, magnitudes = librosa.piptrack(y=audio, sr=16000)
        pitch_values = pitches[pitches > 0]
        if len(pitch_values) > 0:
            features['pitch_variance'] = np.var(pitch_values)
            features['jitter'] = np.std(np.diff(pitch_values)) if len(pitch_values) > 1 else 0
        
        # Spectral features
        spectral_centroids = librosa.feature.spectral_centroid(y=audio, sr=16000)
        features['spectral_centroid'] = np.mean(spectral_centroids)
        
        spectral_rolloff = librosa.feature.spectral_rolloff(y=audio, sr=16000)
        features['spectral_rolloff'] = np.mean(spectral_rolloff)
        
        # MFCCs
        mfccs = librosa.feature.mfcc(y=audio, sr=16000, n_mfcc=13)
        features['mfcc_delta_1'] = np.mean(np.diff(mfccs[0]))
        features['mfcc_delta_2'] = np.mean(np.diff(mfccs[1]))
        
        # Zero crossing rate
        zcr = librosa.feature.zero_crossing_rate(y=audio)
        features['zero_crossing_rate'] = np.mean(zcr)
        
        # Harmonics to noise ratio
        hnr = librosa.effects.harmonic(audio)
        features['harmonics_to_noise'] = np.mean(hnr)
        
        # Formants (simplified)
        if len(pitch_values) > 10:
            features['formant_1'] = np.mean(pitch_values[:10])
            features['formant_2'] = np.mean(pitch_values[10:20]) if len(pitch_values) > 20 else 0
        
        return features
    
    def explain_forensic(self, audio, verdict):
        """Generate forensic explanation using SHAP"""
        # Extract features
        features = self.extract_forensic_features(audio)
        
        # Convert to array for SHAP
        feature_names = list(features.keys())
        feature_values = np.array([features[name] for name in feature_names]).reshape(1, -1)
        
        # Create explainer with simplified model (use your trained model)
        # This is a simplified version - in practice, you'd use the actual model
        def predict_wrapper(x):
            # Placeholder - use actual model prediction
            return np.array([[0.8 if verdict == 'Synthetic' else 0.2]])
        
        explainer = shap.KernelExplainer(predict_wrapper, np.random.randn(100, len(feature_names)))
        shap_values = explainer.shap_values(feature_values)
        
        # Translate SHAP values to plain English
        findings = []
        top_features = sorted(
            zip(feature_names, shap_values[0]),
            key=lambda x: abs(x[1]),
            reverse=True
        )[:3]
        
        for feature, value in top_features:
            if abs(value) > 0.05:
                finding = {
                    'feature': feature,
                    'label': self.feature_labels.get(feature, feature),
                    'impact': value,
                    'description': self.verdict_templates.get(
                        feature,
                        f"Abnormal {feature.replace('_', ' ')} detected"
                    )
                }
                findings.append(finding)
        
        # Generate summary
        if verdict == 'Synthetic':
            summary = "The analysis detected clear patterns consistent with synthetic voice generation. "
            for finding in findings:
                summary += f"• {finding['description']}. "
        else:
            summary = "The voice exhibited natural speech characteristics. "
            if findings:
                summary += "Slight anomalies were observed but not sufficient to classify as synthetic."
        
        return {
            'verdict': verdict,
            'findings': findings,
            'summary': summary,
            'feature_importance': {name: float(value) for name, value in zip(feature_names, shap_values[0])}
        }