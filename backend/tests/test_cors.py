"""Tests for centralized, secure CORS configuration."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_cors_allows_localhost_5173_with_credentials(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"
    exposed = response.headers.get("access-control-expose-headers", "")
    assert "X-Request-ID" in exposed


def test_cors_preflight_allows_configured_methods_and_headers(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Content-Type,Idempotency-Key",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"
    allow_methods = response.headers["access-control-allow-methods"]
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        assert method in allow_methods


def test_cors_blocks_disallowed_origin(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "https://evil.example"},
    )

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_cors_rejects_wildcard_with_credentials() -> None:
    with pytest.raises(ValueError, match="cannot contain '\\*'"):
        Settings(cors_origins=["*"], cors_allow_credentials=True)


def test_cors_rejects_wildcard_in_production() -> None:
    with pytest.raises(ValueError, match="cannot contain '\\*'"):
        Settings(
            environment="production",
            cors_origins=["*"],
            cors_allow_credentials=False,
        )


def test_cors_parses_comma_separated_env_and_strips_trailing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "http://localhost:5173/, http://127.0.0.1:5173",
    )
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]

    app = create_app(settings)
    test_client = TestClient(app)
    res = test_client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"
