"""
export_onnx.py - Step 3: export the trained model to ONNX (FP32 + INT8) and VERIFY that
the ONNX models give the same scores as PyTorch before you put them in the backend.

Usage (one line, from backend folder):
  python export_onnx.py --model-dir models\\spoof_w2v2\\best --test-csv data\\splits\\test.csv
Outputs (next to the model, in ../onnx/):
  model_fp32.onnx, model_int8.onnx, calibration.json, export_report.json
"""
import argparse, json, os, shutil

import numpy as np
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
import onnxruntime as ort
from transformers import Wav2Vec2ForSequenceClassification

from train_spoof_detector import SR, SpoofDataset, compute_metrics, read_rows


class Wrapper(torch.nn.Module):
    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, input_values):
        return self.m(input_values=input_values).logits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--test-csv", required=True)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--n-check", type=int, default=100)
    ap.add_argument("--opset", type=int, default=17)
    a = ap.parse_args()

    out = a.out_dir or os.path.join(os.path.dirname(os.path.abspath(a.model_dir.rstrip("\\/"))), "onnx")
    os.makedirs(out, exist_ok=True)
    calib_src = os.path.join(os.path.dirname(os.path.abspath(a.model_dir.rstrip("\\/"))), "calibration.json")
    calib = json.load(open(calib_src))
    secs = float(calib.get("window_seconds", 4.0))

    model = Wav2Vec2ForSequenceClassification.from_pretrained(a.model_dir).eval()
    print(f"Loaded {a.model_dir} | id2label={model.config.id2label}")
    wrapper = Wrapper(model).eval()
    dummy = torch.randn(1, int(secs * SR))
    fp32 = os.path.join(out, "model_fp32.onnx")
    kwargs = dict(input_names=["input_values"], output_names=["logits"],
                  dynamic_axes={"input_values": {0: "batch", 1: "samples"}, "logits": {0: "batch"}},
                  opset_version=a.opset, do_constant_folding=True)
    try:
        torch.onnx.export(wrapper, (dummy,), fp32, dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(wrapper, (dummy,), fp32, **kwargs)
    print(f"FP32 ONNX -> {fp32} ({os.path.getsize(fp32) / 1e6:.0f} MB)")

    int8 = os.path.join(out, "model_int8.onnx")
    # Quantize only transformer MatMuls, per-channel. Conv (CNN feature encoder) stays FP32,
    # because quantizing the raw-waveform convolutions destroys the fine spectral cues.
    quantize_dynamic(fp32, int8, weight_type=QuantType.QInt8, op_types_to_quantize=["MatMul"],
                     per_channel=True)
    print(f"INT8 ONNX -> {int8} ({os.path.getsize(int8) / 1e6:.0f} MB)")

    # Parity check on real test clips with the training preprocessing
    rows = read_rows(a.test_csv)
    bona = [r for r in rows if r["_y"] == 0][: a.n_check // 2]
    spf = [r for r in rows if r["_y"] == 1][: a.n_check // 2]
    ds = SpoofDataset(bona + spf, secs, train=False, trim_db=calib.get("trim_db", 35.0))
    s_fp32 = ort.InferenceSession(fp32, providers=["CPUExecutionProvider"])
    s_int8 = ort.InferenceSession(int8, providers=["CPUExecutionProvider"])

    def sm(l):
        e = np.exp(l - l.max(-1, keepdims=True)); return (e / e.sum(-1, keepdims=True))[:, 1]

    y, pt, f32, i8 = [], [], [], []
    with torch.no_grad():
        for i in range(len(ds)):
            x, yy = ds[i]
            xn = x.numpy()[None, :]
            pt.append(float(torch.softmax(wrapper(x[None, :]), -1)[0, 1]))
            f32.append(float(sm(s_fp32.run(None, {"input_values": xn})[0])[0]))
            i8.append(float(sm(s_int8.run(None, {"input_values": xn})[0])[0]))
            y.append(int(yy))
    y, pt, f32, i8 = map(np.array, (y, pt, f32, i8))
    rep = {"n": int(len(y)),
           "max_abs_diff_torch_vs_fp32": float(np.abs(pt - f32).max()),
           "max_abs_diff_torch_vs_int8": float(np.abs(pt - i8).max()),
           "torch": compute_metrics(y, pt, calib["threshold"]),
           "onnx_fp32": compute_metrics(y, f32, calib["threshold"]),
           "onnx_int8": compute_metrics(y, i8, calib["threshold"])}
    for k in ("torch", "onnx_fp32", "onnx_int8"):
        m = rep[k]
        print(f"  {k:9s} AUC={m.get('auc', float('nan')):.4f} EER={m.get('eer', float('nan')):.4f} acc@thr={m.get('accuracy', float('nan')):.4f}")
    print(f"  max |torch - fp32| = {rep['max_abs_diff_torch_vs_fp32']:.6f} | max |torch - int8| = {rep['max_abs_diff_torch_vs_int8']:.4f}")
    int8_ok = (rep["onnx_int8"].get("eer", 1) <= rep["onnx_fp32"].get("eer", 0) + 0.02
               and rep["onnx_int8"].get("accuracy", 0) >= rep["onnx_fp32"].get("accuracy", 1) - 0.02)
    rep["recommended_model"] = "model_int8.onnx" if int8_ok else "model_fp32.onnx"
    if not int8_ok:
        print("  NOTE: INT8 loses >2% EER/accuracy - use model_fp32.onnx in the backend.")

    shutil.copy(calib_src, os.path.join(out, "calibration.json"))
    json.dump(rep, open(os.path.join(out, "export_report.json"), "w"), indent=2)
    print(f"\nDone. For main.py use:\n  {os.path.join(out, rep['recommended_model'])}\n  {os.path.join(out, 'calibration.json')}")


if __name__ == "__main__":
    main()