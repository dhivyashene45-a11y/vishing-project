from pathlib import Path
from typing import Any
import numpy as np
import soundfile as sf
from datasets import Dataset, concatenate_datasets
from sklearn.metrics import accuracy_score, f1_score
from transformers import (
    Trainer,
    TrainingArguments,
    Wav2Vec2ForSequenceClassification,
    Wav2Vec2Processor,
)


class Wav2Vec2Trainer:
    def __init__(
        self,
        model_name: str = "facebook/wav2vec2-base-960h",
        freeze_encoder: bool = True,
    ):
        self.model_name = model_name
        self.processor: Any = Wav2Vec2Processor.from_pretrained(model_name)
        self.model = Wav2Vec2ForSequenceClassification.from_pretrained(
            model_name,
            num_labels=2,
            ignore_mismatched_sizes=True,
        )
        if freeze_encoder:
            self.model.freeze_feature_encoder()

    def prepare_split_dataset(
        self,
        split_dirs: list[Path],
        max_per_class: int | None = None,
    ):
        """Load bonafide (0) and spoof (1) wav files directly using soundfile."""
        parts: list[Dataset] = []

        for split_dir in split_dirs:
            for label_name, label_id in [("bonafide", 0), ("spoof", 1)]:
                label_dir = split_dir / label_name
                if not label_dir.exists():
                    continue

                wav_files = sorted(label_dir.glob("*.wav"))
                if max_per_class is not None:
                    wav_files = wav_files[:max_per_class]
                if not wav_files:
                    continue

                input_values_list: list[np.ndarray] = []
                labels_list: list[int] = []

                for wav_path in wav_files:
                    audio, sr = sf.read(wav_path, dtype="float32")
                    if audio.ndim > 1:
                        audio = np.mean(audio, axis=-1)

                    processed = self.processor(
                        audio,
                        sampling_rate=sr,
                        return_tensors="np",
                        padding=True,
                    )
                    input_values_list.append(processed.input_values[0].astype(np.float32))
                    labels_list.append(label_id)

                if input_values_list:
                    parts.append(
                        Dataset.from_dict(
                            {
                                "input_values": input_values_list,
                                "labels": labels_list,
                            }
                        )
                    )

        if not parts:
            checked = ", ".join(str(p) for p in split_dirs)
            raise FileNotFoundError(
                f"No .wav files found in bonafide/spoof folders under: {checked}"
            )

        return concatenate_datasets(parts).shuffle(seed=42)

    def train(self, train_dataset, val_dataset, output_dir: str = "./wav2vec2-finetuned"):
        training_args = TrainingArguments(
            output_dir=output_dir,
            eval_strategy="epoch",
            save_strategy="epoch",
            learning_rate=3e-5,
            per_device_train_batch_size=8,
            per_device_eval_batch_size=8,
            num_train_epochs=6,
            weight_decay=0.01,
            logging_dir="./logs",
            logging_steps=10,
            load_best_model_at_end=True,
            metric_for_best_model="accuracy",
            report_to="none",
        )

        def compute_metrics(eval_pred):
            logits, labels = eval_pred
            predictions = np.argmax(logits, axis=-1)
            return {
                "accuracy": accuracy_score(labels, predictions),
                "f1": f1_score(labels, predictions, average="weighted"),
            }

        trainer = Trainer(
            model=self.model,
            args=training_args,
            train_dataset=train_dataset,
            eval_dataset=val_dataset,
            compute_metrics=compute_metrics,
        )

        trainer.train()
        trainer.save_model(output_dir)
        self.processor.save_pretrained(output_dir)
        return trainer


if __name__ == "__main__":
    backend_dir = Path(__file__).resolve().parent.parent
    processed_dir = backend_dir / "data" / "processed"

    train_splits = [
        processed_dir / "asvspoof" / "train",
        processed_dir / "for" / "train",
    ]
    val_splits = [
        processed_dir / "asvspoof" / "val",
        processed_dir / "for" / "val",
    ]

    trainer = Wav2Vec2Trainer(freeze_encoder=True)
    train_ds = trainer.prepare_split_dataset(train_splits, max_per_class=None)
    val_ds = trainer.prepare_split_dataset(val_splits, max_per_class=None)
    trainer.train(
        train_ds,
        val_ds,
        output_dir=str(backend_dir / "wav2vec2-finetuned"),
    )