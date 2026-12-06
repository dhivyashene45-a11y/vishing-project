"""
train_spoof_detector.py - Step 2: fine-tune wav2vec 2.0 to classify a caller's voice as
bona fide (real human) or spoof (synthetic / voice-cloned / TTS).

Model
  facebook/wav2vec2-base (95M params) -> projector 768->256 -> mean pooling -> linear 256->2
  Label mapping is fixed and saved in config.json:  0 = bonafide, 1 = spoof

Fixes for the failed first run (loss stuck at 0.693, head weights never moved)
  * Separate, larger learning rate for the classifier head (1e-3) vs backbone (2e-5)
  * Balanced sampling so each batch is ~50/50 real vs fake
  * Enough optimisation steps (thousands, not 222) with warm-up + linear decay
  * Sanity check that loss actually falls; warns early if it does not
  * Named labels in config (no more LABEL_0 / LABEL_1 guessing)

Robustness for real phone calls
  * Leading/trailing silence trimmed (removes the ASVspoof "silence shortcut")
  * Telephone channel simulation: 16k -> 8k -> band-pass 300-3400 Hz -> optional G.711 mu-law -> 16k
  * Additive noise at random SNR
  * Repeat-padding instead of zero-padding

Evaluation (every --eval-every steps on the dev set)
  AUC-ROC, EER (+ threshold), accuracy / F1 / confusion matrix at the EER threshold.
  Best checkpoint = lowest dev EER. Threshold is calibrated on DEV, then reported on TEST.

Outputs (in --out-dir):
  best/                 model + preprocessor_config.json (load this folder directly)
  calibration.json      threshold, spoof_index, preprocessing settings (used by the backend)
  history.csv           training curve for thesis plots
  test_metrics.json     final held-out results, incl. per-codec and per-attack breakdown

Usage (one line, from backend folder, inside venv):
  python train_spoof_detector.py --train-csv data\\splits\\train.csv --dev-csv data\\splits\\dev.csv --test-csv data\\splits\\test.csv --out-dir models\\spoof_w2v2
"""
import argparse, csv, json, math, os, random, time
from collections import defaultdict

import numpy as np
import soundfile as sf
import torch
import torch.nn as nn
from scipy.signal import butter, resample_poly, sosfilt
from sklearn.metrics import confusion_matrix, f1_score, roc_auc_score, roc_curve
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from transformers import (Wav2Vec2FeatureExtractor, Wav2Vec2ForSequenceClassification,
                          get_linear_schedule_with_warmup)

SR = 16000
LABEL2ID = {"bonafide": 0, "spoof": 1}
ID2LABEL = {0: "bonafide", 1: "spoof"}


# --------------------------------------------------------------------------- audio utils
def load_audio(path):
    x, sr = sf.read(path, dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        g = math.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    return x


def trim_silence(x, top_db=35.0, frame=400, hop=160):
    """Remove leading/trailing frames quieter than (peak - top_db)."""
    if len(x) < frame:
        return x
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    rms = np.sqrt((x[idx] ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms / (rms.max() + 1e-12) + 1e-12)
    voiced = np.where(db > -top_db)[0]
    if len(voiced) == 0:
        return x
    s, e = voiced[0] * hop, min(len(x), voiced[-1] * hop + frame)
    return x[s:e] if e - s > SR // 4 else x


def repeat_pad(x, n):
    if len(x) >= n:
        return x[:n]
    reps = int(np.ceil(n / max(1, len(x))))
    return np.tile(x, reps)[:n]


def normalize(x):
    """Identical to Wav2Vec2FeatureExtractor(do_normalize=True)."""
    return (x - x.mean()) / np.sqrt(x.var() + 1e-7)


_SOS_TEL = butter(4, [300, 3400], btype="bandpass", fs=8000, output="sos")


def telephone_channel(x, rng):
    y = resample_poly(x, 1, 2)                 # 16 kHz -> 8 kHz (narrowband)
    y = sosfilt(_SOS_TEL, y)                   # telephone band 300-3400 Hz
    if rng.random() < 0.5:                     # G.711 mu-law 8-bit companding
        peak = np.abs(y).max() + 1e-9
        z = np.clip(y / peak, -1, 1)
        mu = 255.0
        c = np.sign(z) * np.log1p(mu * np.abs(z)) / np.log1p(mu)
        c = np.round((c + 1) / 2 * mu) / mu * 2 - 1
        y = np.sign(c) * ((1 + mu) ** np.abs(c) - 1) / mu * peak
    return resample_poly(y, 2, 1).astype(np.float32)[: len(x)]


def opus_channel(x, rng):
    """Opus encode/decode (libsndfile) at about 12-32 kbps, like a VoIP call."""
    import io
    level = float(rng.uniform(0.88, 0.97))           # higher = smaller file = lower bitrate
    buf = io.BytesIO()
    try:
        sf.write(buf, np.clip(x, -1, 1), SR, format="OGG", subtype="OPUS", compression_level=level)
        buf.seek(0)
        y = sf.read(buf, dtype="float32")[0]
    except Exception:
        return x
    return repeat_pad(y, len(x)).astype(np.float32)


_SOS_LP = {fc: butter(6, fc, btype="lowpass", fs=SR, output="sos") for fc in (3400, 4000, 5000, 6000, 7000)}


def low_level_channel(x, rng):
    """Like the received call audio: quiet speech (-50..-25 dBFS) over a noise floor (-80..-60 dBFS),
    often muffled (low-pass 3.4-7 kHz). The model scales every window, so this mainly lowers the
    speech-to-noise range, which was 26 dB in the real call instead of about 48 dB."""
    if rng.random() < 0.5:
        x = sosfilt(_SOS_LP[int(rng.choice(list(_SOS_LP)))], x).astype(np.float32)
    rms = np.sqrt((x ** 2).mean()) + 1e-9
    x = x * (10 ** (rng.uniform(-50, -25) / 20) / rms)
    floor = 10 ** (rng.uniform(-80, -60) / 20)
    noise = rng.standard_normal(len(x)).astype(np.float32)
    if rng.random() < 0.5:                                # pinkish noise, like a phone microphone
        noise = np.cumsum(noise)
        noise = noise - np.convolve(noise, np.ones(64) / 64, "same")
        noise /= np.sqrt((noise ** 2).mean()) + 1e-9
    return (x + floor * noise).astype(np.float32)


def add_noise(x, rng, snr_lo=10, snr_hi=40):
    snr = rng.uniform(snr_lo, snr_hi)
    p = (x ** 2).mean() + 1e-12
    return (x + rng.normal(0, np.sqrt(p / 10 ** (snr / 10)), size=x.shape)).astype(np.float32)


# --------------------------------------------------------------------------- data
def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    pcol = next(c for c in rows[0] if c.lower() in ("audio_path", "path", "filepath", "file_path"))
    out = []
    for r in rows:
        lab = r["label"].strip().lower()
        if lab in LABEL2ID:
            r["_path"], r["_y"] = r[pcol], LABEL2ID[lab]
            out.append(r)
    return out


# Audio that already went through a real channel (Agora) gets no simulated codec on top.
# The batch clips were injected digitally and skipped the phone microphone, so they can still get
# the quiet / muffled augmentation (--aug-low-agora) to look like a live call held at the ear.
REAL_CHANNEL_SOURCES = {"AgoraVoIP"}


class SpoofDataset(Dataset):
    def __init__(self, rows, seconds, train, aug_tel=0.5, aug_noise=0.3, trim_db=35.0, seed=0,
                 aug_opus=0.0, aug_low=0.0, aug_low_agora=0.0):
        self.rows, self.n, self.train = rows, int(seconds * SR), train
        self.aug_tel, self.aug_noise, self.trim_db = aug_tel, aug_noise, trim_db
        self.aug_opus, self.aug_low, self.aug_low_agora = aug_opus, aug_low, aug_low_agora
        self.seed = seed

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        rng = np.random.default_rng() if self.train else np.random.default_rng(self.seed + i)
        try:
            x = load_audio(r["_path"])
            if r.get("start_s"):                        # a window of a longer file (dev/test)
                x = x[int(float(r["start_s"]) * SR):int(float(r["end_s"]) * SR)]
        except Exception:
            x = np.zeros(self.n, dtype=np.float32) + 1e-4 * rng.standard_normal(self.n).astype(np.float32)
        if self.trim_db > 0:
            x = trim_silence(x, self.trim_db)
        if self.train and len(x) > self.n:
            s = rng.integers(0, len(x) - self.n + 1)
            x = x[s:s + self.n]
        x = repeat_pad(x, self.n)
        if self.train and r.get("source") in REAL_CHANNEL_SOURCES:
            if rng.random() < self.aug_low_agora:
                x = low_level_channel(x, rng)
        elif self.train:
            if rng.random() < self.aug_low:
                x = low_level_channel(x, rng)
            if rng.random() < self.aug_opus:
                x = opus_channel(x, rng)
            elif rng.random() < self.aug_tel:
                x = telephone_channel(x, rng)
            if rng.random() < self.aug_noise:
                x = add_noise(x, rng)
        x = normalize(x.astype(np.float32))
        return torch.from_numpy(x), torch.tensor(r["_y"], dtype=torch.long)


# --------------------------------------------------------------------------- metrics
def eer_midpoint_threshold(y, s, is_probability=True):
    """Threshold where FPR ~= FNR, placed BETWEEN neighbouring scores (not on one sample),
    and centred within the optimal range so it is not fragile when classes separate cleanly."""
    u = np.unique(s)
    cand = np.concatenate([[u[0] - 1e-6], (u[:-1] + u[1:]) / 2, [u[-1] + 1e-6]])
    sb, ss_ = np.sort(s[y == 0]), np.sort(s[y == 1])
    fpr = 1 - np.searchsorted(sb, cand, side="left") / len(sb)    # bonafide >= t
    fnr = np.searchsorted(ss_, cand, side="left") / len(ss_)      # spoof < t
    d = np.abs(fpr - fnr)
    best = np.where(d <= d.min() + 1e-12)[0]
    t = float(cand[best[len(best) // 2]])
    # Only probabilities are limited to 0..1. Log-odds can be any number.
    return min(max(t, 0.0), 1.0) if is_probability else t


def compute_metrics(y, s, threshold=None):
    y, s = np.asarray(y), np.asarray(s)
    out = {"n": int(len(y))}
    if len(np.unique(y)) < 2:
        return out
    fpr, tpr, thr = roc_curve(y, s)
    fnr = 1 - tpr
    k = np.nanargmin(np.abs(fnr - fpr))
    eer_thr = eer_midpoint_threshold(y, s)
    t = eer_thr if threshold is None else threshold
    pred = (s >= t).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    out.update({
        "auc": float(roc_auc_score(y, s)),
        "eer": float((fpr[k] + fnr[k]) / 2),
        "eer_threshold": eer_thr,
        "threshold_used": float(t),
        "accuracy": float((pred == y).mean()),
        "f1_spoof": float(f1_score(y, pred, zero_division=0)),
        "false_positive_rate": float(fp / max(1, fp + tn)),   # real voice flagged as spoof
        "false_negative_rate": float(fn / max(1, fn + tp)),   # spoof missed
        "confusion_matrix[[tn,fp],[fn,tp]]": [[int(tn), int(fp)], [int(fn), int(tp)]],
    })
    return out


@torch.no_grad()
def predict(model, loader, device, amp):
    model.eval()
    ys, ss, gaps = [], [], []
    for x, y in loader:
        x = x.to(device)
        with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=amp):
            logits = model(input_values=x).logits.float()
        ss += torch.softmax(logits, -1)[:, 1].cpu().tolist()
        gaps += (logits[:, 1] - logits[:, 0]).abs().cpu().tolist()
        ys += y.tolist()
    model.train()
    return np.array(ys), np.array(ss), float(np.mean(gaps))


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-csv", required=True)
    ap.add_argument("--dev-csv", required=True)
    ap.add_argument("--test-csv", default=None)
    ap.add_argument("--base-model", default="facebook/wav2vec2-base")
    ap.add_argument("--out-dir", default="models/spoof_w2v2")
    ap.add_argument("--seconds", type=float, default=4.0, help="clip length fed to the model")
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--batch-size", type=int, default=4, help="per step; 4 fits a 4 GB GPU with fp16")
    ap.add_argument("--grad-accum", type=int, default=4, help="effective batch = batch-size x grad-accum")
    ap.add_argument("--lr", type=float, default=2e-5, help="backbone (transformer) learning rate")
    ap.add_argument("--head-lr", type=float, default=1e-3, help="projector + classifier learning rate")
    ap.add_argument("--weight-decay", type=float, default=0.01)
    ap.add_argument("--warmup-ratio", type=float, default=0.1)
    ap.add_argument("--eval-every", type=int, default=250, help="optimizer steps between dev evaluations")
    ap.add_argument("--patience", type=int, default=6, help="evals without dev-EER improvement before stopping")
    ap.add_argument("--freeze-transformer-steps", type=int, default=0,
                    help="optionally train only the head for N steps first")
    ap.add_argument("--aug-telephone", type=float, default=0.5)
    ap.add_argument("--aug-noise", type=float, default=0.3)
    ap.add_argument("--aug-opus", type=float, default=0.0, help="v4: Opus codec on dataset audio")
    ap.add_argument("--aug-low", type=float, default=0.0, help="v4: quiet, muffled speech over a noise floor")
    ap.add_argument("--aug-low-agora", type=float, default=0.0,
                    help="v4: the same on Agora batch clips (injected digitally, no phone microphone)")
    ap.add_argument("--trim-db", type=float, default=35.0, help="0 disables silence trimming")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-amp", action="store_true")
    ap.add_argument("--grad-checkpointing", action="store_true", help="saves VRAM, ~20%% slower")
    ap.add_argument("--max-steps", type=int, default=0, help="debug: stop after N optimizer steps")
    a = ap.parse_args()

    random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    amp = device.type == "cuda" and not a.no_amp
    print(f"Device: {device} {'(' + torch.cuda.get_device_name(0) + ')' if device.type == 'cuda' else ''} | AMP fp16: {amp}")
    if device.type == "cpu":
        print("WARNING: training on CPU will be very slow. Check: python -c \"import torch;print(torch.cuda.is_available())\"")

    os.makedirs(a.out_dir, exist_ok=True)
    tr_rows, dv_rows = read_rows(a.train_csv), read_rows(a.dev_csv)
    n_tr = np.bincount([r["_y"] for r in tr_rows], minlength=2)
    n_dv = np.bincount([r["_y"] for r in dv_rows], minlength=2)
    print(f"Train: {len(tr_rows)} (bonafide={n_tr[0]}, spoof={n_tr[1]}) | Dev: {len(dv_rows)} (bonafide={n_dv[0]}, spoof={n_dv[1]})")
    if min(n_tr) == 0 or min(n_dv) == 0:
        raise SystemExit("Both classes must be present in train and dev.")

    # Balanced sampler: each class drawn with equal probability.
    w = np.array([1.0 / n_tr[r["_y"]] for r in tr_rows])
    sampler = WeightedRandomSampler(torch.tensor(w, dtype=torch.double), num_samples=len(tr_rows), replacement=True)
    tr_ds = SpoofDataset(tr_rows, a.seconds, True, a.aug_telephone, a.aug_noise, a.trim_db,
                         aug_opus=a.aug_opus, aug_low=a.aug_low, aug_low_agora=a.aug_low_agora)
    dv_ds = SpoofDataset(dv_rows, a.seconds, False, trim_db=a.trim_db)
    pin = device.type == "cuda"
    tr_dl = DataLoader(tr_ds, batch_size=a.batch_size, sampler=sampler, num_workers=a.workers,
                       pin_memory=pin, drop_last=True, persistent_workers=a.workers > 0)
    dv_dl = DataLoader(dv_ds, batch_size=a.batch_size * 2, shuffle=False, num_workers=a.workers, pin_memory=pin)

    # Model with named labels
    fe = Wav2Vec2FeatureExtractor(feature_size=1, sampling_rate=SR, padding_value=0.0,
                                  do_normalize=True, return_attention_mask=False)
    model = Wav2Vec2ForSequenceClassification.from_pretrained(
        a.base_model, num_labels=2, id2label=ID2LABEL, label2id=LABEL2ID,
        ignore_mismatched_sizes=True)
    model.freeze_feature_encoder()            # CNN encoder frozen (standard for small data / small GPU)
    if a.grad_checkpointing:
        # non-reentrant checkpointing: gradients flow even though the frozen CNN output has no grad
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.to(device)

    head = [p for n, p in model.named_parameters() if p.requires_grad and n.startswith(("projector", "classifier"))]
    body = [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith(("projector", "classifier"))]
    n_trainable = sum(p.numel() for p in head + body)
    print(f"Trainable params: {n_trainable/1e6:.1f}M (head {sum(p.numel() for p in head)/1e3:.0f}K)")
    opt = torch.optim.AdamW([{"params": body, "lr": a.lr}, {"params": head, "lr": a.head_lr}],
                            weight_decay=a.weight_decay)
    steps_per_epoch = max(1, len(tr_dl) // a.grad_accum)
    total = steps_per_epoch * a.epochs if not a.max_steps else a.max_steps
    sched = get_linear_schedule_with_warmup(opt, int(a.warmup_ratio * total), total)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    loss_fn = nn.CrossEntropyLoss()

    cfg = vars(a).copy()
    cfg.update({"train_counts": n_tr.tolist(), "dev_counts": n_dv.tolist(),
                "steps_per_epoch": steps_per_epoch, "total_steps": total, "device": str(device)})
    json.dump(cfg, open(os.path.join(a.out_dir, "train_config.json"), "w"), indent=2)
    print(f"Optimizer steps: {steps_per_epoch}/epoch x {a.epochs} epochs = {total} (effective batch {a.batch_size * a.grad_accum})")

    hist_path = os.path.join(a.out_dir, "history.csv")
    hist = open(hist_path, "w", newline="")
    hw = csv.writer(hist)
    hw.writerow(["step", "epoch", "train_loss", "lr_backbone", "lr_head", "dev_loss", "dev_auc", "dev_eer",
                 "dev_eer_threshold", "dev_acc", "dev_logit_gap", "elapsed_min"])

    def set_body_trainable(flag):
        for p in body:
            p.requires_grad = flag

    if a.freeze_transformer_steps > 0:
        set_body_trainable(False)
        print(f"Head-only warm-up for {a.freeze_transformer_steps} steps")

    best_eer, best_loss, best_step, bad_evals = 1.0, float("inf"), -1, 0
    step, running, n_run, t0 = 0, 0.0, 0, time.time()
    first_losses = []
    model.train()
    stop = False
    for epoch in range(1, a.epochs + 1):
        for i, (x, y) in enumerate(tr_dl):
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=amp):
                logits = model(input_values=x).logits
            loss = loss_fn(logits.float(), y) / a.grad_accum
            scaler.scale(loss).backward()
            running += loss.item() * a.grad_accum; n_run += 1
            if (i + 1) % a.grad_accum:
                continue
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(opt); scaler.update(); opt.zero_grad(set_to_none=True); sched.step()
            step += 1

            if a.freeze_transformer_steps and step == a.freeze_transformer_steps:
                set_body_trainable(True); print("Unfroze transformer")

            if step % 25 == 0:
                avg = running / n_run
                if len(first_losses) < 8:
                    first_losses.append(avg)
                print(f"  ep {epoch} step {step}/{total} loss {avg:.4f} lr {sched.get_last_lr()[0]:.2e}/{sched.get_last_lr()[1]:.2e} "
                      f"| {(time.time() - t0) / 60:.1f} min")
                if step == 200 and avg > 0.68:
                    print("  WARNING: loss still ~0.693 (chance) after 200 steps. Check labels / audio paths / learning rate.")

            if step % a.eval_every == 0 or step == total:
                ys, ss, gap = predict(model, dv_dl, device, amp)
                m = compute_metrics(ys, ss)
                train_loss = running / max(1, n_run); running, n_run = 0.0, 0
                pc = np.clip(ss, 1e-7, 1 - 1e-7)
                dev_loss = float(-np.mean(ys * np.log(pc) + (1 - ys) * np.log(1 - pc)))
                hw.writerow([step, epoch, round(train_loss, 5), sched.get_last_lr()[0], sched.get_last_lr()[1],
                             round(dev_loss, 5), round(m["auc"], 5), round(m["eer"], 5), round(m["eer_threshold"], 5),
                             round(m["accuracy"], 5), round(gap, 4), round((time.time() - t0) / 60, 2)])
                hist.flush()
                print(f"[EVAL step {step}] dev AUC={m['auc']:.4f} EER={m['eer']:.4f} thr={m['eer_threshold']:.4f} "
                      f"acc={m['accuracy']:.4f} loss={dev_loss:.4f} logit_gap={gap:.3f}")
                # best = lowest dev EER; ties broken by lower dev loss
                better = m["eer"] < best_eer - 1e-4 or (abs(m["eer"] - best_eer) <= 1e-4 and dev_loss < best_loss - 1e-4)
                if better:
                    best_eer, best_loss, best_step, bad_evals = m["eer"], dev_loss, step, 0
                    bdir = os.path.join(a.out_dir, "best")
                    model.save_pretrained(bdir); fe.save_pretrained(bdir)
                    calib = {"spoof_index": 1, "id2label": ID2LABEL, "threshold": m["eer_threshold"],
                             "dev_eer": m["eer"], "dev_auc": m["auc"], "dev_loss": dev_loss, "step": step,
                             "sample_rate": SR, "window_seconds": a.seconds, "trim_db": a.trim_db,
                             "normalize": "zero_mean_unit_var", "calibrated_on": os.path.abspath(a.dev_csv)}
                    json.dump(calib, open(os.path.join(a.out_dir, "calibration.json"), "w"), indent=2)
                    print(f"  -> new best (EER {best_eer:.4f}) saved to {bdir}")
                else:
                    bad_evals += 1
                    if bad_evals >= a.patience:
                        print(f"Early stopping: no dev-EER improvement for {a.patience} evals.")
                        stop = True
            if a.max_steps and step >= a.max_steps:
                stop = True
            if stop:
                break
        if stop:
            break
    hist.close()
    print(f"\nTraining done in {(time.time() - t0) / 60:.1f} min. Best dev EER {best_eer:.4f} at step {best_step}.")

    # ---- final test on held-out speakers, using threshold calibrated on dev ----
    if a.test_csv and best_step > 0:
        calib = json.load(open(os.path.join(a.out_dir, "calibration.json")))
        best = Wav2Vec2ForSequenceClassification.from_pretrained(os.path.join(a.out_dir, "best")).to(device)
        te_rows = read_rows(a.test_csv)
        te_dl = DataLoader(SpoofDataset(te_rows, a.seconds, False, trim_db=a.trim_db),
                           batch_size=a.batch_size * 2, num_workers=a.workers)
        ys, ss, gap = predict(best, te_dl, device, amp)
        res = {"overall_at_dev_threshold": compute_metrics(ys, ss, calib["threshold"]),
               "overall_at_0.5": compute_metrics(ys, ss, 0.5)}
        for key in ("source", "codec", "attack_id"):
            if key in te_rows[0]:
                groups = defaultdict(list)
                for r, yy, sc in zip(te_rows, ys, ss):
                    groups[r[key]].append((yy, sc))
                res[f"by_{key}"] = {}
                for g, v in sorted(groups.items()):
                    gy, gs = zip(*v)
                    gy, gs = np.array(gy), np.array(gs)
                    acc = float(((gs >= calib["threshold"]).astype(int) == gy).mean())
                    entry = {"n": len(gy), "accuracy": round(acc, 4)}
                    if len(np.unique(gy)) == 2:
                        entry["eer"] = round(compute_metrics(gy, gs)["eer"], 4)
                    res[f"by_{key}"][g] = entry
        json.dump(res, open(os.path.join(a.out_dir, "test_metrics.json"), "w"), indent=2)
        o = res["overall_at_dev_threshold"]
        print(f"[TEST] n={o['n']} AUC={o['auc']:.4f} EER={o['eer']:.4f} | at dev threshold {calib['threshold']:.4f}: "
              f"acc={o['accuracy']:.4f} F1={o['f1_spoof']:.4f} FPR={o['false_positive_rate']:.4f} FNR={o['false_negative_rate']:.4f}")
        print(f"Saved -> {os.path.join(a.out_dir, 'test_metrics.json')}")
    print(f"\nNext: python export_onnx.py --model-dir {os.path.join(a.out_dir, 'best')} --test-csv {a.test_csv or a.dev_csv}")


if __name__ == "__main__":
    main()