from fastapi import APIRouter, UploadFile, File, HTTPException  # type: ignore[reportMissingImports]
import hashlib
import tempfile
import os

router = APIRouter()

# ============================================================
# IN-MEMORY FORENSIC STORE (replace with DB in production)
# ============================================================
FORENSIC_DB = {
    'VF-2026-0041': {
        'case_id': 'VF-2026-0041',
        'caller': '+60123456789',
        'risk': 'HIGH',
        'verdict': 'SPOOF',
        'stored_hash': '3a9f2c8b4d1e6f9a2c5b8d3e6f9a2c5b8d3e6f9a2c5b8d3e6f9a2c5b8d3e6f',
        'recorded_at': '2026-10-01 14:32:05',
        'analysed_at': '2026-10-01 14:32:41',
        'status': 'VERIFIED',
        'sealed': True,
    },
    'VF-2026-0042': {
        'case_id': 'VF-2026-0042',
        'caller': '+60119876543',
        'risk': 'MEDIUM',
        'verdict': 'SUSPICIOUS',
        'stored_hash': 'b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8',
        'recorded_at': '2026-10-01 15:10:00',
        'analysed_at': '2026-10-01 15:10:35',
        'status': 'VERIFIED',
        'sealed': True,
    },
    'VF-2026-0043': {
        'case_id': 'VF-2026-0043',
        'caller': '+60312345678',
        'risk': 'LOW',
        'verdict': 'AUTHENTIC',
        'stored_hash': 'c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2',
        'recorded_at': '2026-10-01 16:00:00',
        'analysed_at': '2026-10-01 16:00:22',
        'status': 'VERIFIED',
        'sealed': True,
    },
}


def compute_sha256(path: str) -> str:
    """Compute SHA-256 hash of a file"""
    sha = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(4096), b''):
            sha.update(chunk)
    return sha.hexdigest()


@router.get("/cases")
async def list_cases():
    """Get all forensic cases"""
    return list(FORENSIC_DB.values())


@router.get("/cases/{case_id}")
async def get_case(case_id: str):
    """Get a single case"""
    case = FORENSIC_DB.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


@router.post("/verify-hash/{case_id}")
async def verify_hash(case_id: str, file: UploadFile = File(...)):
    """
    Live hash verification — receives an audio file, computes its SHA-256,
    and compares against the stored hash for that case.
    """
    case = FORENSIC_DB.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded")

    # Save uploaded file to temp location
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name

        computed = compute_sha256(tmp_path)
        stored = case['stored_hash']

        match = (computed == stored)

        return {
            'case_id': case_id,
            'match': match,
            'stored_hash': stored,
            'computed_hash': computed,
            'status': 'VERIFIED' if match else 'TAMPERED',
            'message': (
                '✅ MATCH — Evidence is unmodified'
                if match else
                '❌ MISMATCH — File has been tampered'
            ),
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Verification failed: {str(e)}")

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)