"""VoIP: calibration profiles, sign-in checks, Agora tokens, investigator login."""
import base64
import io
import zlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import app.api.endpoints.investigator as investigator
import app.api.endpoints.voip as voip
import app.api.websocket.detection as detection
import app.core.firebase as fb
from app.models.wav2vec2_model import DEFAULT_ONNX, StreamingSession, get_shared_detector
from app.models.wav2vec2_model import session_store
from app.services.agora_token import build_voice_token
from fake_firestore import FakeDb
from main import app

client = TestClient(app)
APP_ID, CERT = "a" * 32, "b" * 32
AUTH = {"Authorization": "Bearer good:alice"}
needs_model = pytest.mark.skipif(not DEFAULT_ONNX.exists(), reason="ONNX model not exported")


def _audio(seconds=6.0, sr=16000):
    t = np.arange(int(seconds * sr)) / sr
    noise = np.random.default_rng(0).standard_normal(len(t))
    return (0.2 * (np.sin(2 * np.pi * 150 * t) + 0.3 * noise)).astype(np.float32)


def _wav():
    f = io.BytesIO()
    sf.write(f, _audio(), 16000, format="WAV", subtype="PCM_16")
    return {"audio": ("a.wav", f.getvalue(), "audio/wav")}


@pytest.fixture(autouse=True)
def fake_firebase(monkeypatch):
    """Tokens look like 'good:<uid>'. No network is used."""
    def decode(token):
        if not token.startswith("good:"):
            raise ValueError("bad token")
        return {"uid": token[5:]}
    monkeypatch.setattr(fb, "decode_token", decode)
    monkeypatch.setenv("AGORA_APP_ID", APP_ID)
    monkeypatch.setenv("AGORA_APP_CERTIFICATE", CERT)


@pytest.fixture
def calls(monkeypatch):
    docs = {"c1": {"callerUid": "alice", "calleeUid": "bob", "status": "ringing"},
            "done": {"callerUid": "alice", "calleeUid": "bob", "status": "ended"}}

    class Db:
        def collection(self, name):
            assert name == "voip_calls"
            return self

        def document(self, key):
            return SimpleNamespace(get=lambda: SimpleNamespace(exists=key in docs, to_dict=lambda: docs.get(key)))
    monkeypatch.setattr(voip, "get_db", Db)


# ---------------------------------------------------------------- calibration
@needs_model
def test_profiles_have_own_thresholds_and_default_is_unchanged():
    det, audio = get_shared_detector(), _audio()
    default = det.analyze(audio, 16000)
    speaker = det.analyze(audio, 16000, "speaker")
    voip_res = det.analyze(audio, 16000, "voip")
    assert default == speaker
    assert default["calibration_profile"] == "speaker"
    assert voip_res["calibration_profile"] == "voip"
    assert voip_res["threshold"] == pytest.approx(0.0097, abs=1e-4)
    assert voip_res["raw_log_odds"] == speaker["raw_log_odds"]      # same model, loud audio: no window gated
    with pytest.raises(ValueError):
        det.analyze(audio, 16000, "nope")


@needs_model
def test_voip_does_not_score_silence():
    s = StreamingSession(get_shared_detector(), channel="voip")
    assert s.add_chunk(np.zeros(6 * 16000, dtype=np.float32))["status"] == "SILENT"
    assert s.updates == 0 and s.peak_risk == 0.0


@needs_model
def test_summary_names_the_profile():
    s = StreamingSession(get_shared_detector(), channel="voip")
    s.add_chunk(_audio())
    assert s.summary()["calibration_profile"] == "voip"


@needs_model
def test_rest_channel():
    r = client.post("/api/v1/calls/analyze", files=_wav())
    assert r.status_code == 200 and r.json()["calibration_profile"] == "speaker"
    assert r.json()["label"] == "UNCERTAIN" and r.json()["is_vishing"] is False
    assert client.post("/api/v1/calls/analyze", files=_wav(), data={"channel": "voip"}).status_code == 401
    r = client.post("/api/v1/calls/analyze", files=_wav(), data={"channel": "voip"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["calibration_profile"] == "voip"
    assert client.post("/api/v1/calls/analyze", files=_wav(), data={"channel": "x"}).status_code == 400


# ---------------------------------------------------------------- websocket
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer bad"}])
def test_voip_websocket_needs_sign_in(headers):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/detect/s1?channel=voip&dtype=int16", headers=headers):
            pass
    assert e.value.code == 1008


def test_voip_websocket_only_for_people_in_the_call(monkeypatch):
    db = FakeDb(voip_calls={"c": {"callerUid": "bob", "calleeUid": "carol", "status": "accepted"},
                            "r": {"callerUid": "alice", "calleeUid": "bob", "status": "ringing"}})
    monkeypatch.setattr(detection, "get_db", lambda: db)
    for call in ("c", "r", "missing"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/ws/detect/{call}?channel=voip", headers=AUTH):
                pass


@needs_model
def test_voip_websocket_scores_and_survives_reconnect(monkeypatch):
    monkeypatch.setattr(detection, "is_in_active_call", lambda *_: True)
    pcm = (_audio(8) * 32767).astype("<i2").tobytes()
    url = "/ws/detect/s2?channel=voip&dtype=int16&sample_rate=16000"
    with client.websocket_connect(url, headers=AUTH) as ws:
        ws.send_bytes(pcm[:192000])
        msg = ws.receive_json()
        assert msg["type"] == "update" and msg["calibration_profile"] == "voip"
    with client.websocket_connect(url, headers=AUTH) as ws:
        ws.send_text("end")
        assert ws.receive_json()["updates"] == 1


# ---------------------------------------------------------------- token endpoint
def test_token_needs_sign_in(calls):
    assert client.post("/api/v1/voip/token", json={"callId": "c1"}).status_code == 401
    assert client.post("/api/v1/voip/token", json={"callId": "c1"},
                       headers={"Authorization": "Bearer bad"}).status_code == 401


def test_token_only_for_participants(calls):
    def ask(uid, call="c1"):
        return client.post("/api/v1/voip/token", json={"callId": call},
                           headers={"Authorization": f"Bearer good:{uid}"})
    a, b = ask("alice"), ask("bob")
    assert a.status_code == b.status_code == 200
    assert (a.json()["rtcUid"], b.json()["rtcUid"]) == (1, 2)
    assert a.json()["token"].startswith("007") and CERT not in a.text
    assert ask("mallory").status_code == 403
    assert ask("alice", "missing").status_code == 403
    assert ask("alice", "done").status_code == 409


def test_token_without_agora_setup(calls, monkeypatch):
    monkeypatch.delenv("AGORA_APP_CERTIFICATE")
    assert client.post("/api/v1/voip/token", json={"callId": "c1"}, headers=AUTH).status_code == 503


def test_token_contents():
    token = build_voice_token(APP_ID, CERT, "room", 7, 600, issued_at=1000, salt=5)
    raw = zlib.decompress(base64.b64decode(token[3:]))
    assert APP_ID.encode() in raw and b"room" in raw and CERT.encode() not in raw
    assert token == build_voice_token(APP_ID, CERT, "room", 7, 600, issued_at=1000, salt=5)
    assert token != build_voice_token(APP_ID, "c" * 32, "room", 7, 600, issued_at=1000, salt=5)


# ---------------------------------------------------------------- investigator login
def test_investigator_login(monkeypatch):
    def post(*_a, json=None, **_k):
        ok = json["password"] == "right"
        uid = {"inv@x.org": "inv", "user@x.org": "someone"}.get(json["email"])
        return SimpleNamespace(status_code=200 if ok else 400, json=lambda: {
            "localId": uid, "idToken": "t", "email": json["email"], "expiresIn": "3600"})
    monkeypatch.setattr(investigator.requests, "post", post)

    def login(email, password):
        return client.post("/api/v1/investigator/login", json={"email": email, "password": password}).status_code
    monkeypatch.setenv("FIREBASE_WEB_API_KEY", "k")
    monkeypatch.setenv("INVESTIGATOR_UIDS", "")
    assert login("inv@x.org", "right") == 503
    monkeypatch.setenv("INVESTIGATOR_UIDS", "inv")
    assert login("inv@x.org", "right") == 200
    assert login("inv@x.org", "anything") == 401
    assert login("user@x.org", "right") == 401


# ---------------------------------------------------------------- find a user, save a call
def test_lookup(monkeypatch):
    people = {"bob@x.org": SimpleNamespace(uid="bob", email="bob@x.org", email_verified=True, disabled=False),
              "new@x.org": SimpleNamespace(uid="new", email="new@x.org", email_verified=False, disabled=False),
              "alice@x.org": SimpleNamespace(uid="alice", email="alice@x.org", email_verified=True, disabled=False)}
    monkeypatch.setattr(voip, "find_account", people.get)

    def ask(email, headers=AUTH):
        return client.post("/api/v1/voip/lookup", json={"email": email}, headers=headers)
    assert ask("bob@x.org").json() == {"uid": "bob", "email": "bob@x.org"}
    assert ask("bob@x.org", {}).status_code == 401
    for email in ("new@x.org", "alice@x.org", "nobody@x.org"):
        assert ask(email).status_code == 404


@pytest.fixture
def ended(monkeypatch):
    db = FakeDb(call_logs={}, voip_calls={
        "e1": {"callerUid": "alice", "calleeUid": "bob", "status": "ended", "simulated": True,
               "acceptedAt": datetime.now(timezone.utc) - timedelta(seconds=65)},
        "e2": {"callerUid": "alice", "calleeUid": "bob", "status": "declined"}})
    monkeypatch.setattr(voip, "get_db", lambda: db)
    monkeypatch.setattr(voip, "account_email", lambda uid: f"{uid}@x.org")
    return db


def finish(uid, call):
    return client.post(f"/api/v1/voip/calls/{call}/finish", headers={"Authorization": f"Bearer good:{uid}"})


def test_finish_saves_server_scores(ended):
    session = SimpleNamespace(last_seen=0, summary=lambda: {
        "updates": 3, "ever_alerted": True, "peak_risk_score": 0.9, "alert_wall_seconds": 8.1,
        "risk_timeline": [{"t": 4.0, "risk": 0.9, "instant_risk": 0.9}]})
    session_store.sessions["bob:e1"] = session
    assert finish("bob", "e1").json()["status"] == "High"
    log = ended.store["call_logs"]["voip_e1_bob"]
    assert (log["channel"], log["peerUid"], log["confidenceScore"]) == ("voip", "alice", 0.9)
    assert (log["alertTimeSeconds"], log["riskTimeline"]) == (8.1, [{"t": 4.0, "risk": 0.9}])
    assert log["calibrationProfile"] == "voip" and log["simulated"] is True
    assert log["duration"].startswith("01:0")
    assert finish("bob", "e1").json()["status"] == "High"          # second time: same result
    assert len(ended.store["call_logs"]) == 1


def test_finish_without_analysis_and_for_outsiders(ended):
    assert finish("alice", "e1").json()["status"] == "No speech"
    assert finish("mallory", "e1").status_code == 403
    assert finish("alice", "missing").status_code == 403
    assert finish("alice", "e2").status_code == 409                 # never answered
    assert client.post("/api/v1/voip/calls/e1/finish").status_code == 401
