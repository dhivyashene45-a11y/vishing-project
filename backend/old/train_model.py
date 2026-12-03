import torch
import torchaudio
from transformers import (
    Wav2Vec2ForSequenceClassification,
    Wav2Vec2Processor,
    TrainingArguments,
    Trainer
)
from datasets import load_dataset, Audio, DatasetDict
import numpy as np
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
import os
from pathlib import Path

class VishingModelTrainer:
    def __init__(self, model_name="facebook/wav2vec2-base-960h"):
        self.model_name = model_name
        self.processor = Wav2Vec2Processor.from_pretrained(model_name)
        self.model = Wav2Vec2ForSequenceClassification.from_pretrained(
            model_name,
            num_labels=2,
            ignore_mismatched_sizes=True
        )
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model.to(self.device)
    
    def load_datasets(self, data_path):
        """Load processed datasets"""
        # Load from processed directory
        processed_path = Path(data_path) / "processed"
        
        datasets = DatasetDict()
        
        for split in ["train", "val", "test"]:
            for label in ["bonafide", "spoof"]:
                path = processed_path / "asvspoof" / split / label
                if not path.exists():
                    continue
                
                # Load audio files
                audio_files = list(path.glob("*.wav"))
                if audio_files:
                    dataset = load_dataset(
                        "audiofolder",
                        data_dir=str(path),
                        split="train"
                    )
                    # Add label
                    label_id = 0 if label == "bonafide" else 1
                    dataset = dataset.map(lambda x: {"labels": label_id})
                    
                    if split not in datasets:
                        datasets[split] = dataset
                    else:
                        datasets[split] = datasets[split].concatenate(dataset)
        
        return datasets
    
    def preprocess_dataset(self, dataset):
        """Preprocess audio for Wav2Vec2"""
        def preprocess_function(batch):
            audio = batch["audio"]
            inputs = self.processor(
                audio["array"],
                sampling_rate=audio["sampling_rate"],
                return_tensors="pt",
                padding=True
            )
            batch["input_values"] = inputs.input_values[0]
            return batch
        
        dataset = dataset.map(
            preprocess_function,
            remove_columns=dataset.column_names
        )
        return dataset
    
    def train(self, train_dataset, val_dataset):
        """Train the model"""
        training_args = TrainingArguments(
            output_dir="./wav2vec2-finetuned",
            evaluation_strategy="epoch",
            save_strategy="epoch",
            learning_rate=2e-5,
            per_device_train_batch_size=8,
            per_device_eval_batch_size=8,
            num_train_epochs=3,
            weight_decay=0.01,
            logging_dir="./logs",
            logging_steps=50,
            load_best_model_at_end=True,
            metric_for_best_model="accuracy",
            push_to_hub=False,
            fp16=torch.cuda.is_available(),
            report_to="none",
        )
        
        def compute_metrics(eval_pred):
            logits, labels = eval_pred
            predictions = np.argmax(logits, axis=-1)
            probs = np.exp(logits) / np.exp(logits).sum(axis=-1, keepdims=True)
            
            return {
                "accuracy": accuracy_score(labels, predictions),
                "f1": f1_score(labels, predictions, average="weighted"),
                "auc": roc_auc_score(labels, probs[:, 1]) if probs.shape[1] > 1 else 0.5
            }
        
        trainer = Trainer(
            model=self.model,
            args=training_args,
            train_dataset=train_dataset,
            eval_dataset=val_dataset,
            compute_metrics=compute_metrics,
        )
        
        trainer.train()
        trainer.save_model("./wav2vec2-finetuned")
        self.processor.save_pretrained("./wav2vec2-finetuned")
        
        return trainer
    
    def export_to_onnx(self):
        """Export model to ONNX for deployment"""
        import torch.onnx
        
        # Load model
        model = Wav2Vec2ForSequenceClassification.from_pretrained("./wav2vec2-finetuned")
        model.eval()
        
        # Create dummy input
        dummy_input = torch.randn(1, 80000)  # 5 seconds at 16kHz
        
        # Export
        torch.onnx.export(
            model,
            dummy_input,
            "vishing_model.onnx",
            opset_version=14,
            input_names=['input_values'],
            output_names=['logits'],
            dynamic_axes={'input_values': {0: 'batch_size'}}
        )
        print("✅ ONNX export complete")
    
    def run(self, data_path):
        """Full training pipeline"""
        print("🚀 Loading datasets...")
        datasets = self.load_datasets(data_path)
        
        if not datasets:
            print("❌ No datasets found!")
            return
        
        print("📊 Preprocessing datasets...")
        train_dataset = self.preprocess_dataset(datasets["train"])
        val_dataset = self.preprocess_dataset(datasets["val"])
        
        print("🎯 Starting training...")
        trainer = self.train(train_dataset, val_dataset)
        
        print("📦 Exporting to ONNX...")
        self.export_to_onnx()
        
        print("🎉 Training complete!")

if __name__ == "__main__":
    project_root = Path(__file__).parent.parent.parent
    data_path = project_root / "backend" / "data"
    
    trainer = VishingModelTrainer()
    trainer.run(str(data_path))