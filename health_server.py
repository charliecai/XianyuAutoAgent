"""
Health check HTTP server using only stdlib (asyncio.start_server).

Provides /health and /status endpoints for monitoring account connection
status in a multi-account deployment scenario.
"""

import asyncio
import copy
import json
import logging
import threading
import time
from typing import Any, Optional

logger = logging.getLogger(__name__)


class AccountStatusRegistry:
    """Thread-safe registry for tracking account connection statuses.

    Stores per-account connection state (online/offline/connecting) along with
    retry counts and error messages. Provides aggregate health checks.
    """

    def __init__(self) -> None:
        self._statuses: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._start_time = time.monotonic()

    def update(
        self,
        account_id: str,
        status: str,
        name: str = "",
        retry_count: int = 0,
        error: Optional[str] = None,
    ) -> None:
        """Update the status for a given account.

        Args:
            account_id: Unique identifier for the account.
            status: Connection status string (e.g. "online", "offline", "connecting").
            name: Human-readable account name.
            retry_count: Current retry attempt count.
            error: Error message if the account is in a failure state.
        """
        with self._lock:
            self._statuses[account_id] = {
                "status": status,
                "name": name,
                "retry_count": retry_count,
                "error": error,
                "last_updated": time.time(),
            }

    def get_all(self) -> dict[str, dict[str, Any]]:
        """Return a deep copy of all account statuses.

        Returns:
            Dict mapping account_id to its status information.
        """
        with self._lock:
            return copy.deepcopy(self._statuses)

    def has_online_accounts(self) -> bool:
        """Check whether at least one account has 'online' status.

        Returns:
            True if any account is online, False otherwise.
        """
        with self._lock:
            return any(
                entry["status"] == "online" for entry in self._statuses.values()
            )

    def get_uptime(self) -> str:
        """Return a human-readable uptime string since registry creation.

        Format examples: "0s", "45s", "12m30s", "4h30m", "2d5h".

        Returns:
            Human-readable uptime string.
        """
        elapsed = int(time.monotonic() - self._start_time)

        if elapsed < 60:
            return f"{elapsed}s"

        days, remainder = divmod(elapsed, 86400)
        hours, remainder = divmod(remainder, 3600)
        minutes, seconds = divmod(remainder, 60)

        parts: list[str] = []
        if days:
            parts.append(f"{days}d")
        if hours:
            parts.append(f"{hours}h")
        if minutes:
            parts.append(f"{minutes}m")
        if not parts:
            # Less than a minute but > 0 — fallback (shouldn't normally reach here)
            parts.append(f"{seconds}s")

        return "".join(parts)


def _build_response(status_code: int, status_text: str, body: dict) -> bytes:
    """Build a raw HTTP/1.1 response with JSON body.

    Args:
        status_code: HTTP status code (e.g. 200, 404, 503).
        status_text: HTTP status text (e.g. "OK", "Not Found").
        body: Dict to serialise as JSON response body.

    Returns:
        Encoded HTTP response bytes.
    """
    body_bytes = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
    header = (
        f"HTTP/1.1 {status_code} {status_text}\r\n"
        f"Content-Type: application/json; charset=utf-8\r\n"
        f"Content-Length: {len(body_bytes)}\r\n"
        f"Connection: close\r\n"
        f"\r\n"
    )
    return header.encode("utf-8") + body_bytes


async def _handle_request(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    registry: AccountStatusRegistry,
) -> None:
    """Handle a single incoming HTTP request.

    Supports:
        GET /health  — 200 if any account online, else 503.
        GET /status  — 200 with full account details and uptime.
        *            — 404 not found.

    Args:
        reader: asyncio stream reader for the incoming connection.
        writer: asyncio stream writer for the outgoing response.
        registry: The shared account status registry.
    """
    try:
        raw = await reader.read(4096)
        request_line = raw.decode("utf-8", errors="replace").split("\r\n")[0]
        parts = request_line.split(" ")
        path = parts[1] if len(parts) >= 2 else "/"

        if path == "/health":
            if registry.has_online_accounts():
                response = _build_response(200, "OK", {"status": "healthy"})
            else:
                response = _build_response(
                    503, "Service Unavailable", {"status": "unhealthy"}
                )
        elif path == "/status":
            response = _build_response(
                200,
                "OK",
                {
                    "accounts": registry.get_all(),
                    "uptime": registry.get_uptime(),
                },
            )
        else:
            response = _build_response(404, "Not Found", {"error": "not found"})

        writer.write(response)
        await writer.drain()
    except Exception:
        logger.exception("Error handling health check request")
    finally:
        writer.close()
        await writer.wait_closed()


async def start_health_server(
    health_check_config: dict, registry: AccountStatusRegistry
) -> asyncio.Server:
    """Start an asyncio-based HTTP health check server.

    The server listens on the port specified in health_check_config["port"]
    and dispatches incoming connections to _handle_request.

    Args:
        health_check_config: Dict with at least a "port" key (int).
        registry: The shared account status registry.

    Returns:
        The running asyncio.Server instance (caller should close when done).
    """
    port = health_check_config.get("port", 8080)

    async def client_handler(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Closure that binds the registry to each connection handler."""
        await _handle_request(reader, writer, registry)

    server = await asyncio.start_server(client_handler, "0.0.0.0", port)
    logger.info("Health check server started on port %d", port)
    return server
