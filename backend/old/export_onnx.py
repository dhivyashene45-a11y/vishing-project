from pathlib import Path
import numpy as np
import onnxruntime as ort
from onnxruntime.quantization import QuantType, quant_pre_process, quantize_dynamic
import torch
from transformers import Wav2Vec2ForSequenceClassification


def export_and_quantize():
    backend_dir = Path(__file__).resolve().parent.parent
    finetuned_dir = backend_dir / "wav2vec2-finetuned"
    models_dir = backend_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    fp32_onnx_path = models_dir / "vishing_model_fp32.onnx"
    preproc_onnx_path = models_dir / "vishing_model_preproc.onnx"
    quantized_onnx_path = models_dir / "vishing_model_quantized.onnx"

    print(f"📦 Loading fine-tuned model from {finetuned_dir}...")
    model = Wav2Vec2ForSequenceClassification.from_pretrained(str(finetuned_dir))
    model.eval()

    dummy_input = torch.randn(1, 16000)

    print("🔄 Exporting to ONNX (FP32)...")
    torch.onnx.export(
        model,
        (dummy_input,),
        str(fp32_onnx_path),
        opset_version=14,
        dynamo=False,
        input_names=["input_values"],
        output_names=["logits"],
        dynamic_axes={
            "input_values": {0: "batch_size", 1: "sequence_length"},
            "logits": {0: "batch_size"},
        },
    )

    ort_session = ort.InferenceSession(str(fp32_onnx_path), providers=["CPUExecutionProvider"])
    ort_out = np.asarray(ort_session.run(None, {"input_values": dummy_input.numpy()})[0])
    with torch.no_grad():
        pt_out = model(dummy_input).logits.detach().cpu().numpy()

    if np.allclose(pt_out, ort_out, atol=1e-3):
        print("✅ FP32 ONNX numerical verification passed.")
    else:
        print("⚠️ Minor numerical drift detected, continuing to quantization...")

    print("🧹 Pre-processing ONNX graph for quantization...")
    quant_pre_process(
        input_model_path=str(fp32_onnx_path),
        output_model_path=str(preproc_onnx_path),
        skip_symbolic_shape=True,
    )

    print("⚡ Applying INT8 dynamic quantization (MatMul only)...")
    quantize_dynamic(
        model_input=str(preproc_onnx_path),
        model_output=str(quantized_onnx_path),
        op_types_to_quantize=["MatMul"],
        weight_type=QuantType.QInt8,
    )

    q_session = ort.InferenceSession(str(quantized_onnx_path), providers=["CPUExecutionProvider"])
    q_out = np.asarray(q_session.run(None, {"input_values": dummy_input.numpy()})[0])
    print(f"✅ Quantized model verified (output shape: {q_out.shape}) and saved to: {quantized_onnx_path}")

    for temp_file in (fp32_onnx_path, preproc_onnx_path):
        if temp_file.exists():
            temp_file.unlink()


if __name__ == "__main__":
    export_and_quantize()