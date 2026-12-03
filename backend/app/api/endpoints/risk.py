from fastapi import APIRouter, Query
from ...services.caller_lookup import CallerLookupService

router = APIRouter()
lookup_service = CallerLookupService()

@router.get("/risk")
async def get_risk_score(phone_number: str = Query(..., description="Phone number to check")):
    """Get risk score for a phone number"""
    result = lookup_service.lookup(phone_number)
    
    # Add color coding
    color = "green" if result['risk_label'] == "Low" else "amber" if result['risk_label'] == "Medium" else "red"
    
    return {
        "phone_number": phone_number,
        "risk_score": result['risk_score'],
        "risk_label": result['risk_label'],
        "risk_color": color,
        "source": result['source'],
        "reports": result.get('reports', 0)
    }