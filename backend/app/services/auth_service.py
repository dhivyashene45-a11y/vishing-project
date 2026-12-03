import os
import jwt
import datetime
import pyotp
import secrets
import random
from sqlalchemy.orm import Session
from ..models.user import User, MFASession, LoginHistory
from ..database import SessionLocal

class AuthService:
    SECRET_KEY = os.environ.get("JWT_SECRET") or secrets.token_urlsafe(48)
    ALGORITHM = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES = 60
    REFRESH_TOKEN_EXPIRE_DAYS = 7
    
    def __init__(self, db: Session = None):
        self.db = db or SessionLocal()
    
    def register_user(self, username, email, password, phone_number=None):
        """Register new user with email verification"""
        # Check if user exists
        existing = self.db.query(User).filter(
            (User.username == username) | (User.email == email)
        ).first()
        
        if existing:
            return None, "Username or email already exists"
        
        # Create user
        user = User(
            username=username,
            email=email,
            phone_number=phone_number,
            email_verified=False
        )
        user.hash_password(password)
        
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        
        # Generate MFA secret (but not enabled yet)
        user.generate_mfa_secret()
        self.db.commit()
        
        # Send verification email (simplified)
        self._send_verification_email(user.email, user.id)
        
        return user, "Registration successful. Please verify your email."
    
    def login(self, email, password, device_id=None, ip=None):
        """Login with email and password"""
        user = self.db.query(User).filter(User.email == email).first()
        
        if not user:
            return None, "Invalid credentials", None
        
        if not user.verify_password(password):
            return None, "Invalid credentials", None
        
        if not user.email_verified:
            return None, "Please verify your email first", None
        
        if not user.is_active:
            return None, "Account is deactivated", None
        
        # Log login attempt
        login_history = LoginHistory(
            user_id=user.id,
            ip_address=ip,
            device_info=device_id,
            successful=True
        )
        self.db.add(login_history)
        
        # Update last login
        user.last_login = datetime.datetime.utcnow()
        user.last_ip = ip
        
        # Generate tokens
        access_token = self._create_access_token(user.id)
        refresh_token = self._create_refresh_token(user.id)
        
        self.db.commit()
        
        # If MFA enabled, require verification
        if user.mfa_enabled:
            mfa_code = self._generate_mfa_code(user)
            return user, "MFA_CODE_REQUIRED", {
                'access_token': None,
                'refresh_token': None,
                'mfa_required': True,
                'user_id': user.id
            }
        
        return user, "Login successful", {
            'access_token': access_token,
            'refresh_token': refresh_token,
            'user': user.to_dict()
        }
    
    def verify_mfa_login(self, user_id, code):
        """Verify MFA code during login"""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            return None, "User not found"
        
        # Check code
        if user.verify_mfa(code):
            # Generate tokens
            access_token = self._create_access_token(user.id)
            refresh_token = self._create_refresh_token(user.id)
            
            return user, "MFA verified", {
                'access_token': access_token,
                'refresh_token': refresh_token,
                'user': user.to_dict()
            }
        
        # Try recovery code
        if user.verify_recovery_code(code):
            self.db.commit()
            access_token = self._create_access_token(user.id)
            refresh_token = self._create_refresh_token(user.id)
            
            return user, "MFA verified via recovery code", {
                'access_token': access_token,
                'refresh_token': refresh_token,
                'user': user.to_dict()
            }
        
        return None, "Invalid MFA code", None
    
    def _generate_mfa_code(self, user):
        """Generate MFA code"""
        totp = pyotp.TOTP(user.mfa_secret)
        return totp.now()
    
    def _send_verification_email(self, email, user_id):
        """Send email verification link"""
        token = jwt.encode(
            {"user_id": user_id, "exp": datetime.datetime.utcnow() + datetime.timedelta(days=1)},
            self.SECRET_KEY,
            algorithm=self.ALGORITHM
        )
        link = f"http://localhost:8000/api/v1/auth/verify-email?token={token}"
        print(f"Verification link: {link}")
        # In production: send actual email
    
    def _create_access_token(self, user_id):
        expire = datetime.datetime.utcnow() + datetime.timedelta(minutes=self.ACCESS_TOKEN_EXPIRE_MINUTES)
        payload = {"user_id": user_id, "exp": expire, "type": "access"}
        return jwt.encode(payload, self.SECRET_KEY, algorithm=self.ALGORITHM)
    
    def _create_refresh_token(self, user_id):
        expire = datetime.datetime.utcnow() + datetime.timedelta(days=self.REFRESH_TOKEN_EXPIRE_DAYS)
        payload = {"user_id": user_id, "exp": expire, "type": "refresh"}
        return jwt.encode(payload, self.SECRET_KEY, algorithm=self.ALGORITHM)
    
    def verify_token(self, token):
        """Verify JWT token"""
        try:
            payload = jwt.decode(token, self.SECRET_KEY, algorithms=[self.ALGORITHM])
            return payload.get("user_id")
        except jwt.ExpiredSignatureError:
            return None
        except:
            return None
    
    def refresh_token(self, refresh_token):
        """Refresh access token using refresh token"""
        user_id = self.verify_token(refresh_token)
        if not user_id:
            return None
        return self._create_access_token(user_id)
    
    def get_user_by_id(self, user_id):
        return self.db.query(User).filter(User.id == user_id).first()