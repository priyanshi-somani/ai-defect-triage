"""Tests for application health check and baseline gateway."""

def test_health_check(client):
    """Verify GET /api/v1/health returns HTTP 200 and healthy status."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["version"] == "2.0.0-dev"
    assert data["environment"] == "development"


def test_health_check_with_ai_disabled_and_no_gemini_credentials(client, monkeypatch):
    """Verify application operates normally when AI_ENABLED=false and Gemini credentials are absent."""
    from backend.config import settings

    monkeypatch.setattr(settings, "AI_ENABLED", False)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    monkeypatch.setattr(settings, "GEMINI_MODEL", "")

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["version"] == "2.0.0-dev"


def test_root_endpoint(client):
    """Verify root / endpoint returns operational documentation metadata."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "AI-Assisted Bug Triage" in data["message"]
    assert data["docs"] == "/docs"
    assert data["health"] == "/api/v1/health"
