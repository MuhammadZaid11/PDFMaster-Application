"""Shared pytest fixtures for PDFMaster API tests."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def client() -> TestClient:
    """Return a TestClient configured for the test environment."""
    test_settings = Settings(
        app_name="PDFMaster API",
        app_version="1.0.0",
        environment="test",
        debug=False,
    )
    app = create_app(test_settings)
    return TestClient(app)
