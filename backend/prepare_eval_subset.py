from pathlib import Path
import pandas as pd

flac_dir = Path(
    r"D:\BACHELOR\vishing-project\backend\data\raw\ASVspoof2021_LA_eval\flac"
)
meta_path = Path(
    r"C:\Users\user\Downloads\LA-keys-full\keys\LA\CM\trial_metadata.txt"
)
out_csv = Path(
    r"D:\BACHELOR\vishing-project\backend\data\processed\eval_subset_1000.csv"
)

cols = [
    "speaker_id",
    "utterance_id",
    "codec",
    "transmission",
    "attack_id",
    "label",
    "trim",
    "phase",
]
df = pd.read_csv(meta_path, sep=r"\s+", names=cols)

df["audio_path"] = df["utterance_id"].apply(
    lambda uid: str(flac_dir / f"{uid}.flac")
)
existing_files = {p.stem for p in flac_dir.glob("*.flac")}
df = df[df["utterance_id"].isin(existing_files)].copy()

print("Matched audio files:", len(df))
print(df["label"].value_counts())

n_per_class = 500
bonafide_sample = df[df["label"] == "bonafide"].sample(
    n=min(n_per_class, (df["label"] == "bonafide").sum()), random_state=42
)
spoof_sample = df[df["label"] == "spoof"].sample(
    n=min(n_per_class, (df["label"] == "spoof").sum()), random_state=42
)

subset = (
    pd.concat([bonafide_sample, spoof_sample])
    .sample(frac=1, random_state=42)
    .reset_index(drop=True)
)
out_csv.parent.mkdir(parents=True, exist_ok=True)
subset.to_csv(out_csv, index=False)
print("Saved subset to:", out_csv)