from pydantic import BaseModel, EmailStr
from typing import Optional

class ConsentUpdateRequest(BaseModel):
    user_id: int
    allow_research: bool
    investigator_email: Optional[EmailStr] = None
    investigator_phone: Optional[str] = None