"""Simulated caller batch mode: who may start, fetch and upload; labels come from the server."""
import csv
from datetime import datetime, timezone

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

import app.api.endpoints.voip_batch as ep
import app.core.firebase as fb
import app.services.voip_batch as vb
from fake_firestore import FakeDb
from main import app

client = TestClient(app)


def h(uid):
    return {"Authorization": f"Bearer good:{uid}"}


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setattr(vb, "ROOT", tmp_path)
    monkeypatch.setattr(fb, "decode_token", lambda t: {"uid": t[5:]})
    (tmp_path / "pool" / "train").mkdir(parents=True)
    rows = []
    for i, label in enumerate(["real", "ai", "real", "ai"]):
        f = f"train/c{i}.wav"
        sf.write(tmp_path / "pool" / f, np.full(16000 * 10, 0.1, np.float32), 16000, subtype="PCM_16")
        rows.append({"clip_id": f"c{i}", "group": "train", "label": label, "source": "FoR", "speaker": "unknown",
                     "tool": "x", "seconds": 10.0, "files_used": 5, "file": f, "sha256": ""})
    with open(tmp_path / "pool" / "pool.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    now = datetime.now(timezone.utc)
    db = FakeDb(voip_calls={
        "sim": {"callerUid": "alice", "calleeUid": "bob", "status": "accepted", "simulated": True, "acceptedAt": now},
        "live": {"callerUid": "alice", "calleeUid": "bob", "status": "accepted", "simulated": False},
        "ring": {"callerUid": "alice", "calleeUid": "bob", "status": "ringing", "simulated": True}})
    monkeypatch.setattr(ep, "get_db", lambda: db)
    return tmp_path


def start(call="sim", uid="alice", count=4, group="train"):
    return client.post("/api/v1/voip/batch/start", json={"callId": call, "group": group, "count": count},
                       headers=h(uid))


def pcm(seconds, level=0.1):
    return (np.full(int(16000 * seconds), level * 32767)).astype("<i2").tobytes()


def test_start_rules(world, monkeypatch):
    assert start(uid="bob").status_code == 409               # only the caller
    assert start(call="live").status_code == 409             # not a simulated call
    assert start(call="ring").status_code == 409             # not answered
    assert start(group="dev").status_code == 409             # no dev clips
    monkeypatch.setenv("EVAL_RECORDING", "off")
    assert start().status_code == 403
    monkeypatch.delenv("EVAL_RECORDING")
    r = start()
    assert r.status_code == 200
    labels = [c["label"] for c in r.json()["clips"]]
    assert labels == ["real", "ai", "real", "ai"]            # alternating
    again = start()                                          # nothing uploaded: the same clips are played again
    assert again.status_code == 200
    assert {c["clipId"] for c in again.json()["clips"]} == {c["clipId"] for c in r.json()["clips"]}


def test_clip_and_upload(world):
    b = start().json()
    bid = b["batchId"]
    assert client.get(f"/api/v1/voip/batch/{bid}/clips/0", headers=h("bob")).status_code == 403
    assert client.get(f"/api/v1/voip/batch/{bid}/clips/9", headers=h("alice")).status_code == 404
    assert client.get("/api/v1/voip/batch/nope/clips/0", headers=h("alice")).status_code == 404
    wav = client.get(f"/api/v1/voip/batch/{bid}/clips/0", headers=h("alice"))
    assert wav.status_code == 200 and wav.content[:4] == b"RIFF"

    up = lambda i, data, uid="bob": client.post(f"/api/v1/voip/batch/{bid}/clips/{i}", content=data, headers=h(uid))
    assert up(0, pcm(9), uid="alice").status_code == 409     # only phone B uploads
    assert up(0, pcm(1)).json()["valid"] is False            # far too short: saved, not counted
    assert up(0, pcm(9)).status_code == 409                  # one upload per clip
    r = client.post(f"/api/v1/voip/batch/{bid}/clips/1?loss_mean=7.5&loss_max=20&mos_min=310&frozen_rate=3",
                    content=pcm(9), headers=h("bob"))
    assert r.status_code == 200 and r.json()["valid"] is True
    assert up(2, pcm(9, level=0.0001)).json()["problem"] == "almost silent"
    assert up(3, b"\x00" * 3).status_code == 409             # odd byte count

    rows = vb.received()
    assert [r["valid"] for r in rows] == ["no", "yes", "no", "no"] or len(rows) == 3
    good = [r for r in rows if r["valid"] == "yes"][0]
    assert good["label"] == "ai" and good["clip_id"] == b["clips"][1]["clipId"]   # label from the server
    assert (good["loss_pct_mean"], good["loss_pct_max"], good["network_ok"]) == ("7.5", "20.0", "no")
    assert (world / good["file"]).exists()
    st = client.get(f"/api/v1/voip/batch/{bid}/status", headers=h("alice")).json()
    assert (st["uploaded"], st["valid"], st["clips"]) == (3, 1, 4)
    assert client.get(f"/api/v1/voip/batch/{bid}/status", headers=h("eve")).status_code == 403
    nxt = start(count=4).json()["clips"]                     # only clips not yet uploaded and counted
    assert b["clips"][1]["clipId"] not in {c["clipId"] for c in nxt} and len(nxt) == 3
    assert vb.abandon(bid, "test") and vb.read_batch(bid)["abandoned"] is True
    p = client.get("/api/v1/voip/batch/progress", headers=h("alice")).json()
    assert p["counts"]["train_ai"]["received"] == 1 and p["counts"]["train_real"]["received"] == 0
