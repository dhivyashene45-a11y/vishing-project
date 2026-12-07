"""
Real-time (Module 2) WebSocket: stream live call audio, receive rolling risk updates.

Connect:  ws://<host>/ws/detect/{session_id}?sample_rate=16000&dtype=float32&channel=speaker
          channel=voip uses the VoIP threshold and needs the header
          'Authorization: Bearer <Firebase ID token>'. Send only NEW audio: the server keeps the last 6 s.
Send:     binary audio chunks (float32 little-endian by default, or dtype=int16 for PCM16)
Receive:  JSON messages
  {"type": "buffering", "buffered_seconds": 2.0, ...}           until 4 s of audio is buffered
  {"type": "update", "probability": <smoothed risk 0-1>, "verdict": "SPOOF"|"BONAFIDE",
   "risk_score": ..., "smoothed_risk_score": ..., "confidence": "low|medium|high", ...}
  {"type": "alert", ...}                                       once, when the voice is flagged
                                                               for 2 consecutive updates
  {"type": "summary", ...}                                     after the client sends text "end"
"""
import asyncio
import json
import logging

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from google.api_core.exceptions import ResourceExhausted

from ...core.firebase import QUOTA_MESSAGE, get_db, verify_bearer
from ...services.voip_eval import wants_audio
from ...models.wav2vec2_model import CHANNELS, DEFAULT_CHANNEL, get_shared_detector, session_store

router = APIRouter()


def is_in_active_call(call_id: str, uid: str) -> bool:
    doc = get_db().collection("voip_calls").document(call_id).get()
    call = (doc.to_dict() or {}) if doc.exists else {}
    return uid in (call.get("callerUid"), call.get("calleeUid")) and call.get("status") == "accepted"


logger = logging.getLogger("vishing.ws")


def _decode(chunk: bytes, dtype: str) -> np.ndarray:
    if dtype == "int16":
        usable = len(chunk) - len(chunk) % 2
        return np.frombuffer(chunk[:usable], dtype="<i2").astype(np.float32) / 32768.0
    usable = len(chunk) - len(chunk) % 4
    return np.frombuffer(chunk[:usable], dtype="<f4").astype(np.float32)


@router.websocket("/ws/detect/{session_id}")
async def ws_detect(websocket: WebSocket, session_id: str, sample_rate: int = 16000, dtype: str = "float32",
                    channel: str = DEFAULT_CHANNEL):
    if channel not in CHANNELS:
        await websocket.close(code=1008, reason="Unknown channel")
        return
    key = session_id
    if channel == "voip":
        try:
            user = await asyncio.to_thread(verify_bearer, websocket.headers.get("authorization"))
        except Exception:
            await websocket.close(code=1008, reason="Sign-in required")
            return
        try:
            in_call = await asyncio.to_thread(is_in_active_call, session_id, user["uid"])
        except ResourceExhausted:
            await websocket.close(code=1013, reason=QUOTA_MESSAGE)     # 1013 = try again later
            return
        if not in_call:
            await websocket.close(code=1008, reason="You are not in this call")
            return
        key = f"{user['uid']}:{session_id}"       # nobody else can join this session
    await websocket.accept()
    try:
        await asyncio.to_thread(get_shared_detector)     # load once, off the event loop
    except Exception as exc:
        await websocket.send_text(json.dumps({"type": "error", "message": f"Model not available: {exc}"}))
        await websocket.close()
        return
    session = session_store.get(key, channel)
    try:
        keep_audio = channel == "voip" and await asyncio.to_thread(wants_audio, session_id, user["uid"])
    except ResourceExhausted:
        keep_audio = False                    # evaluation audio only; the live check goes on
    if keep_audio and session.audio is None:
        session.audio = []
    logger.info("[VS] detect start session=%s profile=%s", session_id, channel)
    finished = False

    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                code = msg.get("code")
                how = {1000: "normal close", 1001: "app going away", 1005: "no close code",
                       1006: "abnormal: connection lost without a close frame"}.get(code, "other")
                logger.info("[VS] detect socket closed by the phone session=%s code=%s (%s) reason=%s "
                            "after %.0f s of audio", session_id, code, how, msg.get("reason") or "-",
                            session.total_seconds)
                break
            if msg.get("text") is not None:
                text = msg["text"].strip()
                if text.startswith("{"):
                    # {"type": "net", "loss": .., "frozenRate": .., "mos": ..}: Agora remote audio stats
                    try:
                        info = json.loads(text)
                        if info.get("type") == "net":
                            session.set_network({k: v for k, v in info.items()
                                                 if isinstance(v, (int, float)) and not isinstance(v, bool)})
                    except (ValueError, AttributeError):
                        pass
                    continue
                if text.lower() == "end":
                    await websocket.send_text(json.dumps({"type": "summary", **session.summary()}))
                    finished = True
                    break
                continue
            data = msg.get("bytes")
            if not data:
                continue

            audio = _decode(data, dtype)
            result = await asyncio.to_thread(session.add_chunk, audio, sample_rate)

            if result["status"] == "BUFFERING":
                await websocket.send_text(json.dumps({"type": "buffering", **result}))
                continue
            if result["status"] == "SILENT":
                await websocket.send_text(json.dumps({"type": "silence", **result}))
                continue
            if result["status"] == "POOR":
                await websocket.send_text(json.dumps({"type": "poor", **result}))
                continue

            payload = {
                "type": "update",
                "probability": result["call_risk_score"],        # legacy key: the call-level risk
                "verdict": "UNCERTAIN" if not session.can_alert else "SPOOF" if result["is_vishing"] else "BONAFIDE",
                # what the user sees: "AI likely" / "Human likely" / "Uncertain"
                "call_verdict": result["call_verdict"],
                "verdict_enabled": result["verdict_enabled"],
                "risk_score": result["risk_score"],
                "smoothed_risk_score": result["smoothed_risk_score"],
                # whole-call decision: median of all good windows so far
                "call_risk_score": result["call_risk_score"],
                "good_speech_seconds": result["good_speech_seconds"],
                "snr_db": result["snr_db"],
                "confidence": result["confidence_level"],
                "is_vishing": result["is_vishing"],
                "call_seconds": result["call_seconds"],
                "peak_risk_score": result["peak_risk_score"],
                "calibration_profile": result["calibration_profile"],
                "model_version": result["model_version"],
                "rms": result["rms"],
                "sufficient_audio": result["sufficient_audio"],
                # raw model output, before calibration (for checking the channel)
                "raw_log_odds": result["raw_log_odds"],
                "raw_spoof_probability": result["raw_spoof_probability"],
                "windows": [{"p": w["spoof_probability"], "lo": w["log_odds"], "rms": w["rms"]}
                            for w in result["window_scores"]],
                "quiet_windows": result["quiet_windows"],
            }
            await websocket.send_text(json.dumps(payload))
            if result["alert"]:
                await websocket.send_text(json.dumps({
                    **payload, "type": "alert",
                    "message": "⚠️ Potential synthetic (AI-generated) voice detected!",
                }))
    except WebSocketDisconnect as e:
        logger.info("[VS] detect socket disconnected session=%s code=%s", session_id, e.code)
    except Exception:
        logger.exception("[VS] detect socket error session=%s (the phone will reconnect)", session_id)
    finally:
        # A VoIP call that drops for a moment keeps its history and can reconnect
        # (idle sessions expire after 10 minutes).
        if finished or channel != "voip":
            session_store.close(key)
