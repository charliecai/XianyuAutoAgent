"""Tests for health_server module"""
import asyncio
import pytest
import time
from unittest.mock import MagicMock
from health_server import AccountStatusRegistry, _handle_request, start_health_server


class TestAccountStatusRegistry:
    """Test AccountStatusRegistry class"""

    def test_update_and_get(self):
        """Test updating and retrieving account status"""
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
        """Test updating account status with error"""
        registry = AccountStatusRegistry()
        registry.update("account2", "offline", "Account 2", 3, "Connection timeout")

        statuses = registry.get_all()
        assert statuses["account2"]["status"] == "offline"
        assert statuses["account2"]["retry_count"] == 3
        assert statuses["account2"]["error"] == "Connection timeout"

    def test_update_retry_count(self):
        """Test retry count tracking"""
        registry = AccountStatusRegistry()
        registry.update("account3", "connecting", "Account 3", 0, None)
        registry.update("account3", "connecting", "Account 3", 1, "Retry 1")
        registry.update("account3", "connecting", "Account 3", 2, "Retry 2")

        statuses = registry.get_all()
        assert statuses["account3"]["retry_count"] == 2
        assert statuses["account3"]["error"] == "Retry 2"

    def test_has_online_accounts_true(self):
        """Test has_online_accounts returns True when at least one account is online"""
        registry = AccountStatusRegistry()
        registry.update("account1", "online", "Account 1", 0, None)
        registry.update("account2", "offline", "Account 2", 0, None)

        assert registry.has_online_accounts() is True

    def test_has_online_accounts_false(self):
        """Test has_online_accounts returns False when all accounts are offline"""
        registry = AccountStatusRegistry()
        registry.update("account1", "offline", "Account 1", 0, None)
        registry.update("account2", "connecting", "Account 2", 1, None)

        assert registry.has_online_accounts() is False

    def test_has_online_accounts_empty(self):
        """Test has_online_accounts returns False when no accounts registered"""
        registry = AccountStatusRegistry()
        assert registry.has_online_accounts() is False

    def test_get_uptime(self):
        """Test get_uptime returns human-readable uptime string"""
        registry = AccountStatusRegistry()
        time.sleep(0.1)  # Wait a bit to ensure uptime > 0

        uptime = registry.get_uptime()
        assert isinstance(uptime, str)
        assert "second" in uptime or "minute" in uptime or "hour" in uptime or "day" in uptime

    def test_thread_safety(self):
        """Test registry is thread-safe (basic check)"""
        registry = AccountStatusRegistry()

        # Multiple updates should not cause issues
        for i in range(100):
            registry.update(f"account{i % 10}", "online", f"Account {i % 10}", i, None)

        statuses = registry.get_all()
        assert len(statuses) == 10  # Should have 10 unique accounts


@pytest.mark.asyncio
async def test_health_endpoint_online():
    """Test /health endpoint returns 200 when accounts are online"""
    registry = AccountStatusRegistry()
    registry.update("account1", "online", "Account 1", 0, None)

    # Mock reader and writer
    reader = MagicMock()
    reader.read = asyncio.coroutine(lambda n: b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")

    writer = MagicMock()
    written_data = []

    async def mock_write(data):
        written_data.append(data)

    writer.write = lambda data: written_data.append(data)
    writer.drain = asyncio.coroutine(lambda: None)
    writer.close = lambda: None
    writer.wait_closed = asyncio.coroutine(lambda: None)

    await _handle_request(reader, writer, registry)

    # Check response
    response = b"".join(written_data).decode()
    assert "HTTP/1.1 200 OK" in response
    assert '"status": "healthy"' in response


@pytest.mark.asyncio
async def test_health_endpoint_offline():
    """Test /health endpoint returns 503 when all accounts are offline"""
    registry = AccountStatusRegistry()
    registry.update("account1", "offline", "Account 1", 0, None)

    # Mock reader and writer
    reader = MagicMock()
    reader.read = asyncio.coroutine(lambda n: b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")

    writer = MagicMock()
    written_data = []

    writer.write = lambda data: written_data.append(data)
    writer.drain = asyncio.coroutine(lambda: None)
    writer.close = lambda: None
    writer.wait_closed = asyncio.coroutine(lambda: None)

    await _handle_request(reader, writer, registry)

    # Check response
    response = b"".join(written_data).decode()
    assert "HTTP/1.1 503 Service Unavailable" in response
    assert '"status": "unhealthy"' in response


@pytest.mark.asyncio
async def test_status_endpoint():
    """Test /status endpoint returns account details"""
    registry = AccountStatusRegistry()
    registry.update("account1", "online", "Account 1", 0, None)
    registry.update("account2", "offline", "Account 2", 3, "Connection failed")

    # Mock reader and writer
    reader = MagicMock()
    reader.read = asyncio.coroutine(lambda n: b"GET /status HTTP/1.1\r\nHost: localhost\r\n\r\n")

    writer = MagicMock()
    written_data = []

    writer.write = lambda data: written_data.append(data)
    writer.drain = asyncio.coroutine(lambda: None)
    writer.close = lambda: None
    writer.wait_closed = asyncio.coroutine(lambda: None)

    await _handle_request(reader, writer, registry)

    # Check response
    response = b"".join(written_data).decode()
    assert "HTTP/1.1 200 OK" in response
    assert '"accounts"' in response
    assert '"account1"' in response
    assert '"account2"' in response
    assert '"uptime"' in response
    assert '"online"' in response
    assert '"offline"' in response
    assert '"Connection failed"' in response


@pytest.mark.asyncio
async def test_unknown_endpoint():
    """Test unknown endpoint returns 404"""
    registry = AccountStatusRegistry()

    # Mock reader and writer
    reader = MagicMock()
    reader.read = asyncio.coroutine(lambda n: b"GET /unknown HTTP/1.1\r\nHost: localhost\r\n\r\n")

    writer = MagicMock()
    written_data = []

    writer.write = lambda data: written_data.append(data)
    writer.drain = asyncio.coroutine(lambda: None)
    writer.close = lambda: None
    writer.wait_closed = asyncio.coroutine(lambda: None)

    await _handle_request(reader, writer, registry)

    # Check response
    response = b"".join(written_data).decode()
    assert "HTTP/1.1 404 Not Found" in response


@pytest.mark.asyncio
async def test_start_health_server():
    """Test start_health_server starts and stops correctly"""
    registry = AccountStatusRegistry()
    health_check_config = {
        "enabled": True,
        "port": 8888
    }

    # Start server
    server = await start_health_server(health_check_config, registry)

    # Verify server is running
    assert server is not None
    assert server.is_serving()

    # Stop server
    server.close()
    await server.wait_closed()
