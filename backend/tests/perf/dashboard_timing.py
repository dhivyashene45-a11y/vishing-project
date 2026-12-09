"""
Dashboard speed per page, split into PHP, backend, Firestore and Firebase Auth.

  python tests/perf/dashboard_timing.py <cloud-firestore-emulator.jar> <output folder> <label>

Starts the Firestore emulator (127.0.0.1:8181), tests/perf/perf_backend.py (8012) and PHP's built-in
server (8091), logs in, then opens each page REPEAT times "cold" (backend dashboard cache emptied
first) and REPEAT times "warm" (cache filled). Each page prints its own timing in an HTML comment
(web-interface/templates/footer.php), which is read here. Writes <label>.json and <label>.md.

The numbers are from the emulator on this computer: Firestore round trips are local (a few ms)
instead of the Internet round trip to Google, and Firebase Auth is a local table. The ROUND-TRIP
COUNTS are the same as on the live system; the live dashboard shows its own times in each page footer.
"""
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

import requests

JAR, OUT, LABEL = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
OUT.mkdir(parents=True, exist_ok=True)
BACKEND = Path(__file__).resolve().parents[2]
PHP = os.environ.get("PHP", "C:/xampp/php/php.exe")
B, W = "http://127.0.0.1:8012", "http://127.0.0.1:8091"
REPEAT = 5
KEYS = ["page_ms", "php_ms", "backend_ms", "firestore_ms", "firestore_n", "auth_ms", "auth_n", "backend_calls"]


def wait(url, seconds=120):
    for _ in range(seconds * 2):
        try:
            requests.get(url, timeout=1)
            return
        except requests.RequestException:
            time.sleep(0.5)
    sys.exit(f"{url} did not start")


procs = []
try:
    procs.append(subprocess.Popen(["java", "-jar", JAR, "--host", "127.0.0.1", "--port", "8181"],
                                  stdout=open(OUT / "emulator.log", "w"), stderr=subprocess.STDOUT))
    wait("http://127.0.0.1:8181")
    procs.append(subprocess.Popen([sys.executable, str(BACKEND / "tests/perf/perf_backend.py"), "127.0.0.1:8181"],
                                  cwd=BACKEND, stdout=open(OUT / f"backend_{LABEL}.log", "w"), stderr=subprocess.STDOUT,
                                  env=os.environ | {"PYTHONIOENCODING": "utf-8"}))
    wait(B + "/api/v1/investigator/mfa-mode")
    procs.append(subprocess.Popen([PHP, "-S", "127.0.0.1:8091", "-t", str(BACKEND.parent / "web-interface")],
                                  stdout=open(OUT / "php.log", "w"), stderr=subprocess.STDOUT,
                                  env=os.environ | {"VS_BACKEND_URL": B}))
    wait(W + "/login.php")

    s = requests.Session()
    r = s.post(W + "/login.php", data={"step": "password", "email": "investigator@lab.test", "password": "x"},
               allow_redirects=False)
    assert r.status_code == 302, f"login failed: {r.status_code}"
    case = requests.post(B + "/api/v1/investigator/cases", json={"call_log_id": "u01_00"},
                         headers={"Authorization": "Bearer good:inv"}).json()["case_id"]
    pages = ["index.php", "calls.php", "permissions.php", "cases.php", "forensics.php?id=u01_00",
             f"case.php?id={case}", "blocklist.php", "audit.php"]

    def timing(path):
        html = s.get(f"{W}/{path}").text
        m = re.search(r"<!-- vs-timing (\{.*?\}) -->", html)
        if m:
            return json.loads(m.group(1))
        # alert-poller.php returns JSON (no footer): time the request from outside
        t0 = time.perf_counter()
        s.get(f"{W}/{path}")
        return {"page_ms": round((time.perf_counter() - t0) * 1000, 1)}

    results = {}
    for path in pages:
        for mode in ("cold", "warm"):
            runs = []
            for _ in range(REPEAT):
                if mode == "cold":
                    requests.post(B + "/perf/cache/clear")
                else:
                    s.get(f"{W}/{path}")            # fills the cache
                runs.append(timing(path))
            results[f"{path} [{mode}]"] = {k: statistics.median(r.get(k, 0) for r in runs) for k in KEYS} | {
                "calls": runs[-1].get("calls", [])}
    (OUT / f"{LABEL}.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    lines = [f"# Dashboard timing: {LABEL}", "",
             f"Median of {REPEAT} page views. Firestore emulator on this PC; Auth is a local table (see the script).", "",
             "| Page | page ms | PHP ms | backend ms | Firestore ms (round trips) | Auth round trips | backend calls |",
             "|---|---|---|---|---|---|---|"]
    for k, v in results.items():
        lines.append(f"| {k} | {v['page_ms']} | {v['php_ms']} | {v['backend_ms']} | {v['firestore_ms']} "
                     f"({v['firestore_n']:.0f}) | {v['auth_n']:.0f} | {v['backend_calls']:.0f} |")
    (OUT / f"{LABEL}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
finally:
    for p in reversed(procs):
        p.kill()
