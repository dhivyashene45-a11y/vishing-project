from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "online"


def test_caller_id_risk():
    """The old /risk route was removed; caller-ID risk is now part of call analysis."""
    from main import evaluate_caller_id_risk
    assert evaluate_caller_id_risk("+60123456789") == (0.0, [])
    risk, flags = evaluate_caller_id_risk("Private", verification_status=2)
    assert risk == 1.0
    assert flags == ["NUMBER_HIDDEN", "CARRIER_VERIFICATION_FAILED"]
