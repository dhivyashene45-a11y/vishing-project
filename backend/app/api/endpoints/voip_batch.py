"""Simulated caller, batch mode: clips for phone A, received audio from phone B."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from ...core.firebase import get_db
from ...services import voip_batch
from .voip import eval_caller

router = APIRouter()


class StartRequest(BaseModel):
    callId: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    group: Literal["train", "dev", "test"]
    count: int = Field(ge=1, le=60)


def _call(call_id: str) -> dict:
    doc = get_db().collection("voip_calls").document(call_id).get()
    return (doc.to_dict() or {}) if doc.exists else {}


def _batch(batch_id: str) -> dict:
    batch = voip_batch.read_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="No such batch.")
    return batch


@router.post("/voip/batch/start")
def start(req: StartRequest, user: dict = Depends(eval_caller)):
    result = voip_batch.start(req.callId, _call(req.callId), user["uid"], req.group, req.count)
    if isinstance(result, str):
        raise HTTPException(status_code=409, detail=result)
    return result


@router.get("/voip/batch/{batch_id}/clips/{index}")
def clip(batch_id: str, index: int, user: dict = Depends(eval_caller)):
    batch = _batch(batch_id)
    if user["uid"] != batch["caller_uid"]:
        raise HTTPException(status_code=403, detail="Only the caller gets the clips.")
    data = voip_batch.clip_wav(batch, index)
    if data is None:
        raise HTTPException(status_code=404, detail="No clip with this number.")
    return Response(content=data, media_type="audio/wav")


@router.post("/voip/batch/{batch_id}/clips/{index}")
async def upload(batch_id: str, index: int, request: Request, user: dict = Depends(eval_caller),
                 loss_mean: float | None = Query(None, ge=0, le=100), loss_max: float | None = Query(None, ge=0, le=100),
                 mos_min: float | None = Query(None, ge=0, le=500), frozen_rate: float | None = Query(None, ge=0, le=100)):
    """Body: received audio, 16-bit little-endian PCM, 16 kHz, mono. Query: Agora stats during the clip."""
    batch = _batch(batch_id)
    pcm = await request.body()
    network = {k: v for k, v in {"loss_mean": loss_mean, "loss_max": loss_max, "mos_min": mos_min,
                                 "frozen_rate": frozen_rate}.items() if v is not None}
    result = voip_batch.save_received(batch, index, user["uid"], pcm, network)
    if isinstance(result, str):
        raise HTTPException(status_code=409, detail=result)
    return result


@router.get("/voip/batch/{batch_id}/status")
def batch_status(batch_id: str, user: dict = Depends(eval_caller)):
    batch = _batch(batch_id)
    if user["uid"] not in (batch["caller_uid"], batch["callee_uid"]):
        raise HTTPException(status_code=403, detail="Not your batch.")
    return voip_batch.status(batch)


@router.get("/voip/batch/progress")
def progress(user: dict = Depends(eval_caller)):
    return voip_batch.progress()
