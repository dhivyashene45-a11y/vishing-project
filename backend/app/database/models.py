from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import datetime

Base = declarative_base()
engine = create_engine('sqlite:///vishing.db')
SessionLocal = sessionmaker(bind=engine)

class CallLog(Base):
    __tablename__ = 'call_logs'
    id = Column(Integer, primary_key=True)
    phone_number = Column(String(20))
    risk_score = Column(Float)
    risk_level = Column(String(20))  # Low, Medium, High
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)
    audio_path = Column(String(200))
    verdict = Column(String(50))  # Human or Synthetic
    confidence = Column(Float)

class ScamNumber(Base):
    __tablename__ = 'scam_numbers'
    id = Column(Integer, primary_key=True)
    phone_number = Column(String(20), unique=True)
    source = Column(String(50))  # MCMC, semak.my, user_report
    added_at = Column(DateTime, default=datetime.datetime.utcnow)

# Create tables
Base.metadata.create_all(engine)