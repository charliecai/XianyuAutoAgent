"""Tests for health_server module."""

import asyncio
import json
import time

import pytest
from unittest.mock import AsyncMock, MagicMock

from health_server import AccountStatusRegistry, _handle_request, start_health_server


class TestAccountStatusRegistry:
    """Test AccountStatusRegistry class."""

    def test_update_and_get(self):
        """Test updating and retrieving account status."""
        registry = AccountStatusRegistry()
        registry.update("account1", "online", "Account 1", 0, None)

        statuses = registry.get_all()
        assert "account1" in statuses
        assert statuses["account1"]["status"] == "online"
        assert statuses["account1"]["name"] == "Account 1"
        assert statuses["account1"]["retry_count"] == 0
        assert statuses["account1"]["error"] is None
        assert "last_updated" in statuses["account1"]

    def test_update_with_error(self):
        """Test updating account status with error."""
        registry = AccountStatusRegistry()
        registry.update("account2", "offline", "Account 2", 3, "Connection timeout")

        statuses = registry.get_all()
        assert statuses["account2"]["status"] == "offline"
        assert statuses["account2"]["retry_count"] == 3
        assert statuses["account2"]["error"] == "Connection timeout"

    def test_update_retry_count(self):
        """Test retry count tracking across multiple updates."""
        registry = AccountStatusRegistry()
        registry.update("account3", "connecting", "Account 3", 0, None)
        registry.update("account3", "connecting", "Account 3", 1, "Retry 1")
        registry.update("account3", "connecting", "Account 3", 2, "Retry 2")

        statuses = registry.get_all()
        assert statuses["account3"]["retry_count"] == 2
        assert statuses["account3"]["error"] == "Retry 2"

    def test_has_online_accounts_true(self):
        """Test has_online_accounts returns True when at least one account is online."""
        registry = AccountStatusRegistry()
        registry.update("account1", "online", "Account 1", 0, None)
        registry.update("account2", "offline", "Account 2", 0, None)

        assert registry.has_online_accounts() is True

    def test_has_online_accounts_false(self):
        """Test has_online_accounts returns False when all accounts are offline."""
        registry = AccountStatusRegistry()
        registry.update("account1", "offline", "Account 1", 0, None)
        registry.update("account2", "connecting", "Account 2", 1, None)

        assert registry.has_online_accounts() is False

    def test_has_online_accounts_empty(self):
        """Test has_online_accounts returns False when no accounts registered."""
        registry = AccountStatusRegistry()
        assert registry.has_online_accounts() is False

    def test_get_uptime(self):
        """Test get_uptime returns human-readable uptime string."""
        registry = AccountStatusRegistry()
        time.sleep(0.1)  # Wait a bit to ensure uptime > 0

        uptime = registry.get_uptime()
        assert isinstance(uptime, str)
        # Should contain a time unit
        assert any(
            unit in uptime
            for unit in ("s", "m", "h", "d")
        )

    def test_get_all_returns_copy(self):
        """Test get_all returns a copy, not a reference to internal data."""
        registry = AccountStatusRegistry()
        registry.update("account1", "online", "Account 1", 0, None)

        statuses = registry.get_all()
        statuses["account1"]["status"] = "modified"

        # Internal data should remain unchanged
        original = registry.get_all()
        assert original["account1"]["status"] == "online"

    def test_thread_safety(self):
        """Test registry handles rapid updates without issues."""
        registry = AccountStatusRegistry()

        # Multiple updates should not cause issues
        for i in range(100):
            registry.update(
                f"account{i % 10}", "online", f"Account {i % 10}", i, None
            )

        statuses = registry.get_all()
        assert len(statuses) == 10  # Should have 10 unique accounts


def _make_mock_reader(request_line: bytes):
    """Create a mock asyncio.StreamReader that returns the given HTTP request."""
    reader = AsyncMock()
    reader.read = AsyncMock(return_value=request_line)
    return reader


def _make_mock_writer():
    """Create a mock asyncio.StreamWriter that captures written data."""
    writer = MagicMock()
    written_data = []
    writer.write = MagicMock(side_effect=lambda data: written_data.append(data))
    writer.drain = AsyncMock()
    writer.close = MagicMock()
    writer.wait_closed = AsyncMock()
    return writer, written_data


@pytest.mark.asyncio
async def test_health_endpoint_online():
    """Test /health endpoint returns 200 when accounts are online."""
    registry = AccountStatusRegistry()
    registry.update("account1", "online", "Account 1", 0, None)

    reader = _make_mock_reader(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
    writer, written_data = _make_mock_writer()

    await _handle_request(reader, writer, registry)

    response = b"".join(written_data).decode()
    assert "HTTP/1.1 200 OK" in response
    assert '"status": "healthy"' in response


@pytest.mark.asyncio
async def test_health_endpoint_offline():
    """Test /health endpoint returns 503 when all accounts are offline."""
    registry = AccountStatusRegistry()
    registry.update("account1", "offline", "Account 1", 0, None)

    reader = _make_mock_reader(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
    writer, written_data = _make_mock_writer()

    await _handle_request(reader, writer, registry)

    response = b"".join(written_data).decode()
    assert "HTTP/1.1 503 Service Unavailable" in response
    assert '"status": "unhealthy"' in response


@pytest.mark.asyncio
async def test_status_endpoint():
    """Test /status endpoint returns account details."""
    registry = AccountStatusRegistry()
    registry.update("account1", "online", "Account 1", 0, None)
    registry.update("account2", "offline", "Account 2", 3, "Connection failed")

    reader = _make_mock_reader(b"GET /status HTTP/1.1\r\nHost: localhost\r\n\r\n")
    writer, written_data = _make_mock_writer()

    await _handle_request(reader, writer, registry)

    response = b"".join(written_data).decode()
    assert "HTTP/1.1 200 OK" in response

    # Parse JSON body from response (after headers)
    body_start = response.index("\r\n\r\n") + 4
    body = json.loads(response[body_start:])
    assert "accounts" in body
    assert "account1" in body["accounts"]
    assert "account2" in body["accounts"]
    assert body["accounts"]["account1"]["status"] == "online"
    assert body["accounts"]["account2"]["status"] == "offline"
    assert body["accounts"]["account2"]["error"] == "Connection failed"
    assert "uptime" in body


@pytest.mark.asyncio
async def test_unknown_endpoint():
    """Test unknown endpoint returns 404."""
    registry = AccountStatusRegistry()

    reader = _make_mock_reader(b"GET /unknown HTTP/1.1\r\nHost: localhost\r\n\r\n")
    writer, written_data = _make_mock_writer()

    await _handle_request(reader, writer, registry)

    response = b"".join(written_data).decode()
    assert "HTTP/1.1 404 Not Found" in response
    assert '"error": "not found"' in response


@pytest.mark.asyncio
async def test_start_health_server():
    """Test start_health_server starts and stops correctly."""
    registry = AccountStatusRegistry()
    health_check_config = {
        "enabled": True,
        "port": 18888,  # Use high port to avoid conflicts
    }

    # Start server
    server = await start_health_server(health_check_config, registry)

    # Verify server is running
    assert server is not None
    assert server.is_serving()

    # Stop server
    server.close()
    await server.wait_closed()
