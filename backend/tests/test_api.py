from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_risk_lookup():
    response = client.get("/api/v1/risk?phone_number=0123456789")
    assert response.status_code == 200
    assert "risk_score" in response.json()