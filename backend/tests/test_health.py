from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_demo_frontend_is_served_from_root() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "CAVT" in response.text
    assert "/assets/js/auth.js" in response.text
    assert "/assets/css/login.css" in response.text


def test_demo_frontend_assets_are_served() -> None:
    response = client.get("/assets/js/auth.js")

    assert response.status_code == 200
    assert "auth/login" in response.text
    assert "dashboard.html" in response.text
