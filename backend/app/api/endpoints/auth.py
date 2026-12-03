try:
    from fastapi import APIRouter, HTTPException, status  # pyright: ignore[reportMissingImports]
except ImportError:
    # Keep this module importable in environments where FastAPI is not installed.
    class APIRouter:
        def __init__(self, *args, **kwargs):
            pass

        def post(self, *args, **kwargs):
            return lambda function: function

    class HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            self.status_code = status_code
            self.detail = detail
            super().__init__(detail)

    class status:
        HTTP_401_UNAUTHORIZED = 401
        HTTP_400_BAD_REQUEST = 400
try:
    from pydantic import BaseModel, EmailStr as PydanticEmailStr  # pyright: ignore[reportMissingImports]
except ImportError:
    # Keep this module importable when Pydantic is unavailable.
    class BaseModel:
        def __init__(self, **data):
            for key, value in data.items():
                setattr(self, key, value)

    PydanticEmailStr = str
from typing import Optional
import pyotp

EmailStrType = PydanticEmailStr

router = APIRouter(prefix="/auth", tags=["Authentication"])

# In-memory mock database
# Fixed static secret ensures authenticator app stays in sync across server restarts
fake_users_db = {
    "user@example.com": {
        "id": 1,
        "username": "johndoe",
        "email": "user@example.com",
        "password": "password123",
        "is_mfa_enabled": False,
        "mfa_secret": "JBSWY3DPEHPK3PXP",  # Static base32 secret for testing
    }
}

# --- Pydantic Schemas ---
class LoginSchema(BaseModel):
    email: EmailStrType
    password: str

class SetupMFASchema(BaseModel):
    user_id: int

class EnableMFASchema(BaseModel):
    user_id: int
    code: str

class VerifyMFASchema(BaseModel):
    user_id: int
    code: str

class ConsentUpdateRequest(BaseModel):
    user_id: int
    allow_research: bool
    investigator_email: Optional[EmailStrType] = None
    investigator_phone: Optional[str] = None

class RegisterSchema(BaseModel):
    firebase_uid: str
    email: str
    username: str

@router.post("/register")
async def register(data: RegisterSchema):
    # Check if user exists
    if data.email in fake_users_db:
        return {
            "status": "success",
            "user_id": fake_users_db[data.email]["id"],
            "mfa_secret": fake_users_db[data.email]["mfa_secret"]
        }

    # Generate persistent record for new user
    new_user_id = len(fake_users_db) + 1
    fake_users_db[data.email] = {
        "id": new_user_id,
        "firebase_uid": data.firebase_uid,
        "username": data.username,
        "email": data.email,
        "is_mfa_enabled": False,
        "mfa_secret": "JBSWY3DPEHPK3PXP",  # Test TOTP key
    }

    return {
        "status": "success",
        "user_id": new_user_id,
        "secret": "JBSWY3DPEHPK3PXP"
    }
# --- Auth Endpoints ---

@router.post("/login")
async def login(credentials: LoginSchema):
    user = fake_users_db.get(credentials.email)
    
    if not user or user["password"] != credentials.password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    return {
        "success": True,
        "is_mfa_enabled": user["is_mfa_enabled"],
        "user_id": user["id"],
        "secret": user["mfa_secret"],
        "access_token": "mock_jwt_access_token",
        "refresh_token": "mock_jwt_refresh_token",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "email": user["email"],
        }
    }

@router.post("/setup-mfa")
async def setup_mfa(data: SetupMFASchema):
    user = next((u for u in fake_users_db.values() if u["id"] == data.user_id), None)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    return {
        "status": "success",
        "secret": user["mfa_secret"],
        "otpauth_url": pyotp.TOTP(user["mfa_secret"]).provisioning_uri(
            name=user["email"], 
            issuer_name="VishingShield"
        ),
        "recovery_codes": ["REC-1111", "REC-2222", "REC-3333", "REC-4444"]
    }

@router.post("/enable-mfa")
async def enable_mfa(data: EnableMFASchema):
    user = next((u for u in fake_users_db.values() if u["id"] == data.user_id), None)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    totp = pyotp.TOTP(user["mfa_secret"])
    # valid_window=1 allows a 30-second time drift buffer
    if not totp.verify(data.code.strip(), valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 6-digit MFA code"
        )

    user["is_mfa_enabled"] = True
    return {"status": "success", "message": "MFA enabled successfully"}

@router.post("/verify-mfa")
async def verify_mfa(data: VerifyMFASchema):
    user = next((u for u in fake_users_db.values() if u["id"] == data.user_id), None)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    totp = pyotp.TOTP(user["mfa_secret"])
    # valid_window=1 allows a 30-second time drift buffer
    if not totp.verify(data.code.strip(), valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 6-digit MFA code"
        )

    return {
        "status": "success",
        "access_token": "mock_jwt_access_token",
        "refresh_token": "mock_jwt_refresh_token",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "email": user["email"],
        }
    }

@router.post("/consent")
async def update_consent(data: ConsentUpdateRequest):
    user = next((u for u in fake_users_db.values() if u["id"] == data.user_id), None)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    user["consent"] = data.dict()
    return {"status": "success", "message": "Research permissions updated successfully"}