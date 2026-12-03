from fastapi import APIRouter, UploadFile, File, Query
from .endpoints import predict, risk
from .websocket import detection
import asyncio

router = APIRouter()

# Include all endpoints
router.include_router(predict.router, prefix="/predict", tags=["prediction"])
router.include_router(risk.router, prefix="/risk", tags=["risk"])
# WebSocket endpoint is handled directly in main.py