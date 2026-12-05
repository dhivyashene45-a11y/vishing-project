"""
generate_ai_clips.py - build a documented AI-voice scam corpus for the VoIP
"Simulated AI caller" evaluation (Malaysian scam scenarios, English/Manglish + Bahasa Melayu).

Three different TTS tools (so dev and test can use DIFFERENT tools):
  1. gTTS      - Google Translate TTS (online)        -> group: dev
  2. Windows SAPI - built-in Windows voices (offline)  -> group: dev
  3. edge-tts  - Microsoft neural voices (online)      -> group: test (most realistic, unseen in dev)

Output: data/ai_clips/<tool>/<scenario>_<lang>_<voice>.wav  (16 kHz mono, peak -3 dB)
        data/ai_clips/manifest.csv  (file, label=ai, tool, voice, scenario, language, group, seconds)

Install once (from backend, venv active):
  pip install gTTS edge-tts
Run:
  python generate_ai_clips.py
Optional: --tools gtts,edge,sapi   --max-edge-voices 6
"""
import argparse, asyncio, csv, math, os, re, sys, tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SR = 16000

# Fictional, generic scam scripts for detection research (no real numbers/accounts).
SCRIPTS = {
    "bank_fraud": {
        "en": ("Hello, good afternoon. This is Ahmad calling from the fraud prevention department of your bank. "
               "We detected a suspicious transaction of four thousand eight hundred ringgit on your account just now. "
               "Did you make this payment? If not, we need to block it immediately. "
               "To verify you are the account holder, I will send a six digit code to your phone. "
               "Please read the code back to me now, okay? This is very urgent, otherwise the money cannot be recovered. "
               "Please do not hang up and do not tell anyone, because the investigation is confidential."),
        "ms": ("Selamat petang. Saya Ahmad dari bahagian pencegahan penipuan bank anda. "
               "Kami mengesan satu transaksi mencurigakan sebanyak empat ribu lapan ratus ringgit dalam akaun anda sebentar tadi. "
               "Adakah anda yang membuat pembayaran ini? Jika tidak, kami perlu menyekatnya dengan segera. "
               "Untuk mengesahkan identiti anda, saya akan menghantar kod enam digit ke telefon anda. "
               "Sila bacakan kod itu kepada saya sekarang. Ini sangat mendesak, jika tidak wang anda tidak dapat dipulihkan. "
               "Jangan letak telefon dan jangan beritahu sesiapa kerana siasatan ini sulit."),
    },
    "parcel_customs": {
        "en": ("Hello, this is the customs department at the airport. A parcel under your name has been held by us. "
               "Inside the parcel we found several fake passports and bank cards. "
               "This is a serious offence and a police report will be made against you. "
               "If this parcel is not yours, I can transfer your call to the police officer now. "
               "You must cooperate fully and stay on the line. Please do not discuss this with your family. "
               "To clear your name, you may need to move your savings to a safe account for checking."),
        "ms": ("Hello, ini jabatan kastam di lapangan terbang. Sebuah bungkusan atas nama anda telah kami tahan. "
               "Di dalam bungkusan itu kami jumpa beberapa pasport palsu dan kad bank. "
               "Ini satu kesalahan yang serius dan laporan polis akan dibuat terhadap anda. "
               "Jika bungkusan ini bukan milik anda, saya boleh sambungkan panggilan kepada pegawai polis sekarang. "
               "Anda mesti memberi kerjasama penuh dan jangan letak telefon. Jangan bincang perkara ini dengan keluarga. "
               "Untuk membersihkan nama anda, anda mungkin perlu pindahkan simpanan ke akaun selamat untuk semakan."),
    },
    "police_macau": {
        "en": ("This is Inspector Lim from the police headquarters. Your identity card number has been linked to a money laundering case. "
               "A warrant of arrest has been issued under your name. "
               "To avoid being arrested today, you must follow my instructions carefully. "
               "Do not tell anyone, including your family, because this case is under secret investigation. "
               "We need to verify all your bank accounts. Please download the application I send you and log in to your online banking. "
               "Stay on the line until the verification is complete."),
        "ms": ("Saya Inspektor Lim dari ibu pejabat polis. Nombor kad pengenalan anda dikaitkan dengan satu kes pengubahan wang haram. "
               "Waran tangkap telah dikeluarkan atas nama anda. "
               "Untuk mengelakkan anda ditangkap hari ini, anda mesti ikut arahan saya dengan teliti. "
               "Jangan beritahu sesiapa termasuk keluarga anda kerana kes ini di bawah siasatan rahsia. "
               "Kami perlu sahkan semua akaun bank anda. Sila muat turun aplikasi yang saya hantar dan log masuk ke perbankan dalam talian anda. "
               "Jangan letak telefon sehingga pengesahan selesai."),
    },
    "tax_refund": {
        "en": ("Hello, I am calling from the tax revenue board. Our record shows you have an unpaid tax amount from last year, "
               "plus a penalty of two thousand ringgit. If you do not settle it today, your bank account will be frozen. "
               "Alternatively, you are also entitled to a tax refund, but we need to update your bank details first. "
               "Please give me your full name, identity card number and online banking username. "
               "I will send you a payment link right now. Please complete it within thirty minutes."),
        "ms": ("Hello, saya menelefon dari lembaga hasil dalam negeri. Rekod kami menunjukkan anda ada cukai tertunggak dari tahun lepas, "
               "dan penalti sebanyak dua ribu ringgit. Jika tidak dijelaskan hari ini, akaun bank anda akan dibekukan. "
               "Anda juga layak menerima bayaran balik cukai, tetapi kami perlu kemas kini maklumat bank anda dahulu. "
               "Sila berikan nama penuh, nombor kad pengenalan dan nama pengguna perbankan dalam talian anda. "
               "Saya akan hantar pautan pembayaran sekarang. Sila lengkapkan dalam masa tiga puluh minit."),
    },
}


def finish(audio, sr, out_path):
    """mono, 16 kHz, peak -3 dB, 16-bit PCM."""
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        g = math.gcd(int(sr), SR)
        x = resample_poly(x, SR // g, int(sr) // g).astype(np.float32)
    peak = np.abs(x).max() + 1e-9
    x = x / peak * 0.707
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), x, SR, subtype="PCM_16")
    return len(x) / SR


def read_any(path):
    """Reads wav/mp3 via soundfile (libsndfile >= 1.1 supports MP3)."""
    x, sr = sf.read(str(path), dtype="float32", always_2d=False)
    return x, sr


def safe(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")


def gen_gtts(out_root, rows):
    from gtts import gTTS
    variants = [("en", "en", "com.au", "en-AU"), ("en", "en", "co.in", "en-IN"),
                ("en", "en", "co.uk", "en-GB"), ("ms", "ms", "com", "ms")]
    for scen, langs in SCRIPTS.items():
        for script_lang, glang, tld, vname in variants:
            text = langs[script_lang]
            out = out_root / "gtts" / f"{scen}_{script_lang}_{safe(vname)}.wav"
            try:
                with tempfile.TemporaryDirectory() as td:
                    mp3 = Path(td) / "a.mp3"
                    gTTS(text, lang=glang, tld=tld).save(str(mp3))
                    x, sr = read_any(mp3)
                sec = finish(x, sr, out)
                rows.append([out, "gTTS (Google Translate TTS)", vname, scen, script_lang, "dev", sec])
                print(f"  gtts  {out.name}  {sec:.1f}s")
            except Exception as e:
                print(f"  gtts  FAILED {scen}/{vname}: {e}")


def _sapi_ps(script):
    """Run a PowerShell snippet that uses Windows System.Speech; returns stdout."""
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout


def gen_sapi(out_root, rows):
    """Windows built-in voices via System.Speech (one PowerShell call per clip, so it never hangs)."""
    if os.name != "nt":
        print("  sapi  only available on Windows - skipped")
        return
    names = [n.strip() for n in _sapi_ps(
        "Add-Type -AssemblyName System.Speech; "
        "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() | "
        "Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name }").splitlines() if n.strip()]
    if not names:
        print("  sapi  no Windows voices found - skipped")
        return
    for vname in names:
        for scen, langs in SCRIPTS.items():
            out = out_root / "sapi" / f"{scen}_en_{safe(vname)[:40]}.wav"
            try:
                with tempfile.TemporaryDirectory() as td:
                    txt = Path(td) / "t.txt"
                    tmp = Path(td) / "a.wav"
                    txt.write_text(langs["en"], encoding="utf-8")
                    _sapi_ps(
                        "Add-Type -AssemblyName System.Speech; "
                        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.SelectVoice('{vname}'); $s.Rate = 0; "
                        f"$s.SetOutputToWaveFile('{tmp}'); "
                        f"$s.Speak([IO.File]::ReadAllText('{txt}')); $s.Dispose()")
                    x, sr = read_any(tmp)
                sec = finish(x, sr, out)
                rows.append([out, "Windows SAPI (System.Speech)", vname, scen, "en", "dev", sec])
                print(f"  sapi  {out.name}  {sec:.1f}s")
            except Exception as e:
                print(f"  sapi  FAILED {scen}/{vname}: {e}")


def gen_edge(out_root, rows, max_voices):
    import edge_tts

    async def run():
        allv = await edge_tts.list_voices()
        ms = [v["ShortName"] for v in allv if v["Locale"] == "ms-MY"]
        en = [v["ShortName"] for v in allv if v["Locale"] in ("en-SG", "en-IN", "en-PH", "en-AU", "en-GB")]
        chosen = [(n, "ms") for n in ms[:2]] + [(n, "en") for n in en[:max(0, max_voices - len(ms[:2]))]]
        if not chosen:
            print("  edge  no matching voices found")
        for name, lang in chosen:
            for scen, langs in SCRIPTS.items():
                out = out_root / "edge" / f"{scen}_{lang}_{safe(name)}.wav"
                try:
                    with tempfile.TemporaryDirectory() as td:
                        mp3 = Path(td) / "a.mp3"
                        await edge_tts.Communicate(langs[lang], name).save(str(mp3))
                        x, sr = read_any(mp3)
                    sec = finish(x, sr, out)
                    rows.append([out, "edge-tts (Microsoft neural)", name, scen, lang, "test", sec])
                    print(f"  edge  {out.name}  {sec:.1f}s")
                except Exception as e:
                    print(f"  edge  FAILED {scen}/{name}: {e}")

    asyncio.run(run())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="data/ai_clips")
    ap.add_argument("--tools", default="gtts,sapi,edge")
    ap.add_argument("--max-edge-voices", type=int, default=6)
    a = ap.parse_args()
    out_root = Path(a.out_dir)
    rows = []
    tools = [t.strip() for t in a.tools.split(",")]
    if "gtts" in tools:
        print("gTTS ..."); gen_gtts(out_root, rows)
    if "sapi" in tools:
        print("Windows SAPI ..."); gen_sapi(out_root, rows)
    if "edge" in tools:
        print("edge-tts ..."); gen_edge(out_root, rows, a.max_edge_voices)

    out_root.mkdir(parents=True, exist_ok=True)
    man = out_root / "manifest.csv"
    new = not man.exists()
    with open(man, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["file", "label", "tool", "voice", "scenario", "language", "group", "seconds"])
        for r in rows:
            w.writerow([str(Path(r[0]).resolve()), "ai", *r[1:6], f"{r[6]:.1f}"])
    from collections import Counter
    c = Counter((r[1], r[5]) for r in rows)
    print(f"\nCreated {len(rows)} clips -> {man}")
    for (tool, grp), n in sorted(c.items()):
        print(f"  {grp:4s} {tool}: {n}")
    short = [r for r in rows if r[6] < 30]
    if short:
        print(f"Note: {len(short)} clips are shorter than 30 s; loop them twice in the Simulated AI caller or skip them.")


if __name__ == "__main__":
    main()