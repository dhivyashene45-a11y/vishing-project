from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, Float
from sqlalchemy.ext.declarative import declarative_base
import datetime
import hashlib
import secrets
from passlib.context import CryptContext

Base = declarative_base()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class User(Base):
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    email = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(200), nullable=False)
    phone_number = Column(String(20))
    role = Column(String(20), default='user')  # user, investigator, admin
    
    # MFA fields
    mfa_secret = Column(String(100))
    mfa_enabled = Column(Boolean, default=False)
    mfa_recovery_codes = Column(Text)  # Comma separated backup codes
    
    # Status fields
    email_verified = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_login = Column(DateTime)
    last_ip = Column(String(50))
    
    # Device info
    device_id = Column(String(100))
    push_token = Column(String(200))
    
    def verify_password(self, password):
        return pwd_context.verify(password, self.password_hash)
    
    def hash_password(self, password):
        self.password_hash = pwd_context.hash(password)
    
    def generate_mfa_secret(self):
        import pyotp
        self.mfa_secret = pyotp.random_base32()
        self.mfa_recovery_codes = ','.join(
            secrets.token_hex(4) for _ in range(10)
        )
        return self.mfa_secret
    
    def verify_mfa(self, code):
        import pyotp
        if not self.mfa_secret:
            return False
        totp = pyotp.TOTP(self.mfa_secret)
        return totp.verify(code)
    
    def verify_recovery_code(self, code):
        if not self.mfa_recovery_codes:
            return False
        codes = self.mfa_recovery_codes.split(',')
        if code in codes:
            codes.remove(code)
            self.mfa_recovery_codes = ','.join(codes)
            return True
        return False
    
    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'phone_number': self.phone_number,
            'role': self.role,
            'mfa_enabled': self.mfa_enabled,
            'email_verified': self.email_verified,
            'created_at': self.created_at.isoformat(),
            'last_login': self.last_login.isoformat() if self.last_login else None
        }


class LoginHistory(Base):
    __tablename__ = 'login_history'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    login_time = Column(DateTime, default=datetime.datetime.utcnow)
    ip_address = Column(String(50))
    device_info = Column(String(200))
    successful = Column(Boolean, default=True)


class MFASession(Base):
    __tablename__ = 'mfa_sessions'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    session_token = Column(String(100), unique=True)
    code = Column(String(10))
    expires_at = Column(DateTime)
    verified = Column(Boolean, default=False)
    attempts = Column(Integer, default=0)