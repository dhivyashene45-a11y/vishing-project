"""
Chapter 4 latency: VoIP channel, v4 fp32 ONNX on CPU.

1. Per-window inference: SpoofDetector._score_window (normalise + ONNX run), 4 threads as in the backend,
   on 4 s Agora test windows (data/splits_v4/test.csv), after 5 warm-up runs.
2. WebSocket round trip: the real FastAPI app (main.py) is started twice with uvicorn on localhost, once as it
   runs live (window reuse on) and once with window reuse off. Only sign-in and the "are you in this call"
   Firestore check are replaced (no Firebase token on this PC); the streaming code, the voip profile and the
   model are the live ones. Each Agora test call is streamed to both servers, one after the other (order
   alternating), like the phone does it: 2 s int16 chunks, one every 2 s (real time). Both setups therefore see
   the same PC load. Round trip = chunk sent -> reply received.
3. Time to first verdict: from the first audio sample of the call (wall clock) to the first update whose
   call verdict is not "Uncertain".

  python chapter4_latency.py              (starts and stops the server itself)
Output: data/chapter4/latency.md, latency_raw.csv
"""
import argparse
import asyncio
import csv
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

OUT = Path("data/chapter4")
PORTS = {"reuse on (live)": 8765, "reuse off": 8766}
V4 = ("models/spoof_w2v2_v4/onnx/model_fp32.onnx", "models/spoof_w2v2_v4/onnx/calibration.json")


def serve(port, reuse):
    import uvicorn
    import main
    import app.api.websocket.detection as d
    from app.models import wav2vec2_model as wm
    d.verify_bearer = lambda header: {"uid": "latency-test", "email": ""}
    d.is_in_active_call = lambda call_id, uid: True
    d.wants_audio = lambda call_id, uid: False
    if not reuse:
        init = wm.StreamingSession.__init__

        def no_reuse(self, *a, **k):
            init(self, *a, **k)
            self.window_cache = None
        wm.StreamingSession.__init__ = no_reuse
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning")


def pct(v, q):
    return float(np.percentile(v, q))


def inference(n, det=None):
    from spoof_detector import SpoofDetector
    import chapter4_baselines as cb
    t = time.perf_counter()
    det = det or SpoofDetector(*V4, threads=4)
    load_s = time.perf_counter() - t
    rows = list(csv.DictReader(open("data/splits_v4/test.csv", encoding="utf-8")))
    rows = [rows[i] for i in np.random.default_rng(0).choice(len(rows), n + 5, replace=False)]
    ws = [cb.split_window(r) for r in rows]
    t = time.perf_counter()
    det._score_window(ws[0])
    first = time.perf_counter() - t
    for w in ws[1:5]:
        det._score_window(w)
    times = []
    for w in ws[5:]:
        t = time.perf_counter()
        det._score_window(w)
        times.append(1000 * (time.perf_counter() - t))
    return load_s, first * 1000, times, det


def pick_calls(n_each):
    rows = [r for r in csv.DictReader(open("data/voip_batch/received.csv", encoding="utf-8"))
            if r["valid"] == "yes" and r["group"] == "test" and float(r.get("loss_pct_mean") or 0) <= 5]
    out = []
    for lab in ("real", "ai"):
        rs = sorted([r for r in rows if r["label"] == lab], key=lambda r: r["clip_id"])
        rs = [r for r in rs if sf.info(Path("data/voip_batch") / r["file"]).duration >= 30][:n_each]
        out += rs
    return out


async def stream(call, idx, port, setup):
    import websockets
    x, sr = sf.read(Path("data/voip_batch") / call["file"], dtype="int16", always_2d=False)
    assert sr == 16000
    chunk = 2 * sr
    url = f"ws://127.0.0.1:{port}/ws/detect/latency{idx}?sample_rate=16000&dtype=int16&channel=voip"
    res = []
    async with websockets.connect(url, additional_headers={"Authorization": "Bearer test"}, max_size=None) as ws:
        t0 = time.perf_counter()                      # first audio sample of the call "arrives" now
        first_verdict = None
        for k in range(len(x) // chunk):
            due = t0 + (k + 1) * 2.0                  # the phone sends a chunk when 2 s have been received
            await asyncio.sleep(max(0.0, due - time.perf_counter()))
            sent = time.perf_counter()
            await ws.send(x[k * chunk:(k + 1) * chunk].tobytes())
            while True:
                m = json.loads(await ws.recv())
                if m["type"] != "alert":
                    break
            got = time.perf_counter()
            verdict = m.get("call_verdict", "")
            if first_verdict is None and m["type"] == "update" and verdict and verdict != "Uncertain":
                first_verdict = (got - t0, (k + 1) * 2.0, verdict)
            res.append({"setup": setup, "call": call["clip_id"], "label": call["label"], "chunk": k + 1,
                        "type": m["type"], "rtt_ms": 1000 * (got - sent), "verdict": verdict,
                        "windows": len(m.get("windows") or []), "reused": m.get("cached_windows", 0)})
        await ws.send("end")
        await ws.recv()
    return res, first_verdict


def wait_for(port):
    import urllib.request
    for _ in range(240):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/docs", timeout=1)
            return
        except Exception:
            time.sleep(0.5)
    raise SystemExit(f"server on port {port} did not start")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", type=int, help="internal: run a server on this port")
    ap.add_argument("--no-reuse", action="store_true", help="internal: server without window reuse")
    ap.add_argument("--windows", type=int, default=200)
    ap.add_argument("--calls", type=int, default=4, help="real and AI calls each")
    a = ap.parse_args()
    if a.serve:
        return serve(a.serve, not a.no_reuse)
    OUT.mkdir(parents=True, exist_ok=True)

    load_s, first_ms, inf, det = inference(a.windows)
    print(f"inference: {len(inf)} windows p50 {pct(inf, 50):.0f} ms p95 {pct(inf, 95):.0f} ms", flush=True)

    servers = []
    try:
        for setup, port in PORTS.items():
            log = open(OUT / f"latency_server_{port}.log", "w", encoding="utf-8")
            cmd = [sys.executable, __file__, "--serve", str(port)] + (["--no-reuse"] if setup == "reuse off" else [])
            servers.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT))
        for port in PORTS.values():
            wait_for(port)
        calls = pick_calls(a.calls)
        raw, firsts = [], []
        order = list(PORTS.items())
        for i, c in enumerate(calls):
            for setup, port in (order if i % 2 == 0 else order[::-1]):
                r, fv = asyncio.run(stream(c, i, port, setup))
                raw += r
                firsts.append((setup, c, fv))
                print(f"  {setup}: {c['clip_id']} ({c['label']}): {len(r)} chunks, first verdict {fv}", flush=True)
    finally:
        for srv in servers:
            srv.terminate()
            srv.wait(10)
    _, _, inf_after, _ = inference(a.windows, det)        # same measurement after the calls: did the PC slow down?

    cpu = subprocess.run(["powershell", "-NoProfile", "-c", "(Get-CimInstance Win32_Processor).Name"],
                         capture_output=True, text=True).stdout.strip()
    import onnxruntime
    L = ["# Latency (VoIP channel, v4 fp32 ONNX, CPU)", "",
         f"Machine: {cpu}, {platform.system()} {platform.release()}, Python {platform.python_version()}, "
         f"onnxruntime {onnxruntime.__version__}, 4 intra-op threads (backend setting). Server and client on the same PC "
         "(localhost), so phone-to-server network time is not included. Other programs were open as usual.", "",
         "## 1. Per-window inference (normalise + ONNX run, one 4 s window)", "",
         "| Measure | Before the calls | After the calls |", "|---|---|---|",
         f"| Windows timed | {len(inf)} (after 5 warm-up runs) | {len(inf_after)} |",
         f"| p50 | {pct(inf, 50):.0f} ms | {pct(inf_after, 50):.0f} ms |",
         f"| p95 | {pct(inf, 95):.0f} ms | {pct(inf_after, 95):.0f} ms |",
         f"| mean / max | {np.mean(inf):.0f} / {np.max(inf):.0f} ms | {np.mean(inf_after):.0f} / {np.max(inf_after):.0f} ms |",
         f"| Model load (once per server process) | {load_s:.1f} s | |",
         f"| First inference after load (cold) | {first_ms:.0f} ms | |", "",
         "## 2. WebSocket round trip (2 s int16 chunk sent -> JSON reply received)", "",
         f"Calls streamed in real time: {len(calls)} Agora test calls ({a.calls} real, {a.calls} AI), each to both servers.", "",
         "| Setup | Reply type | n | p50 | p95 | max | Model runs per update |", "|---|---|---|---|---|---|---|"]
    for setup in PORTS:
        rs = [r for r in raw if r["setup"] == setup]
        groups = [("update (model ran)", [r for r in rs if r["type"] == "update"])]
        if setup.startswith("reuse on"):
            groups += [("  update, a window reused", [r for r in rs if r["type"] == "update" and r["reused"]]),
                       ("  update, nothing reused", [r for r in rs if r["type"] == "update" and not r["reused"]])]
        groups.append(("buffering / silence / poor (no model run)", [r for r in rs if r["type"] != "update"]))
        for title, g in groups:
            v = [r["rtt_ms"] for r in g]
            if v:
                runs = np.mean([r["windows"] - r["reused"] for r in g]) if g[0]["type"] == "update" else 0
                L.append(f"| {setup} | {title} | {len(v)} | {pct(v, 50):.0f} ms | {pct(v, 95):.0f} ms | "
                         f"{max(v):.0f} ms | {runs:.2f} |")
    on = [r for r in raw if r["setup"].startswith("reuse on") and r["type"] == "update"]
    L += ["", f"Windows scored with reuse on: {sum(r['windows'] for r in on)}, of which "
          f"{sum(r['reused'] for r in on)} reused from the previous update."]
    L += ["", "## 3. Time to first verdict (first audio sample -> first 'Human likely' / 'AI likely')", "",
          "| Setup | Call | Label | Audio received before the verdict | Wall clock to verdict | Verdict |",
          "|---|---|---|---|---|---|"]
    for setup, c, f in firsts:
        L.append(f"| {setup} | {c['clip_id']} | {c['label']} | " +
                 (f"{f[1]:.0f} s | {f[0]:.1f} s | {f[2]} |" if f else "- | - | none |"))
    for setup in PORTS:
        w = [f[0] for s_, _, f in firsts if s_ == setup and f]
        if w:
            L.append(f"\nMedian wall clock to first verdict, {setup}: {np.median(w):.1f} s (range {min(w):.1f}-{max(w):.1f} s).")
    L += ["", "The verdict needs 20 s of good speech (live rule), so most of this time is waiting for audio; "
          "the processing part is the round trip of the last chunk."]
    (OUT / "latency.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    with open(OUT / "latency_raw.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["setup", "call", "label", "chunk", "type", "rtt_ms", "verdict", "windows", "reused"])
        w.writeheader()
        w.writerows(raw)
    with open(OUT / "latency_inference_ms.csv", "w", encoding="utf-8") as f:
        f.write("when,ms\n" + "".join(f"before,{v:.2f}\n" for v in inf) + "".join(f"after,{v:.2f}\n" for v in inf_after))
    print("\n".join(L))


if __name__ == "__main__":
    main()
