"""Threshold fix, speaker mode without verdict, labelled evaluation calls."""
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

import app.api.endpoints.voip as voip
import app.core.firebase as fb
import app.services.voip_eval as ev
from app.models.wav2vec2_model import StreamingSession, session_store
from app.services.call_logs import to_row
from fake_firestore import FakeDb
from main import app

client = TestClient(app)


def test_threshold_is_not_limited_for_log_odds():
    from train_spoof_detector import eer_midpoint_threshold
    y = np.array([0] * 50 + [1] * 50)
    log_odds = np.concatenate([np.linspace(2, 8, 50), np.linspace(6, 12, 50)])
    assert eer_midpoint_threshold(y, log_odds, is_probability=False) == pytest.approx(7, abs=0.2)
    assert 0 <= eer_midpoint_threshold(y, log_odds) <= 1


class AlwaysAi:
    def profile(self, _channel):
        return {}

    def analyze(self, *_a):
        return {"risk_score": 0.999, "sufficient_audio": True, "window_scores": [], "num_windows": 2,
                "raw_log_odds": 7.0}


class AlwaysAiEnabled(AlwaysAi):
    def profile(self, _channel):
        return {"verdict_enabled": True}


class AlwaysAiNotCalibrated(AlwaysAi):
    def profile(self, _channel):
        return {"verdict_enabled": False}


@pytest.mark.parametrize("channel,det,alerts", [("speaker", AlwaysAiEnabled(), False),
                                                ("voip", AlwaysAiEnabled(), True),
                                                ("voip", AlwaysAiNotCalibrated(), False)])
def test_alerts_only_when_calibrated(channel, det, alerts):
    s = StreamingSession(det, channel=channel)
    out = [s.add_chunk(np.ones(2 * 16000, dtype=np.float32) * 0.1) for _ in range(8)]
    assert any(r.get("alert") for r in out) is alerts
    assert any(r.get("is_vishing") for r in out) is alerts
    assert s.summary()["ever_alerted"] is alerts


@pytest.mark.parametrize("status,verdict", [("No speech", "NO SPEECH"), ("Uncertain", "UNCERTAIN"),
                                            ("Not analysed", "NOT ANALYSED"), ("High", "SPOOF")])
def test_only_high_is_ai(status, verdict):
    row = to_row({"doc_id": "x", "status": status, "confidenceScore": 0.999, "analysesCount": 5})
    assert row["verdict"] == verdict
    assert row["is_spoofed"] == (status == "High")


# ---------------------------------------------------------------- labelled calls
@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "ROOT", tmp_path)
    clips = tmp_path / "clips.csv"
    clips.write_text("file,label,tool,voice,scenario,language,group,seconds\n"
                     "D:\\x\\gtts\\a.wav,ai,gTTS,en-AU,bank,en,dev,41.6\n"
                     "D:\\x\\edge\\b.wav,ai,edge-tts,ms-MY,tax,ms,test,36.2\n", encoding="utf-8")
    monkeypatch.setattr(ev, "CLIPS", clips)
    monkeypatch.setattr(fb, "decode_token", lambda t: {"uid": t[5:]})
    db = FakeDb(call_logs={}, voip_calls={
        c: {"callerUid": "alice", "calleeUid": "bob", "status": "ended", "simulated": c.startswith("ai"),
            "acceptedAt": datetime.now(timezone.utc)} for c in ("ai1", "real1", "real2", "real3")})
    monkeypatch.setattr(voip, "get_db", lambda: db)
    return tmp_path


def label(call, uid="alice", **more):
    body = {"callId": call, "label": "real", "sourceId": "S01", "group": "dev", "consent": True, **more}
    return client.post("/api/v1/voip/eval/label", json=body, headers={"Authorization": f"Bearer good:{uid}"})


def finish(call, seconds, uid="bob", loud=0.1):
    audio = [np.full(16000, loud, dtype=np.float32)] * seconds
    session_store.sessions[f"{uid}:{call}"] = SimpleNamespace(
        last_seen=0, audio=audio, summary=lambda: {"updates": 1, "peak_risk_score": 0.2})
    return client.post(f"/api/v1/voip/calls/{call}/finish", headers={"Authorization": f"Bearer good:{uid}"})


def test_label_rules(world, monkeypatch):
    monkeypatch.setenv("EVAL_RECORDING", "off")
    assert label("real1").status_code == 403                         # server switch off
    monkeypatch.delenv("EVAL_RECORDING")
    assert label("real1", consent=False).status_code == 400
    assert label("ai1", label="ai").status_code == 400               # no file
    assert label("../x").status_code == 422
    assert label("real1").status_code == 200
    assert label("real1").status_code == 409                         # cannot be changed
    assert label("real2", sourceId="s01", group="test").status_code == 409     # same person, other group
    assert label("ai1", label="ai", sourceId="typed", fileName="nope.wav").status_code == 409   # not in the list
    assert label("ai1", label="ai", sourceId="typed", fileName="b.wav").status_code == 409    # b.wav is test
    assert label("ai1", label="ai", sourceId="typed", fileName="a.wav").status_code == 200
    assert ev.read_label("ai1")["source_id"] == "gtts"              # tool name from the clip list


def test_ai_result_has_tool_columns(world):
    label("ai1", label="ai", sourceId="typed", fileName="a.wav")
    finish("ai1", 31)
    row = ev.rows()[0]
    assert (row["tool"], row["voice"], row["scenario"], row["language"], row["clip_seconds"], row["group"]) == (
        "gTTS", "en-AU", "bank", "en", "41.6", "dev")
    assert row["valid"] == "yes"


def test_audio_is_kept_only_for_labelled_calls_and_only_the_callers_voice(world):
    label("real1")
    assert ev.wants_audio("real1", "bob")
    assert not ev.wants_audio("real1", "alice")
    assert not ev.wants_audio("real2", "bob")


def test_result_is_saved_and_counted(world):
    label("real1")
    label("real2", sourceId="S02")
    finish("real1", 31)
    finish("real2", 12)
    finish("real3", 31)                                              # no label: nothing saved
    good, short = ev.rows()
    assert (good["call_id"], good["label"], good["source_id"], good["group"], good["valid"]) == (
        "real1", "real", "s01", "dev", "yes")
    assert sf.info(world / good["audio_path"]).duration == 31
    assert short["valid"] == "no" and "30" in short["problem"]
    r = client.get("/api/v1/voip/eval/progress", headers={"Authorization": "Bearer good:alice"}).json()
    assert r["counts"] == {"dev_real": 1, "dev_ai": 0, "test_real": 0, "test_ai": 0}


def test_wrong_label_is_caught(world):
    label("ai1")                                                     # says real, but a file was played
    finish("ai1", 31)
    assert ev.rows()[0]["problem"] == "label and call type differ"


def test_silent_call_is_caught(world):
    label("real1")
    finish("real1", 31, loud=0.0)
    assert ev.rows()[0]["problem"] == "almost silent"


# ---------------------------------------------------------------- speech gate
def test_quiet_windows_are_not_scored():
    from app.models.wav2vec2_model import get_shared_detector
    det = get_shared_detector()
    rng = np.random.default_rng(0)
    hiss = (rng.standard_normal(6 * 16000) * 0.0004).astype(np.float32)      # like the log: rms 0.0004
    r = det.analyze(hiss, 16000, "voip")
    assert r["num_windows"] == 0 and r["quiet_windows"] > 0 and r["is_spoof"] is False
    assert r["sufficient_audio"] is False
    s = StreamingSession(det, channel="voip")
    speech = (np.sin(np.arange(6 * 16000) * 0.06) * 0.1).astype(np.float32)
    s.add_chunk(speech[:4 * 16000])
    # speech still in the 6 s buffer, but the newest 2 s are silent: not scored
    assert s.add_chunk(hiss[:2 * 16000])["status"] == "SILENT"
    assert s.quiet_updates >= 1


def test_voip_profile_has_no_verdict_yet():
    from app.models.wav2vec2_model import get_shared_detector
    prof = get_shared_detector().profile("voip")
    assert prof["verdict_enabled"] is False and prof["min_window_rms"] > 0


def test_raw_values_are_reported():
    from app.models.wav2vec2_model import get_shared_detector
    t = np.arange(5 * 16000) / 16000
    r = get_shared_detector().analyze((0.1 * np.sin(2 * np.pi * 180 * t)).astype(np.float32), 16000, "voip")
    assert isinstance(r["raw_log_odds"], float)
    w = r["window_scores"][0]
    assert {"spoof_probability", "log_odds", "rms"} <= set(w)
