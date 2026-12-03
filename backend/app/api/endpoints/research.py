from fastapi import APIRouter, HTTPException, Depends
from app.schemas.consent import ConsentUpdateRequest

router = APIRouter()

# Mock database store
user_consent_db = {}
call_logs_db = {}

@router.post("/consent")
def update_research_consent(request: ConsentUpdateRequest):
    user_consent_db[request.user_id] = {
        "allow_research": request.allow_research,
        "investigator_email": request.investigator_email,
        "investigator_phone": request.investigator_phone,
    }
    return {"status": "success", "message": "Permissions updated successfully"}

@router.get("/investigator/call-logs")
def get_research_call_logs(investigator_email: str, target_user_phone: str):
    # Lookup consent before releasing log data
    for user_id, consent in user_consent_db.items():
        if consent.get("allow_research") and consent.get("investigator_email") == investigator_email:
            return {
                "user_id": user_id,
                "access_granted": True,
                "logs": call_logs_db.get(user_id, [])
            }
    
    raise HTTPException(status_code=403, detail="Research access not granted for this investigator")