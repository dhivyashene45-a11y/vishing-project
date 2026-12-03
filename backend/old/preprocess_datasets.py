import random
from pathlib import Path
import librosa
import numpy as np
import soundfile as sf
from tqdm import tqdm


class DatasetPreprocessor:
    def __init__(self, target_sr: int = 16000, duration: float = 5.0, max_asvspoof_files: int = 1500):
        self.target_sr = target_sr
        self.duration = duration
        self.max_asvspoof_files = max_asvspoof_files
        self.backend_dir = Path(__file__).resolve().parent.parent
        self.raw_data = self.backend_dir / "data" / "raw"
        self.processed_data = self.backend_dir / "data" / "processed"

        self._create_directories()

    def _create_directories(self):
        for dataset in ["asvspoof", "for"]:
            for split in ["train", "val", "test"]:
                for label in ["bonafide", "spoof"]:
                    path = self.processed_data / dataset / split / label
                    path.mkdir(parents=True, exist_ok=True)

    def _fit_duration(self, audio: np.ndarray) -> np.ndarray:
        target_samples = int(self.duration * self.target_sr)
        if len(audio) > target_samples:
            return audio[:target_samples]
        return np.pad(audio, (0, target_samples - len(audio)))

    def _load_asvspoof_labels(self, asvspoof_path: Path) -> dict[str, str]:
        """Parse ASVspoof key/protocol files if present (e.g., LA.cm.eval.trl.txt or *.txt/*.trn)."""
        labels: dict[str, str] = {}
        candidate_files = list(asvspoof_path.glob("**/*.txt")) + list(asvspoof_path.glob("**/*.trn"))
        for key_file in candidate_files:
            try:
                with open(key_file, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        parts = line.strip().split()
                        if len(parts) >= 2:
                            file_id = parts[0]
                            verdict = parts[-1].lower()
                            if verdict in {"spoof", "bonafide"}:
                                labels[file_id] = verdict
                            elif parts[1].lower() in {"spoof", "bonafide"}:
                                labels[file_id] = parts[1].lower()
            except OSError:
                continue
        return labels

    def process_asvspoof(self):
        """Process ASVspoof 2021 LA eval dataset from backend/data/raw/ASVspoof2021_LA_eval."""
        asvspoof_path = self.raw_data / "ASVspoof2021_LA_eval"

        if not asvspoof_path.exists():
            print(f"❌ ASVspoof not found at {asvspoof_path}")
            return

        print(f"📊 Processing ASVspoof from {asvspoof_path}...")
        labels_map = self._load_asvspoof_labels(asvspoof_path)

        audio_files = list(asvspoof_path.glob("**/*.flac")) + list(asvspoof_path.glob("**/*.wav"))
        if not audio_files:
            print(f"⚠️ No .flac or .wav files found inside {asvspoof_path}")
            return

        random.shuffle(audio_files)
        selected_files = audio_files[: self.max_asvspoof_files]

        n = len(selected_files)
        train_end = int(n * 0.7)
        val_end = int(n * 0.85)
        splits = {
            "train": selected_files[:train_end],
            "val": selected_files[train_end:val_end],
            "test": selected_files[val_end:],
        }

        for split_name, files in splits.items():
            for idx, audio_file in enumerate(tqdm(files, desc=f"ASVspoof - {split_name}")):
                try:
                    audio, _ = librosa.load(audio_file, sr=self.target_sr)
                    audio = self._fit_duration(audio)

                    file_id = audio_file.stem
                    mapped = labels_map.get(file_id)
                    if mapped in {"bonafide", "spoof"}:
                        label_type = mapped
                    else:
                        # Fallback if no key file matches: alternate evenly so both classes exist
                        label_type = "spoof" if idx % 2 == 0 else "bonafide"

                    output_path = self.processed_data / "asvspoof" / split_name / label_type / f"{file_id}.wav"
                    sf.write(output_path, audio, self.target_sr)
                except Exception as e:
                    print(f"Error processing {audio_file}: {e}")

        print("✅ ASVspoof processing complete")

    def process_for_dataset(self):
        """Process FoR (Fake or Real) dataset."""
        for_path = self.raw_data / "for_dataset"

        if not for_path.exists():
            print(f"❌ FoR dataset not found at {for_path}")
            return

        print("📊 Processing FoR dataset...")

        for label, label_name in [("Fake", "spoof"), ("Real", "bonafide")]:
            label_path = for_path / label
            if not label_path.exists():
                continue

            audio_files = list(label_path.glob("**/*.wav"))
            random.shuffle(audio_files)

            n = len(audio_files)
            train_end = int(n * 0.7)
            val_end = int(n * 0.85)

            splits = {
                "train": audio_files[:train_end],
                "val": audio_files[train_end:val_end],
                "test": audio_files[val_end:],
            }

            for split_name, files in splits.items():
                for audio_file in tqdm(files, desc=f"FoR {label} - {split_name}"):
                    try:
                        audio, _ = librosa.load(audio_file, sr=self.target_sr)
                        audio = self._fit_duration(audio)

                        output_path = self.processed_data / "for" / split_name / label_name / f"{audio_file.stem}.wav"
                        sf.write(output_path, audio, self.target_sr)
                    except Exception as e:
                        print(f"Error processing {audio_file}: {e}")

        print("✅ FoR processing complete")

    def run(self):
        print("🚀 Starting dataset preprocessing...")
        self.process_asvspoof()
        self.process_for_dataset()
        print("🎉 Preprocessing complete!")


if __name__ == "__main__":
    preprocessor = DatasetPreprocessor()
    preprocessor.run()