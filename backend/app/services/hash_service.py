# backend/app/services/hash_service.py
import hashlib
from ..core.timeutil import utc_iso
import datetime
import os
from sqlalchemy import Column, Integer, String, DateTime, Text, Float
from sqlalchemy.orm import declarative_base
Base = declarative_base()

class ForensicRecord(Base):
    __tablename__ = 'forensic_records'
    
    id = Column(Integer, primary_key=True)
    call_id = Column(String(50), nullable=False)
    audio_hash = Column(String(64), nullable=False)
    file_size = Column(Integer)
    file_format = Column(String(20))
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    verdict = Column(String(20))
    confidence = Column(Float)


class CustodyLog(Base):
    __tablename__ = 'custody_logs'
    
    id = Column(Integer, primary_key=True)
    forensic_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    action = Column(String(50))
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)
    ip_address = Column(String(45))
    user_agent = Column(String(200))
    notes = Column(Text)


class HashVerificationService:
    def __init__(self, db_session):
        self.db = db_session
    
    def create_forensic_record(self, call_id, audio_path, verdict, confidence):
        """Create forensic record with SHA-256 hash"""
        # Generate hash
        sha256_hash = hashlib.sha256()
        with open(audio_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        audio_hash = sha256_hash.hexdigest()
        
        # Get file info
        import os
        file_size = os.path.getsize(audio_path)
        file_format = os.path.splitext(audio_path)[1][1:].upper()
        
        record = ForensicRecord(
            call_id=call_id,
            audio_hash=audio_hash,
            file_size=file_size,
            file_format=file_format,
            verdict=verdict,
            confidence=confidence
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        
        # Log creation in custody chain
        self.log_custody_action(
            forensic_id=record.id,
            user_id=1,
            action='created',
            notes='Forensic record created from call recording'
        )
        
        return record
    
    def verify_hash(self, forensic_id, audio_path):
        """Verify audio file hash matches stored hash"""
        record = self.db.query(ForensicRecord).filter(
            ForensicRecord.id == forensic_id
        ).first()
        
        if not record:
            return False, "Forensic record not found"
        
        # Generate hash of current file
        sha256_hash = hashlib.sha256()
        with open(audio_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        current_hash = sha256_hash.hexdigest()
        
        # Compare hashes
        is_verified = current_hash == record.audio_hash
        
        # Log verification attempt
        self.log_custody_action(
            forensic_id=forensic_id,
            user_id=1,
            action='verified' if is_verified else 'verification_failed',
            notes=f'Hash verification: {"PASSED" if is_verified else "FAILED"}'
        )
        
        return is_verified, current_hash
    
    def log_custody_action(self, forensic_id, user_id, action, notes='', ip='', user_agent=''):
        """Log chain of custody action"""
        log = CustodyLog(
            forensic_id=forensic_id,
            user_id=user_id,
            action=action,
            timestamp=datetime.datetime.utcnow(),
            ip_address=ip,
            user_agent=user_agent,
            notes=notes
        )
        self.db.add(log)
        self.db.commit()
        return log
    
    def get_custody_log(self, forensic_id):
        """Get full custody chain for a forensic record"""
        logs = self.db.query(CustodyLog).filter(
            CustodyLog.forensic_id == forensic_id
        ).order_by(CustodyLog.timestamp).all()
        return logs
    
    def get_forensic_report(self, forensic_id):
        """Get complete forensic report with hash and custody chain"""
        record = self.db.query(ForensicRecord).filter(
            ForensicRecord.id == forensic_id
        ).first()
        
        if not record:
            return None
        
        logs = self.get_custody_log(forensic_id)
        
        return {
            'id': record.id,
            'call_id': record.call_id,
            'audio_hash': record.audio_hash,
            'file_size': record.file_size,
            'file_format': record.file_format,
            'created_at': utc_iso(record.created_at),
            'verdict': record.verdict,
            'confidence': record.confidence,
            'custody_chain': [
                {
                    'action': log.action,
                    'timestamp': utc_iso(log.timestamp),
                    'user_id': log.user_id,
                    'ip_address': log.ip_address,
                    'user_agent': log.user_agent,
                    'notes': log.notes
                } for log in logs
            ]
        }