# pyright: reportMissingImports=false
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone
from firebase_admin import firestore

router = APIRouter()

# Reference the same Firestore client initialized in main.py
db = firestore.client()

COLLECTION = "access_requests"


# ============================================================
# SCHEMAS
# ============================================================
class AccessRequestCreate(BaseModel):
    userEmail: str
    investigatorEmail: Optional[str] = "investigator@vishingforensics.org"
    totalCalls: Optional[int] = 0
    spoofedCalls: Optional[int] = 0
    realCalls: Optional[int] = 0


class StatusUpdate(BaseModel):
    status: str  # 'pending' | 'accepted' | 'rejected'


# ============================================================
# HELPERS
# ============================================================
def _doc_to_dict(doc):
    """Convert Firestore doc to dict with doc_id"""
    data = doc.to_dict() or {}
    data['doc_id'] = doc.id

    # Normalize timestamp
    if 'requestedAt' in data and hasattr(data['requestedAt'], 'isoformat'):
        data['requestedAt'] = data['requestedAt'].isoformat()
    elif 'requestedAt' not in data:
        data['requestedAt'] = datetime.utcnow().isoformat()

    # Ensure all required fields exist
    data.setdefault('id', doc.id)
    data.setdefault('userEmail', 'Unknown')
    data.setdefault('investigatorEmail', 'investigator@vishingforensics.org')
    data.setdefault('status', 'pending')
    data.setdefault('totalCalls', 0)
    data.setdefault('spoofedCalls', 0)
    data.setdefault('realCalls', 0)
    return data


# ============================================================
# ROUTES
# ============================================================
@router.get("/access-requests")
async def list_access_requests(status: Optional[str] = None):
    """Get all access requests, optionally filtered by status"""
    try:
        ref = db.collection(COLLECTION)
        if status:
            ref = ref.where("status", "==", status)

        docs = ref.stream()
        results = [_doc_to_dict(d) for d in docs]

        # If Firestore is empty, seed demo data once
        if not results and not status:
            results = seed_demo_data()

        # Sort newest first
        results.sort(
            key=lambda x: x.get('requestedAt', ''),
            reverse=True
        )
        return results

    except Exception as e:
        # Firestore not available -> return demo data
        print(f"[Firestore Error] {e}")
        return seed_demo_data()


@router.get("/access-requests/{doc_id}")
async def get_access_request(doc_id: str):
    """Get a single access request"""
    doc = db.collection(COLLECTION).document(doc_id).get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="Request not found")
    return _doc_to_dict(doc)


@router.patch("/access-requests/{doc_id}")
async def update_access_request(doc_id: str, update: StatusUpdate):
    """Update access request status (accept/reject/pending)"""
    if update.status not in ('pending', 'accepted', 'rejected'):
        raise HTTPException(status_code=400, detail="Invalid status")

    doc_ref = db.collection(COLLECTION).document(doc_id)
    doc = doc_ref.get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="Request not found")

    doc_ref.update({
        "status": update.status,
        "updatedAt": datetime.utcnow().isoformat()
    })

    return {
        "success": True,
        "doc_id": doc_id,
        "status": update.status,
        "message": f"Request {doc_id} marked as {update.status}"
    }


@router.post("/access-requests/{doc_id}/accept")
async def accept_request(doc_id: str):
    """Quick accept endpoint"""
    return await update_access_request(doc_id, StatusUpdate(status="accepted"))


@router.post("/access-requests/{doc_id}/reject")
async def reject_request(doc_id: str):
    """Quick reject endpoint"""
    return await update_access_request(doc_id, StatusUpdate(status="rejected"))


@router.post("/access-requests")
async def create_access_request(req: AccessRequestCreate):
    """Create a new access request (called by mobile app)"""
    now = datetime.utcnow().isoformat()
    doc_ref = db.collection(COLLECTION).document()

    payload = {
        'id': f"REQ-{doc_ref.id[:6].upper()}",
        'userEmail': req.userEmail,
        'investigatorEmail': req.investigatorEmail,
        'status': 'pending',
        'requestedAt': now,
        'totalCalls': req.totalCalls,
        'spoofedCalls': req.spoofedCalls,
        'realCalls': req.realCalls,
    }

    doc_ref.set(payload)
    payload['doc_id'] = doc_ref.id
    return {"success": True, "request": payload}


# ============================================================
# SEED DEMO DATA
# ============================================================
def seed_demo_data():
    """Seed Firestore with demo access requests (run once)"""
    demo_requests = [
        {
            'id': 'REQ-9012',
            'userEmail': 'user@example.com',
            'investigatorEmail': 'investigator@vishingforensics.org',
            'status': 'pending',
            'requestedAt': '2026-09-19 10:30:00',
            'totalCalls': 12,
            'spoofedCalls': 3,
            'realCalls': 9
        },
        {
            'id': 'REQ-9015',
            'userEmail': 'finance.officer@enterprise.my',
            'investigatorEmail': 'investigator@vishingforensics.org',
            'status': 'pending',
            'requestedAt': '2026-09-19 09:15:00',
            'totalCalls': 8,
            'spoofedCalls': 2,
            'realCalls': 6
        },
        {
            'id': 'REQ-9018',
            'userEmail': 'ceo@startup.io',
            'investigatorEmail': 'investigator@vishingforensics.org',
            'status': 'pending',
            'requestedAt': '2026-09-18 18:45:00',
            'totalCalls': 15,
            'spoofedCalls': 5,
            'realCalls': 10
        },
        {
            'id': 'REQ-9010',
            'userEmail': 'manager@bank.com',
            'investigatorEmail': 'investigator@vishingforensics.org',
            'status': 'accepted',
            'requestedAt': '2026-09-18 14:20:00',
            'totalCalls': 22,
            'spoofedCalls': 7,
            'realCalls': 15
        },
    ]

    seeded = []
    try:
        for req in demo_requests:
            existing = db.collection(COLLECTION) \
                .where("id", "==", req['id']).limit(1).stream()
            if not any(existing):
                doc_ref = db.collection(COLLECTION).document()
                doc_ref.set(req)
                req['doc_id'] = doc_ref.id
                seeded.append(req)
            else:
                for d in existing:
                    req_copy = {**req, 'doc_id': d.id}
                    seeded.append(req_copy)
    except Exception as e:
        print(f"[Seed Error] {e}")
        # Return demo without doc_ids
        for i, req in enumerate(demo_requests):
            req['doc_id'] = f"demo-{i+1}"
            seeded.append(req)

    return seeded