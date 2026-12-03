from fastapi import WebSocket, WebSocketDisconnect, APIRouter
import numpy as np
import asyncio
import json
from ...models.wav2vec2_model import VoiceSpoofDetector

router = APIRouter()

class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {}
        self.detectors: dict[str, VoiceSpoofDetector] = {}
        
    async def connect(self, websocket: WebSocket, session_id: str):
        await websocket.accept()
        self.active_connections[session_id] = websocket
        self.detectors[session_id] = VoiceSpoofDetector()
        
    def disconnect(self, session_id: str):
        if session_id in self.active_connections:
            del self.active_connections[session_id]
        if session_id in self.detectors:
            del self.detectors[session_id]
            
    async def process_audio(self, session_id: str, audio_chunk: bytes):
        """Process a 3-second audio chunk"""
        detector = self.detectors.get(session_id)
        if not detector:
            return None
            
        # Convert bytes to numpy array
        audio_array = np.frombuffer(audio_chunk, dtype=np.float32)
        
        # Get prediction
        result = detector.predict_from_array(audio_array)
        return result

manager = ConnectionManager()

@router.websocket("/ws/detect/{session_id}")
async def ws_detect(websocket: WebSocket, session_id: str):
    await manager.connect(websocket, session_id)
    
    try:
        while True:
            # Receive audio chunk
            audio_data = await websocket.receive_bytes()
            
            # Process chunk
            result = await manager.process_audio(session_id, audio_data)
            
            if result:
                # Send back to client
                await websocket.send_text(json.dumps({
                    'type': 'update',
                    'probability': result['spoof_probability'],
                    'verdict': result['verdict']
                }))
                
                if result['spoof_probability'] > 0.75:
                    await websocket.send_text(json.dumps({
                        'type': 'alert',
                        'probability': result['spoof_probability'],
                        'verdict': result['verdict'],
                        'message': '⚠️ Potential synthetic voice detected!'
                    }))
                
    except WebSocketDisconnect:
        manager.disconnect(session_id)
    except Exception as e:
        print(f"Error in WebSocket: {e}")
        manager.disconnect(session_id)