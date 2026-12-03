from pathlib import Path
from typing import Any
import librosa
import numpy as np
import onnxruntime as ort
from onnxruntime.quantization import QuantType, quantize_dynamic
from optimum.onnxruntime import ORTModelForAudioClassification
import soundfile as sf
from transformers import Wav2Vec2ForSequenceClassification, Wav2Vec2Processor

DEFAULT_FINETUNED_DIR = (
    Path(__file__).resolve().parent.parent.parent / "wav2vec2-finetuned"
)
DEFAULT_CHECKPOINT_DIR = DEFAULT_FINETUNED_DIR / "checkpoint-222"



def build_quantized_wav2vec2_onnx(
    quantized_path: Path,
    model_id: str | Path = DEFAULT_FINETUNED_DIR,
    num_labels: int = 2,
) -> Path:
  """Export a Wav2Vec2 classifier to ONNX and dynamically quantize MatMul ops."""
  models_dir = quantized_path.parent
  models_dir.mkdir(parents=True, exist_ok=True)

  temp_pt_dir = models_dir / "_tmp_wav2vec2_pt"
  temp_onnx_dir = models_dir / "_tmp_wav2vec2_onnx"
  temp_pt_dir.mkdir(parents=True, exist_ok=True)
  temp_onnx_dir.mkdir(parents=True, exist_ok=True)

  pt_model = Wav2Vec2ForSequenceClassification.from_pretrained(
      str(model_id), num_labels=num_labels
  )
  pt_model.eval()
  pt_model.save_pretrained(temp_pt_dir)

  ort_model = ORTModelForAudioClassification.from_pretrained(
      temp_pt_dir, export=True
  )
  ort_model.save_pretrained(temp_onnx_dir)

  raw_onnx_path = temp_onnx_dir / "model.onnx"
  quantize_dynamic(
      model_input=str(raw_onnx_path),
      model_output=str(quantized_path),
      weight_type=QuantType.QUInt8,
      op_types_to_quantize=["MatMul"],
  )
  return quantized_path


class VoiceSpoofDetector:

  def __init__(
      self,
      model_path: str | Path | None = None,
      model_filename: str | None = None,
      processor_name: str | Path = DEFAULT_FINETUNED_DIR,
      source_model_id: str | Path = DEFAULT_FINETUNED_DIR,
      sample_rate: int = 16000,
      threshold: float = 0.5,
      spoof_index: int = 1,
      force_rebuild: bool = False,
  ):
    base_dir = Path(__file__).resolve().parent.parent.parent
    models_dir = base_dir / "models"
    filename = model_filename or "vishing_model_quantized.onnx"
    self.model_path = Path(model_path) if model_path else (models_dir / filename)
    self.sample_rate = int(sample_rate)
    self.threshold = float(threshold)
    self.spoof_index = int(spoof_index)

    if (
        force_rebuild
        or not self.model_path.exists()
        or self.model_path.stat().st_size == 0
    ):
      build_quantized_wav2vec2_onnx(
          self.model_path, model_id=source_model_id, num_labels=2
      )

    processor_source = (
        str(self.model_path.parent)
        if (self.model_path.parent / "preprocessor_config.json").exists()
        else str(processor_name)
    )
    self.processor: Any = Wav2Vec2Processor.from_pretrained(processor_source)
    self.session = ort.InferenceSession(
        str(self.model_path), providers=["CPUExecutionProvider"]
    )
    self.input_name = self.session.get_inputs()[0].name

  @staticmethod
  def _softmax(logits: np.ndarray) -> np.ndarray:
    arr = np.asarray(logits, dtype=np.float32)
    shifted = arr - np.max(arr, axis=-1, keepdims=True)
    exp_vals = np.exp(shifted)
    return exp_vals / np.sum(exp_vals, axis=-1, keepdims=True)

  def _decode_audio(self, audio_path: str | Path) -> tuple[np.ndarray, int]:
    path_str = str(audio_path)
    try:
      waveform, sr = sf.read(path_str, dtype="float32")
      return np.asarray(waveform, dtype=np.float32), int(sr)
    except Exception:
      waveform, sr = librosa.load(path_str, sr=None, mono=False)
      arr = np.asarray(waveform, dtype=np.float32)
      if arr.ndim > 1:
        arr = arr.T
      return arr, int(sr)

  def predict_from_array(
      self, waveform: np.ndarray, sample_rate: int | None = None
  ) -> dict:
    sr = int(sample_rate) if sample_rate is not None else self.sample_rate
    audio = np.asarray(waveform, dtype=np.float32).squeeze()
    if audio.ndim > 1:
      audio = np.mean(audio, axis=-1)

    if sr != self.sample_rate:
      audio = librosa.resample(audio, orig_sr=sr, target_sr=self.sample_rate)
      sr = self.sample_rate

    inputs = self.processor(
        audio, sampling_rate=sr, return_tensors="np", padding=True
    )
    input_values = np.asarray(inputs["input_values"], dtype=np.float32)

    raw_output = self.session.run(None, {self.input_name: input_values})[0]
    logits = np.asarray(raw_output, dtype=np.float32)
    probs = self._softmax(logits)[0]

    if len(probs) > 1:
      bonafide_idx = 0 if self.spoof_index == 1 else 1
      spoof_prob = float(probs[self.spoof_index])
      human_prob = float(probs[bonafide_idx])
    else:
      spoof_prob = float(probs[0])
      human_prob = float(1.0 - spoof_prob)

    is_spoof = spoof_prob >= self.threshold
    confidence = spoof_prob if is_spoof else human_prob

    return {
        "is_spoof": is_spoof,
        "spoof_probability": spoof_prob,
        "human_probability": human_prob,
        "verdict": "SPOOF" if is_spoof else "BONAFIDE",
        "confidence": confidence,
    }

  def predict(self, audio_path: str | Path) -> dict:
    waveform, sr = self._decode_audio(audio_path)
    return self.predict_from_array(waveform, sample_rate=sr)


if __name__ == "__main__":
  default_out = (
      Path(__file__).resolve().parent.parent.parent
      / "models"
      / "vishing_model_quantized.onnx"
  )
  out = build_quantized_wav2vec2_onnx(
      default_out, model_id=DEFAULT_FINETUNED_DIR
  )
  print(f"✅ Quantized ONNX model saved to: {out} ({out.stat().st_size} bytes)")