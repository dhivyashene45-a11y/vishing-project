"""
Makes the two test files for "Simulated AI caller" and checks them with the VoIP threshold.

Files are picked by rule (first speaker, sorted names), not by score:
  real.wav  one real speaker from the ASVspoof test set, no codec
  ai.wav    AI copies of the same speaker, no codec
The check feeds 2 s at a time through the same code as a live call. It has no Opus or network
effects, so a real call can give a different result.

  python make_voip_samples.py
"""
import csv
from pathlib import Path

import numpy as np
import soundfile as sf

from app.models.wav2vec2_model import StreamingSession, get_shared_detector

OUT = Path(__file__).resolve().parent.parent / "mobile_app" / "assets" / "voip_samples"
SR, SECONDS = 16000, 60


def build(rows):
    parts, total = [], 0
    for r in sorted(rows, key=lambda r: r["utterance_id"]):
        wav, sr = sf.read(r["audio_path"], dtype="float32")
        assert sr == SR
        parts += [wav, np.zeros(SR // 4, dtype=np.float32)]
        total += len(wav) + SR // 4
        if total >= SECONDS * SR:
            break
    return np.concatenate(parts)[:SECONDS * SR]


def check(audio):
    s = StreamingSession(get_shared_detector(), channel="voip")
    for i in range(0, len(audio), 2 * SR):
        s.add_chunk(audio[i:i + 2 * SR])
    r = s.summary()
    print(f"   {len(audio) / SR:.0f} s | alert: {r['ever_alerted']} at {r['alert_time_seconds']} s of audio"
          f" | peak risk {r['peak_risk_score']}")
    print("   risks:", [x["risk"] for x in r["risk_timeline"]])


def main():
    rows = [r for r in csv.DictReader(open("data/splits_v3/test.csv", encoding="utf-8-sig"))
            if r["source"] == "ASVspoof2021LA" and r["codec"] == "none"]
    OUT.mkdir(parents=True, exist_ok=True)
    for speaker in sorted({r["speaker_id"] for r in rows}):
        real = [r for r in rows if r["speaker_id"] == speaker and r["label"] == "bonafide"]
        fake = [r for r in rows if r["speaker_id"] == speaker and r["label"] == "spoof"]
        if len(real) >= 5 and len(fake) >= 5:
            break
    else:
        raise SystemExit("No speaker has enough files.")
    print("Speaker:", speaker, "| AI methods:", sorted({r["attack_id"] for r in fake}))
    for name, part in (("real", real), ("ai", fake)):
        audio = build(part)
        sf.write(OUT / f"{name}.wav", audio, SR, subtype="PCM_16")
        print(f"{name}.wav")
        check(audio)


if __name__ == "__main__":
    main()
