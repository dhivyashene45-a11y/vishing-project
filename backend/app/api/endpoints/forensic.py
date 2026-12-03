from fastapi import APIRouter, HTTPException, UploadFile, File
import tempfile
import os

from app.core.timeutil import utc_iso
from app.services.hash_service import HashVerificationService, ForensicRecord
from app.database import SessionLocal

router = APIRouter()

@router.post("/forensic/upload")
async def upload_for_forensic(
    call_id: str,
    file: UploadFile = File(...),
    verdict: str = "Pending",
    confidence: float = 0.0
):
    """Upload audio for forensic analysis with hash generation"""
    db = SessionLocal()
    service = HashVerificationService(db)
    
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name
        
        record = service.create_forensic_record(
            call_id=call_id,
            audio_path=tmp_path,
            verdict=verdict,
            confidence=confidence
        )
        
        os.unlink(tmp_path)
        
        return {
            'forensic_id': record.id,
            'audio_hash': record.audio_hash,
            'message': 'Forensic record created successfully'
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()

@router.get("/forensic/{forensic_id}")
async def get_forensic_report(forensic_id: int):
    """Get complete forensic report with hash and custody chain"""
    db = SessionLocal()
    service = HashVerificationService(db)
    
    report = service.get_forensic_report(forensic_id)
    if not report:
        raise HTTPException(status_code=404, detail="Forensic record not found")
    
    return report

@router.post("/forensic/{forensic_id}/verify")
async def verify_audio_hash(
    forensic_id: int,
    file: UploadFile = File(...)
):
    """Verify audio file hash matches stored hash"""
    db = SessionLocal()
    service = HashVerificationService(db)
    
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name
        
        verified, current_hash = service.verify_hash(forensic_id, tmp_path)
        
        os.unlink(tmp_path)
        
        record = db.query(ForensicRecord).filter(
            ForensicRecord.id == forensic_id
        ).first()
        
        return {
            'forensic_id': forensic_id,
            'verified': verified,
            'stored_hash': record.audio_hash if record else None,
            'current_hash': current_hash,
            'message': 'Hash matches' if verified else 'Hash mismatch - possible tampering detected'
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()

@router.get("/forensic/{forensic_id}/custody")
async def get_custody_chain(forensic_id: int):
    """Get chain of custody log for a forensic record"""
    db = SessionLocal()
    service = HashVerificationService(db)
    
    logs = service.get_custody_log(forensic_id)
    if not logs:
        raise HTTPException(status_code=404, detail="No custody logs found")
    
    return [
        {
            'action': log.action,
            'timestamp': utc_iso(log.timestamp),
            'user_id': log.user_id,
            'ip_address': log.ip_address,
            'notes': log.notes
        } for log in logs
    ]