"""
make_playlists.py - build two long audio files from TEST-split clips, to replay through
phone calls while the app records (on-device data collection for model v3).

  data/playlists/real_playlist_XX.wav  - bona fide (human) clips
  data/playlists/fake_playlist_XX.wav  - spoof (AI / TTS) clips

Each playlist is ~2-3 minutes: clips separated by 1 s of silence, loudness-normalised.
Clips come from ASVspoof test split (data/splits/test.csv) + FoR testing folder,
never from training data.

Usage (one line, from backend folder):
  python make_playlists.py --n-playlists 5 --clips-per-playlist 40
"""
import argparse, csv, math, random
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SR = 16000


def load(p):
    x, sr = sf.read(str(p), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        g = math.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    peak = np.abs(x).max() + 1e-9
    return (x / peak * 0.7).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asv-test", default="data/splits/test.csv")
    ap.add_argument("--for-test", default="data/raw/for_dataset/testing")
    ap.add_argument("--out-dir", default="data/playlists")
    ap.add_argument("--n-playlists", type=int, default=5, help="playlists per class")
    ap.add_argument("--clips-per-playlist", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)

    pools = {"real": [], "fake": []}
    with open(a.asv_test, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            pools["real" if r["label"] == "bonafide" else "fake"].append(r["audio_path"])
    for cls in ("real", "fake"):
        d = Path(a.for_test) / cls
        pools[cls] += [str(p) for p in d.rglob("*") if p.suffix.lower() in (".wav", ".flac")]
        rng.shuffle(pools[cls])
        print(f"{cls}: {len(pools[cls])} test clips available")

    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    gap = np.zeros(SR, dtype=np.float32)
    manifest = []
    for cls in ("real", "fake"):
        it = iter(pools[cls])
        for k in range(a.n_playlists):
            parts, used = [], []
            while len(used) < a.clips_per_playlist:
                try:
                    p = next(it)
                except StopIteration:
                    break
                try:
                    parts += [load(p), gap]; used.append(p)
                except Exception:
                    continue
            if not parts:
                break
            name = out / f"{cls}_playlist_{k + 1:02d}.wav"
            audio = np.concatenate(parts)
            sf.write(str(name), audio, SR, subtype="PCM_16")
            manifest += [{"playlist": name.name, "label": cls, "clip": u} for u in used]
            print(f"  {name}  ({len(used)} clips, {len(audio) / SR / 60:.1f} min)")
    with open(out / "playlist_manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["playlist", "label", "clip"]); w.writeheader(); w.writerows(manifest)
    print(f"Manifest: {out / 'playlist_manifest.csv'}")


if __name__ == "__main__":
    main()
