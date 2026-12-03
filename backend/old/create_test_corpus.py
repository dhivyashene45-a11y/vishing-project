import os
import numpy as np
import librosa
from google.cloud import texttospeech
import json

class SyntheticTestCorpus:
    def __init__(self, output_dir="backend/data/synthetic_test"):
        self.output_dir = output_dir
        os.makedirs(f"{output_dir}/spoof", exist_ok=True)
        os.makedirs(f"{output_dir}/bonafide", exist_ok=True)
        
        # Malaysian vishing scripts
        self.scripts = [
            "Hello, this is Bank Negara Malaysia calling. Your account has been compromised.",
            "I am calling from the Malaysian police department. You have a pending warrant.",
            "Congratulations! You have won a prize from our lottery. Please provide your bank details.",
            "This is your credit card company. We detected suspicious transactions on your card.",
            "Hello, we are calling from the immigration department. Your visa application needs verification."
        ]
        
    def generate_spoof_samples(self, num_samples=200):
        """Generate synthetic spoof samples using Google TTS"""
        # Initialize Google TTS client
        client = texttospeech.TextToSpeechClient()
        
        for i in range(num_samples):
            script = np.random.choice(self.scripts)
            
            # Configure TTS
            synthesis_input = texttospeech.SynthesisInput(text=script)
            voice = texttospeech.VoiceSelectionParams(
                language_code="ms-MY",
                name="ms-MY-Wavenet-A",
                ssml_gender=texttospeech.SsmlVoiceGender.MALE
            )
            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.LINEAR16,
                sample_rate_hertz=16000
            )
            
            # Generate audio
            response = client.synthesize_speech(
                input=synthesis_input,
                voice=voice,
                audio_config=audio_config
            )
            
            # Save audio file
            filepath = f"{self.output_dir}/spoof/spoof_{i:04d}.wav"
            with open(filepath, "wb") as out:
                out.write(response.audio_content)
                
    def generate_bonafide_samples(self, num_samples=200):
        """Extract bonafide samples from FLEURS dataset"""
        # Download FLEURS ms_my dataset
        # Use HuggingFace datasets library
        from datasets import load_dataset
        
        dataset = load_dataset("google/fleurs", "ms_my", split="test")
        
        for i in range(min(num_samples, len(dataset))):
            audio = dataset[i]["audio"]
            filepath = f"{self.output_dir}/bonafide/bonafide_{i:04d}.wav"
            
            # Save audio
            import soundfile as sf
            sf.write(filepath, audio["array"], audio["sampling_rate"])
            
    def apply_telco_augmentation(self):
        """Apply telco codec simulation to all samples"""
        from preprocessing import AudioPreprocessor
        preprocessor = AudioPreprocessor()
        
        for split in ["spoof", "bonafide"]:
            path = f"{self.output_dir}/{split}"
            for file in os.listdir(path):
                if file.endswith(".wav"):
                    filepath = f"{path}/{file}"
                    audio, sr = librosa.load(filepath, sr=16000)
                    augmented = preprocessor.simulate_telco_codec(audio)
                    
                    # Save augmented version
                    import soundfile as sf
                    sf.write(filepath, augmented, 16000)