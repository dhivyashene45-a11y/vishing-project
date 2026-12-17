"""Render the Vishing Shield explainer video.

Needs (not part of the project's requirements):  pip install playwright imageio-ffmpeg
Uses the installed Google Chrome and the offline Windows voice (System.Speech), so nothing is sent anywhere.

    python render.py                 # full video -> vishing_shield_explainer.mp4
    python render.py --stills 5,20   # PNG frames at those seconds, for checking
    python render.py --dir workflow --out workflow/vishing_shield_workflow.mp4   # the workflow video
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
SRC = HERE  # folder with scenes.json and index.html (--dir)
FPS = 30
LEAD, GAP, TAIL = 0.6, 0.3, 1.1  # seconds: before the first sentence, between sentences, after the last

# Spoken form where the voice would misread the caption text.
SAY = [("wav2vec2", "wave-to-veck 2"), ("SHA-256", "S H A 256"), ("TAC", "T A C"), ("OTP", "O T P"),
       ("997", "nine nine seven"), ("SIM", "sim"), ("Agora", "Agora")]


def spoken(text: str) -> str:
    for a, b in SAY:
        text = text.replace(a, b)
    return text


def split_sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+", text.strip())


def tts(items: list[tuple[str, Path]], voice: str) -> None:
    """Writes one WAV per sentence with the Windows offline voice."""
    jobs = [{"text": spoken(t), "path": str(p)} for t, p in items]
    jf = Path(tempfile.gettempdir()) / "vs_tts_jobs.json"
    jf.write_text(json.dumps(jobs), encoding="utf-8")
    ps = f"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('{voice}'); $s.Rate = 0
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($j in (Get-Content -Raw -Encoding UTF8 '{jf}' | ConvertFrom-Json)) {{
  $s.SetOutputToWaveFile($j.path, $fmt); $s.Speak($j.text)
}}
$s.Dispose()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def wav_seconds(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def build_timeline(work: Path, voice: str):
    scenes = json.loads((SRC / "scenes.json").read_text(encoding="utf-8"))
    items, plan = [], []
    for si, sc in enumerate(scenes):
        for k, s in enumerate(split_sentences(sc["text"])):
            p = work / f"s{si:02d}_{k}.wav"
            items.append((s, p))
            plan.append((si, s, p))
    tts(items, voice)

    timeline, t = [], 0.0
    for si, sc in enumerate(scenes):
        lt, sents = LEAD, []
        for (i, s, p) in plan:
            if i != si:
                continue
            d = wav_seconds(p)
            sents.append({"text": s, "t0": lt, "t1": lt + d, "wav": str(p)})
            lt += d + GAP
        dur = lt - GAP + TAIL
        timeline.append({"id": sc["id"], "label": sc["label"], "start": t, "dur": dur, "sents": sents})
        t += dur

    # one narration track, sentences placed at their times
    rate = 22050
    total = int(t * rate) + rate
    pcm = bytearray(total * 2)
    for sc in timeline:
        for s in sc["sents"]:
            with wave.open(s["wav"]) as w:
                data = w.readframes(w.getnframes())
            at = int((sc["start"] + s["t0"]) * rate) * 2
            pcm[at:at + len(data)] = data
    out = work / "narration.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(pcm))
    for sc in timeline:
        for s in sc["sents"]:
            del s["wav"]
    return timeline, t, out


def open_page(pw):
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    page.add_init_script("window.RENDER_MODE = true;")
    page.goto((SRC / "index.html").as_uri())
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready")
    return browser, page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", help="comma-separated seconds; saves PNGs instead of the video")
    ap.add_argument("--voice", default="Microsoft Zira Desktop")
    ap.add_argument("--dir", default=str(HERE), help="folder with scenes.json and index.html")
    ap.add_argument("--out", default=None, help="default: vishing_shield_explainer.mp4 in this folder")
    ap.add_argument("--work", default=str(Path(tempfile.gettempdir()) / "vs_video_work"))
    args = ap.parse_args()
    global SRC
    SRC = Path(args.dir).resolve()
    args.out = args.out or str(HERE / "vishing_shield_explainer.mp4")

    work = Path(args.work); work.mkdir(parents=True, exist_ok=True)
    timeline, total, narration = build_timeline(work, args.voice)
    (work / "timeline.json").write_text(json.dumps(timeline, indent=1))
    print(f"total {total:.1f} s, {len(timeline)} scenes", flush=True)

    with sync_playwright() as pw:
        browser, page = open_page(pw)
        page.evaluate("tl => setTimeline(tl)", timeline)

        if args.stills:
            if args.stills == "auto":  # two frames per scene: middle and near the end
                times = [sc["start"] + sc["dur"] * f for sc in timeline for f in (0.45, 0.9)]
            else:
                times = [float(s) for s in args.stills.split(",")]
            for t in times:
                page.evaluate("t => render(t)", t)
                p = work / f"still_{t:06.1f}.png"
                page.screenshot(path=str(p))
                print(p)
            browser.close()
            return

        ff = imageio_ffmpeg.get_ffmpeg_exe()
        n = int(total * FPS) + 1
        cmd = [ff, "-y", "-loglevel", "error",
               "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
               "-i", str(narration),
               "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", args.out]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(n):
            page.evaluate("t => render(t)", i / FPS)
            proc.stdin.write(page.screenshot(type="jpeg", quality=93))
            if i % (FPS * 10) == 0:
                print(f"frame {i}/{n}", flush=True)
        proc.stdin.close()
        proc.wait()
        browser.close()
        if proc.returncode:
            sys.exit(f"ffmpeg failed ({proc.returncode})")
        print("wrote", args.out)


if __name__ == "__main__":
    main()
