"""
Unit tests for health check endpoint.

Tests the /health endpoint to verify infrastructure setup.
"""

import pytest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


class TestHealthEndpoint:
    """Tests for the health check endpoint."""

    @pytest.fixture
    def client(self):
        """Create test client with mocked dependencies."""
        # Mock database and redis before importing app
        with patch("app.db.session.init_db"), patch("app.db.redis.get_redis", new_callable=AsyncMock):
            from app.main import app

            return TestClient(app)

    def test_health_endpoint_returns_200(self, client):
        """
        Test that /health endpoint returns HTTP 200.

        Requirements: 3.2
        """
        with (
            patch("app.main.check_database_health", new_callable=AsyncMock) as mock_db,
            patch("app.main.check_redis_health", new_callable=AsyncMock) as mock_redis,
        ):

            from app.main import ServiceStatus

            mock_db.return_value = ServiceStatus(status="healthy", message="Connected")
            mock_redis.return_value = ServiceStatus(status="healthy", message="Connected")

            response = client.get("/health")

            assert response.status_code == 200

    def test_health_endpoint_returns_json_structure(self, client):
        """
        Test that /health endpoint returns correct JSON structure.

        Requirements: 3.2, 4.4, 5.3
        """
        with (
            patch("app.main.check_database_health", new_callable=AsyncMock) as mock_db,
            patch("app.main.check_redis_health", new_callable=AsyncMock) as mock_redis,
        ):

            from app.main import ServiceStatus

            mock_db.return_value = ServiceStatus(status="healthy", message="Connected to CockroachDB")
            mock_redis.return_value = ServiceStatus(status="healthy", message="Connected to Redis")

            response = client.get("/health")
            data = response.json()

            # Verify response structure
            assert "status" in data
            assert "timestamp" in data
            assert "services" in data
            assert "database" in data["services"]
            assert "redis" in data["services"]

    def test_health_endpoint_shows_degraded_when_redis_unavailable(self, client):
        """
        Test that /health shows degraded status when Redis is unavailable.

        Requirements: 5.2
        """
        with (
            patch("app.main.check_database_health", new_callable=AsyncMock) as mock_db,
            patch("app.main.check_redis_health", new_callable=AsyncMock) as mock_redis,
        ):

            from app.main import ServiceStatus

            mock_db.return_value = ServiceStatus(status="healthy", message="Connected")
            mock_redis.return_value = ServiceStatus(status="degraded", message="Redis unavailable")

            response = client.get("/health")
            data = response.json()

            assert response.status_code == 200
            assert data["status"] == "degraded"
            assert data["services"]["redis"]["status"] == "degraded"
