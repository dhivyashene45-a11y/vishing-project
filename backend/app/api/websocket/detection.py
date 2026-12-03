"""
Real-time (Module 2) WebSocket: stream live call audio, receive rolling risk updates.

Connect:  ws://<host>/ws/detect/{session_id}?sample_rate=16000&dtype=float32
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

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ...models.wav2vec2_model import get_shared_detector, session_store

router = APIRouter()


def _decode(chunk: bytes, dtype: str) -> np.ndarray:
    if dtype == "int16":
        usable = len(chunk) - len(chunk) % 2
        return np.frombuffer(chunk[:usable], dtype="<i2").astype(np.float32) / 32768.0
    usable = len(chunk) - len(chunk) % 4
    return np.frombuffer(chunk[:usable], dtype="<f4").astype(np.float32)


@router.websocket("/ws/detect/{session_id}")
async def ws_detect(websocket: WebSocket, session_id: str, sample_rate: int = 16000, dtype: str = "float32"):
    await websocket.accept()
    try:
        await asyncio.to_thread(get_shared_detector)     # load once, off the event loop
    except Exception as exc:
        await websocket.send_text(json.dumps({"type": "error", "message": f"Model not available: {exc}"}))
        await websocket.close()
        return
    session = session_store.get(session_id)

    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("text") is not None:
                if msg["text"].strip().lower() == "end":
                    await websocket.send_text(json.dumps({"type": "summary", **session_store.close(session_id)}))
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

            payload = {
                "type": "update",
                "probability": result["smoothed_risk_score"],    # legacy key, now calibrated
                "verdict": "SPOOF" if result["is_vishing"] else "BONAFIDE",
                "risk_score": result["risk_score"],
                "smoothed_risk_score": result["smoothed_risk_score"],
                "confidence": result["confidence_level"],
                "is_vishing": result["is_vishing"],
                "call_seconds": result["call_seconds"],
                "peak_risk_score": result["peak_risk_score"],
            }
            await websocket.send_text(json.dumps(payload))
            if result["alert"]:
                await websocket.send_text(json.dumps({
                    **payload, "type": "alert",
                    "message": "⚠️ Potential synthetic (AI-generated) voice detected!",
                }))
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"Error in WebSocket: {e}")
    finally:
        session_store.close(session_id)
