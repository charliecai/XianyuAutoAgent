# Multi-Account Support Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Support multiple independent Xianyu accounts running concurrently, each with its own WebSocket connection, database, and optional custom prompts.

**Architecture:** Multi-instance concurrency using `asyncio.gather()`. Each account gets independent `XianyuLive` + `XianyuReplyBot` + `ChatContextManager` instances, sharing a single global OpenAI Client. A lightweight health-check HTTP server (stdlib only) exposes `/health` and `/status` endpoints.

**Tech Stack:** Python 3.8+, asyncio, PyYAML (new dependency), stdlib `asyncio` HTTP server

---

### Task 1: Add PyYAML dependency

**Files:**
- Modify: `requirements.txt:1-5`

**Step 1: Add PyYAML to requirements.txt**

Add `PyYAML>=6.0` to `requirements.txt`:

```
openai==1.65.5
websockets==13.1
loguru==0.7.3
python-dotenv==1.0.1
requests==2.32.3
PyYAML>=6.0
```

**Step 2: Install the new dependency**

Run: `uv pip install PyYAML`

**Step 3: Commit**

```bash
git add requirements.txt
git commit -m "feat: add PyYAML dependency for multi-account config"
```

---

### Task 2: Create `account_config.py` — config loading module

**Files:**
- Create: `account_config.py`
- Test: `tests/test_account_config.py`

**Step 1: Write the failing tests**

Create `tests/test_account_config.py`:

```python
import os
import pytest
import tempfile
import yaml
from unittest.mock import patch


def test_resolve_env_vars_simple():
    """Test basic ${VAR} substitution."""
    from account_config import resolve_env_vars
    with patch.dict(os.environ, {"MY_KEY": "secret123"}):
        assert resolve_env_vars("${MY_KEY}") == "secret123"


def test_resolve_env_vars_missing_raises():
    """Test that missing env var raises ValueError."""
    from account_config import resolve_env_vars
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError, match="MISSING_VAR"):
            resolve_env_vars("${MISSING_VAR}")


def test_resolve_env_vars_non_string():
    """Test that non-string values pass through unchanged."""
    from account_config import resolve_env_vars
    assert resolve_env_vars(42) == 42
    assert resolve_env_vars(True) is True
    assert resolve_env_vars(None) is None


def test_resolve_env_vars_mixed():
    """Test string with env var embedded in other text."""
    from account_config import resolve_env_vars
    with patch.dict(os.environ, {"HOST": "localhost"}):
        assert resolve_env_vars("http://${HOST}:8080") == "http://localhost:8080"


def test_load_accounts_config_minimal(tmp_path):
    """Test loading a minimal valid config."""
    from account_config import load_accounts_config

    config_content = {
        "defaults": {
            "api_key": "sk-test",
            "model_base_url": "https://api.example.com/v1",
            "model_name": "test-model",
            "heartbeat_interval": 15,
            "token_refresh_interval": 3600,
            "message_expire_time": 300,
            "manual_mode_timeout": 3600,
            "toggle_keywords": "。",
            "simulate_human_typing": False,
        },
        "accounts": [
            {
                "id": "shop1",
                "name": "Test Shop",
                "cookies_str": "unb=123; key=val",
                "enabled": True,
            }
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    config = load_accounts_config(str(config_file))
    assert len(config.accounts) == 1
    assert config.accounts[0].id == "shop1"
    assert config.accounts[0].name == "Test Shop"
    assert config.accounts[0].cookies_str == "unb=123; key=val"
    # Defaults should be merged
    assert config.accounts[0].heartbeat_interval == 15
    assert config.accounts[0].model_name == "test-model"


def test_load_accounts_config_env_var_resolution(tmp_path):
    """Test that ${VAR} in YAML values are resolved from env."""
    from account_config import load_accounts_config

    config_content = {
        "defaults": {
            "api_key": "${TEST_API_KEY}",
            "model_base_url": "https://api.example.com/v1",
            "model_name": "test-model",
            "heartbeat_interval": 15,
            "token_refresh_interval": 3600,
            "message_expire_time": 300,
            "manual_mode_timeout": 3600,
            "toggle_keywords": "。",
            "simulate_human_typing": False,
        },
        "accounts": [
            {
                "id": "shop1",
                "name": "Shop",
                "cookies_str": "${TEST_COOKIES}",
                "enabled": True,
            }
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    with patch.dict(os.environ, {
        "TEST_API_KEY": "sk-resolved",
        "TEST_COOKIES": "unb=999; a=b",
    }):
        config = load_accounts_config(str(config_file))
        assert config.defaults["api_key"] == "sk-resolved"
        assert config.accounts[0].cookies_str == "unb=999; a=b"


def test_load_accounts_config_account_overrides_defaults(tmp_path):
    """Test that account-level config overrides defaults."""
    from account_config import load_accounts_config

    config_content = {
        "defaults": {
            "api_key": "sk-default",
            "model_base_url": "https://api.example.com/v1",
            "model_name": "default-model",
            "heartbeat_interval": 15,
            "token_refresh_interval": 3600,
            "message_expire_time": 300,
            "manual_mode_timeout": 3600,
            "toggle_keywords": "。",
            "simulate_human_typing": False,
        },
        "accounts": [
            {
                "id": "shop1",
                "name": "Shop",
                "cookies_str": "unb=1",
                "enabled": True,
                "model_name": "custom-model",
            }
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    config = load_accounts_config(str(config_file))
    assert config.accounts[0].model_name == "custom-model"


def test_load_accounts_config_disabled_accounts_filtered(tmp_path):
    """Test that disabled accounts are excluded."""
    from account_config import load_accounts_config

    config_content = {
        "defaults": {
            "api_key": "sk-test",
            "model_base_url": "https://api.example.com/v1",
            "model_name": "test-model",
            "heartbeat_interval": 15,
            "token_refresh_interval": 3600,
            "message_expire_time": 300,
            "manual_mode_timeout": 3600,
            "toggle_keywords": "。",
            "simulate_human_typing": False,
        },
        "accounts": [
            {"id": "shop1", "name": "A", "cookies_str": "unb=1", "enabled": True},
            {"id": "shop2", "name": "B", "cookies_str": "unb=2", "enabled": False},
            {"id": "shop3", "name": "C", "cookies_str": "unb=3", "enabled": True},
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    config = load_accounts_config(str(config_file))
    assert len(config.accounts) == 2
    assert config.accounts[0].id == "shop1"
    assert config.accounts[1].id == "shop3"


def test_load_accounts_config_missing_cookies_raises(tmp_path):
    """Test that missing cookies_str raises validation error."""
    from account_config import load_accounts_config

    config_content = {
        "defaults": {
            "api_key": "sk-test",
            "model_base_url": "https://api.example.com/v1",
            "model_name": "test-model",
        },
        "accounts": [
            {"id": "shop1", "name": "A", "enabled": True},  # no cookies_str
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    with pytest.raises(ValueError, match="cookies_str"):
        load_accounts_config(str(config_file))


def test_load_accounts_config_health_check(tmp_path):
    """Test health_check config parsing."""
    from account_config import load_accounts_config

    config_content = {
        "defaults": {
            "api_key": "sk-test",
            "model_base_url": "https://api.example.com/v1",
            "model_name": "test-model",
            "heartbeat_interval": 15,
            "token_refresh_interval": 3600,
            "message_expire_time": 300,
            "manual_mode_timeout": 3600,
            "toggle_keywords": "。",
            "simulate_human_typing": False,
        },
        "health_check": {"enabled": True, "port": 9090},
        "accounts": [
            {"id": "shop1", "name": "A", "cookies_str": "unb=1", "enabled": True},
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    config = load_accounts_config(str(config_file))
    assert config.health_check["enabled"] is True
    assert config.health_check["port"] == 9090
```

**Step 2: Run tests to verify they fail**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_account_config.py -v`
Expected: FAIL (module not found)

**Step 3: Write the implementation**

Create `account_config.py`:

```python
"""Multi-account configuration loader.

Loads account configurations from YAML file with ${ENV_VAR} resolution.
"""

import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import yaml
from loguru import logger


def resolve_env_vars(value: Any) -> Any:
    """Replace ${VAR_NAME} with environment variable values.

    Args:
        value: Value to process. Only strings are resolved.

    Returns:
        Resolved value. Non-string values pass through unchanged.

    Raises:
        ValueError: If referenced environment variable is not defined.
    """
    if not isinstance(value, str):
        return value

    def replacer(match):
        var_name = match.group(1)
        env_val = os.getenv(var_name)
        if env_val is None:
            raise ValueError(f"环境变量 {var_name} 未定义")
        return env_val

    return re.sub(r'\$\{(\w+)\}', replacer, value)


def _resolve_dict(d: dict) -> dict:
    """Recursively resolve env vars in a dictionary."""
    resolved = {}
    for key, value in d.items():
        if isinstance(value, dict):
            resolved[key] = _resolve_dict(value)
        elif isinstance(value, list):
            resolved[key] = [_resolve_dict(item) if isinstance(item, dict) else resolve_env_vars(item) for item in value]
        else:
            resolved[key] = resolve_env_vars(value)
    return resolved


@dataclass
class AccountConfig:
    """Configuration for a single account."""
    id: str
    name: str
    cookies_str: str
    enabled: bool = True
    prompts_dir: Optional[str] = None
    # Merged from defaults
    model_name: str = "qwen-max"
    model_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    api_key: str = ""
    heartbeat_interval: int = 15
    heartbeat_timeout: int = 5
    token_refresh_interval: int = 3600
    token_retry_interval: int = 300
    message_expire_time: int = 300
    manual_mode_timeout: int = 3600
    toggle_keywords: str = "。"
    simulate_human_typing: bool = False
    refresh_interval: int = 86400
    message_merge_delay: float = 1.0
    max_history: int = 100
    vision_model_enabled: bool = True
    vision_model_name: str = "Qwen/Qwen3-VL-30B-A3B-Instruct"
    vision_model_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    vision_api_key: str = ""
    vision_max_tokens: int = 1000
    vision_temperature: float = 0.2


@dataclass
class AppConfig:
    """Top-level application configuration."""
    defaults: Dict[str, Any]
    accounts: List[AccountConfig]
    health_check: Dict[str, Any] = field(default_factory=lambda: {"enabled": True, "port": 8080})


def load_accounts_config(config_path: str) -> AppConfig:
    """Load and validate multi-account configuration from YAML file.

    Args:
        config_path: Path to accounts.yaml file.

    Returns:
        Parsed and validated AppConfig.

    Raises:
        FileNotFoundError: If config file doesn't exist.
        ValueError: If config is invalid (missing required fields).
    """
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        raw_config = yaml.safe_load(f)

    # Resolve env vars in the entire config
    resolved_config = _resolve_dict(raw_config)

    defaults = resolved_config.get("defaults", {})
    health_check = resolved_config.get("health_check", {"enabled": True, "port": 8080})
    raw_accounts = resolved_config.get("accounts", [])

    if not raw_accounts:
        raise ValueError("accounts 列表不能为空")

    # Build AccountConfig instances with defaults merged
    accounts = []
    for raw_account in raw_accounts:
        # Skip disabled accounts
        if not raw_account.get("enabled", True):
            continue

        # Validate required fields
        if "id" not in raw_account:
            raise ValueError("每个账号必须有 id 字段")
        if "cookies_str" not in raw_account:
            raise ValueError(f"账号 {raw_account['id']} 缺少 cookies_str 字段")

        # Merge: defaults → account-level overrides
        merged = {**defaults, **raw_account}

        account = AccountConfig(
            id=merged["id"],
            name=merged.get("name", merged["id"]),
            cookies_str=merged["cookies_str"],
            enabled=merged.get("enabled", True),
            prompts_dir=merged.get("prompts_dir"),
            model_name=merged.get("model_name", "qwen-max"),
            model_base_url=merged.get("model_base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            api_key=merged.get("api_key", ""),
            heartbeat_interval=int(merged.get("heartbeat_interval", 15)),
            heartbeat_timeout=int(merged.get("heartbeat_timeout", 5)),
            token_refresh_interval=int(merged.get("token_refresh_interval", 3600)),
            token_retry_interval=int(merged.get("token_retry_interval", 300)),
            message_expire_time=int(merged.get("message_expire_time", 300)),
            manual_mode_timeout=int(merged.get("manual_mode_timeout", 3600)),
            toggle_keywords=merged.get("toggle_keywords", "。"),
            simulate_human_typing=bool(merged.get("simulate_human_typing", False)),
            refresh_interval=int(merged.get("refresh_interval", 86400)),
            message_merge_delay=float(merged.get("message_merge_delay", 1.0)),
            max_history=int(merged.get("max_history", 100)),
            vision_model_enabled=bool(merged.get("vision_model_enabled", True)),
            vision_model_name=merged.get("vision_model_name", "Qwen/Qwen3-VL-30B-A3B-Instruct"),
            vision_model_base_url=merged.get("vision_model_base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            vision_api_key=merged.get("vision_api_key", merged.get("api_key", "")),
            vision_max_tokens=int(merged.get("vision_max_tokens", 1000)),
            vision_temperature=float(merged.get("vision_temperature", 0.2)),
        )
        accounts.append(account)

    if not accounts:
        raise ValueError("没有启用的账号")

    logger.info(f"已加载 {len(accounts)} 个账号配置: {[a.id for a in accounts]}")

    return AppConfig(defaults=defaults, accounts=accounts, health_check=health_check)
```

**Step 4: Run tests to verify they pass**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_account_config.py -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add account_config.py tests/test_account_config.py
git commit -m "feat: add account_config module for multi-account YAML config loading"
```

---

### Task 3: Create `health_server.py` — stdlib HTTP health check

**Files:**
- Create: `health_server.py`
- Test: `tests/test_health_server.py`

**Step 1: Write the failing tests**

Create `tests/test_health_server.py`:

```python
import asyncio
import json
import urllib.request
import pytest
from datetime import datetime

from health_server import AccountStatusRegistry, start_health_server


@pytest.fixture
def registry():
    return AccountStatusRegistry()


def test_registry_update_and_get(registry):
    """Test updating and retrieving account status."""
    registry.update("shop1", "online", name="Test Shop")
    status = registry.get_all()
    assert "shop1" in status
    assert status["shop1"]["status"] == "online"
    assert status["shop1"]["name"] == "Test Shop"


def test_registry_update_error(registry):
    """Test updating account status with error."""
    registry.update("shop1", "error", error="Cookie expired")
    status = registry.get_all()
    assert status["shop1"]["status"] == "error"
    assert status["shop1"]["error"] == "Cookie expired"


def test_registry_retry_count(registry):
    """Test retry count tracking."""
    registry.update("shop1", "reconnecting", retry_count=3)
    status = registry.get_all()
    assert status["shop1"]["retry_count"] == 3


def test_registry_has_online_accounts(registry):
    """Test checking if any account is online."""
    registry.update("shop1", "offline")
    assert registry.has_online_accounts() is False
    registry.update("shop2", "online")
    assert registry.has_online_accounts() is True


@pytest.mark.asyncio
async def test_health_endpoint():
    """Test /health endpoint returns 200 when at least one account is online."""
    registry = AccountStatusRegistry()
    registry.update("shop1", "online", name="Test")

    server = await start_health_server(
        health_check_config={"enabled": True, "port": 0},  # port 0 = random available
        registry=registry,
    )
    port = server.sockets[0].getsockname()[1]

    try:
        url = f"http://127.0.0.1:{port}/health"
        loop = asyncio.get_event_loop()
        response_data = await loop.run_in_executor(None, lambda: urllib.request.urlopen(url).read())
        data = json.loads(response_data)
        assert data["status"] == "healthy"
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_status_endpoint():
    """Test /status endpoint returns account details."""
    registry = AccountStatusRegistry()
    registry.update("shop1", "online", name="Shop A")
    registry.update("shop2", "reconnecting", name="Shop B", retry_count=2, error="timeout")

    server = await start_health_server(
        health_check_config={"enabled": True, "port": 0},
        registry=registry,
    )
    port = server.sockets[0].getsockname()[1]

    try:
        url = f"http://127.0.0.1:{port}/status"
        loop = asyncio.get_event_loop()
        response_data = await loop.run_in_executor(None, lambda: urllib.request.urlopen(url).read())
        data = json.loads(response_data)
        assert "accounts" in data
        assert data["accounts"]["shop1"]["status"] == "online"
        assert data["accounts"]["shop2"]["retry_count"] == 2
    finally:
        server.close()
        await server.wait_closed()
```

**Step 2: Run tests to verify they fail**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_health_server.py -v`
Expected: FAIL

**Step 3: Write the implementation**

Create `health_server.py`:

```python
"""Health check HTTP server using asyncio stdlib.

Provides /health (liveness probe) and /status (account details) endpoints.
"""

import asyncio
import json
import time
from datetime import datetime
from typing import Any, Dict, Optional

from loguru import logger


class AccountStatusRegistry:
    """Thread-safe registry for tracking account connection status."""

    def __init__(self):
        self._accounts: Dict[str, Dict[str, Any]] = {}
        self._start_time = time.time()

    def update(
        self,
        account_id: str,
        status: str,
        name: str = "",
        retry_count: int = 0,
        error: Optional[str] = None,
    ):
        """Update the status of an account.

        Args:
            account_id: Unique account identifier.
            status: Current status (online, offline, reconnecting, error).
            name: Display name of the account.
            retry_count: Number of reconnection attempts.
            error: Error message if applicable.
        """
        now = datetime.now().isoformat()
        if account_id not in self._accounts:
            self._accounts[account_id] = {"connected_since": None}

        entry = self._accounts[account_id]
        entry["status"] = status
        entry["name"] = name or entry.get("name", account_id)
        entry["last_heartbeat"] = now
        entry["retry_count"] = retry_count

        if status == "online" and entry.get("connected_since") is None:
            entry["connected_since"] = now
        elif status != "online":
            entry["connected_since"] = None

        if error:
            entry["error"] = error
        elif "error" in entry:
            del entry["error"]

    def get_all(self) -> Dict[str, Dict[str, Any]]:
        """Return a copy of all account statuses."""
        return {k: dict(v) for k, v in self._accounts.items()}

    def has_online_accounts(self) -> bool:
        """Check if at least one account is online."""
        return any(a["status"] == "online" for a in self._accounts.values())

    def get_uptime(self) -> str:
        """Return human-readable uptime string."""
        elapsed = int(time.time() - self._start_time)
        hours, remainder = divmod(elapsed, 3600)
        minutes, _ = divmod(remainder, 60)
        return f"{hours}h{minutes}m"


async def _handle_request(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, registry: AccountStatusRegistry):
    """Handle a single HTTP request."""
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
        request_text = request_line.decode("utf-8", errors="replace").strip()

        # Read remaining headers (discard them)
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=5.0)
            if line == b"\r\n" or line == b"\n" or line == b"":
                break

        # Parse path from request line (e.g., "GET /health HTTP/1.1")
        parts = request_text.split(" ")
        path = parts[1] if len(parts) >= 2 else "/"

        if path == "/health":
            is_healthy = registry.has_online_accounts()
            status_code = 200 if is_healthy else 503
            status_text = "OK" if is_healthy else "Service Unavailable"
            body = json.dumps({"status": "healthy" if is_healthy else "unhealthy"})
        elif path == "/status":
            status_code = 200
            status_text = "OK"
            body = json.dumps({
                "accounts": registry.get_all(),
                "uptime": registry.get_uptime(),
            }, ensure_ascii=False, default=str)
        else:
            status_code = 404
            status_text = "Not Found"
            body = json.dumps({"error": "not found"})

        response = (
            f"HTTP/1.1 {status_code} {status_text}\r\n"
            f"Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(body.encode('utf-8'))}\r\n"
            f"Connection: close\r\n"
            f"\r\n"
            f"{body}"
        )
        writer.write(response.encode("utf-8"))
        await writer.drain()
    except Exception as e:
        logger.debug(f"Health server request error: {e}")
    finally:
        writer.close()


async def start_health_server(
    health_check_config: Dict[str, Any],
    registry: AccountStatusRegistry,
) -> asyncio.AbstractServer:
    """Start the health check HTTP server.

    Args:
        health_check_config: Dict with 'enabled' and 'port' keys.
        registry: AccountStatusRegistry instance to query status from.

    Returns:
        asyncio.Server instance (for testing cleanup).
    """
    port = health_check_config.get("port", 8080)

    async def handler(reader, writer):
        await _handle_request(reader, writer, registry)

    server = await asyncio.start_server(handler, "0.0.0.0", port)
    logger.info(f"Health check server started on port {port}")
    return server
```

**Step 4: Run tests to verify they pass**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_health_server.py -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add health_server.py tests/test_health_server.py
git commit -m "feat: add stdlib health check HTTP server with /health and /status endpoints"
```

---

### Task 4: Modify `context_manager.py` — parameterize db_path

**Files:**
- Modify: `context_manager.py:16` (already supports `db_path` param — verify only)

**Step 1: Verify current implementation**

The current `ChatContextManager.__init__` at line 16 already accepts `db_path` parameter:

```python
def __init__(self, max_history=None, db_path="data/chat_history.db"):
```

No code change needed. The `_init_db()` method at line 35-37 already creates directories:

```python
db_dir = os.path.dirname(self.db_path)
if db_dir and not os.path.exists(db_dir):
    os.makedirs(db_dir)
```

**Step 2: Write a test to verify parameterized db_path works**

Add to `tests/test_context_manager.py`:

```python
import os
import pytest
from context_manager import ChatContextManager


def test_custom_db_path(tmp_path):
    """Test ChatContextManager with custom db_path creates correct directory and file."""
    db_path = str(tmp_path / "shop1" / "chat_history.db")
    cm = ChatContextManager(db_path=db_path)
    assert os.path.exists(db_path)
    assert cm.db_path == db_path


def test_add_and_get_messages(tmp_path):
    """Test basic message persistence with custom db_path."""
    db_path = str(tmp_path / "test" / "chat.db")
    cm = ChatContextManager(db_path=db_path)

    cm.add_message_by_chat("chat1", "user1", "item1", "user", "hello")
    cm.add_message_by_chat("chat1", "seller1", "item1", "assistant", "hi there")

    context = cm.get_context_by_chat("chat1")
    assert len(context) == 2
    assert context[0]["role"] == "user"
    assert context[0]["content"] == "hello"
    assert context[1]["role"] == "assistant"
```

**Step 3: Run tests**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_context_manager.py -v`
Expected: PASS

**Step 4: Commit**

```bash
git add tests/test_context_manager.py
git commit -m "test: add context_manager tests for parameterized db_path"
```

---

### Task 5: Modify `XianyuApis.py` — accept cookies parameter

**Files:**
- Modify: `XianyuApis.py:11-30`

**Step 1: Write the failing test**

Create `tests/test_xianyu_apis.py`:

```python
from XianyuApis import XianyuApis


def test_init_with_cookies():
    """Test XianyuApis initializes with provided cookies."""
    cookies = {"unb": "12345", "_m_h5_tk": "abc_123"}
    api = XianyuApis(cookies=cookies)
    assert api.session.cookies.get("unb") == "12345"
    assert api.session.cookies.get("_m_h5_tk") == "abc_123"


def test_init_without_cookies():
    """Test XianyuApis initializes without cookies (backward compat)."""
    api = XianyuApis()
    # Should not raise, session should have no cookies
    assert api.session.cookies.get("unb") is None
```

**Step 2: Run tests to verify they fail**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_xianyu_apis.py -v`
Expected: FAIL (XianyuApis.__init__ doesn't accept cookies param)

**Step 3: Modify XianyuApis.__init__**

Edit `XianyuApis.py:12` — change `def __init__(self):` to accept an optional `cookies` param and add `self.account_id` for logging:

```python
class XianyuApis:
    def __init__(self, cookies=None, account_id="default"):
        self.account_id = account_id
        self.url = 'https://h5api.m.goofish.com/h5/mtop.taobao.idlemessage.pc.login.token/1.0/'
        self.session = requests.Session()
        self.session.headers.update({
            # ... existing headers unchanged ...
        })
        if cookies:
            self.session.cookies.update(cookies)
```

Also update `update_env_cookies()` to accept an optional `env_key` parameter for multi-account cookie persistence. Modify `XianyuApis.py:56-87`:

```python
    def update_env_cookies(self, env_key="COOKIES_STR"):
        """Update .env file with current cookies.

        Args:
            env_key: The environment variable key to update.
        """
        try:
            cookie_str = '; '.join([f"{cookie.name}={cookie.value}" for cookie in self.session.cookies])

            env_path = os.path.join(os.getcwd(), '.env')
            if not os.path.exists(env_path):
                logger.warning(f"[{self.account_id}] .env文件不存在，无法更新{env_key}")
                return

            with open(env_path, 'r', encoding='utf-8') as f:
                env_content = f.read()

            if f'{env_key}=' in env_content:
                new_env_content = re.sub(
                    rf'{env_key}=.*',
                    f'{env_key}={cookie_str}',
                    env_content
                )
                with open(env_path, 'w', encoding='utf-8') as f:
                    f.write(new_env_content)
                logger.debug(f"[{self.account_id}] 已更新.env文件中的{env_key}")
            else:
                logger.warning(f"[{self.account_id}] .env文件中未找到{env_key}配置项")
        except Exception as e:
            logger.warning(f"[{self.account_id}] 更新.env文件失败: {str(e)}")
```

Add `[account_id]` prefix to all logger calls in `XianyuApis.py` (replace `logger.xxx("` with `logger.xxx(f"[{self.account_id}] `).

**Step 4: Run tests**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_xianyu_apis.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add XianyuApis.py tests/test_xianyu_apis.py
git commit -m "refactor: parameterize XianyuApis to accept cookies and account_id"
```

---

### Task 6: Modify `XianyuAgent.py` — inject client, account_id, prompts_dir

**Files:**
- Modify: `XianyuAgent.py:8-65`

**Step 1: Write the failing test**

Create `tests/test_xianyu_agent.py`:

```python
import os
import pytest
from unittest.mock import MagicMock

from XianyuAgent import XianyuReplyBot


def test_init_with_injected_client(tmp_path):
    """Test XianyuReplyBot uses injected client instead of creating one."""
    # Create minimal prompt files
    prompts_dir = str(tmp_path / "prompts")
    os.makedirs(prompts_dir, exist_ok=True)
    for name in ["classify_prompt", "price_prompt", "tech_prompt", "default_prompt"]:
        (tmp_path / "prompts" / f"{name}.txt").write_text(f"test prompt for {name}")

    mock_client = MagicMock()
    bot = XianyuReplyBot(client=mock_client, account_id="shop1", prompts_dir=prompts_dir)

    assert bot.client is mock_client
    assert bot.account_id == "shop1"
    assert "classify" in bot.agents
    assert "price" in bot.agents
    assert "tech" in bot.agents
    assert "default" in bot.agents


def test_custom_prompts_dir_override(tmp_path):
    """Test that prompts_dir overrides default prompts directory."""
    # Create custom prompts
    custom_dir = str(tmp_path / "custom_prompts")
    os.makedirs(custom_dir, exist_ok=True)
    (tmp_path / "custom_prompts" / "price_prompt.txt").write_text("custom price prompt")

    # Create default prompts for fallback
    default_dir = str(tmp_path / "prompts")
    os.makedirs(default_dir, exist_ok=True)
    for name in ["classify_prompt", "price_prompt", "tech_prompt", "default_prompt"]:
        (tmp_path / "prompts" / f"{name}.txt").write_text(f"default {name}")

    mock_client = MagicMock()
    bot = XianyuReplyBot(
        client=mock_client,
        account_id="shop2",
        prompts_dir=custom_dir,
        default_prompts_dir=default_dir,
    )

    # price_prompt should use custom, others should fall back to default
    assert bot.price_prompt == "custom price prompt"
    assert bot.classify_prompt == "default classify_prompt"
```

**Step 2: Run tests to verify they fail**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_xianyu_agent.py -v`
Expected: FAIL

**Step 3: Modify XianyuReplyBot.__init__**

Edit `XianyuAgent.py:8-65`. Change the constructor to accept injected parameters:

```python
class XianyuReplyBot:
    def __init__(self, client=None, account_id="default", prompts_dir=None, default_prompts_dir="prompts"):
        """Initialize the reply bot.

        Args:
            client: OpenAI client instance (shared across accounts).
            account_id: Unique account identifier for logging.
            prompts_dir: Account-specific prompts directory (optional override).
            default_prompts_dir: Default prompts directory for fallback.
        """
        self.account_id = account_id
        # Use injected client or create one (for backward compat during migration)
        if client is not None:
            self.client = client
        else:
            self.client = OpenAI(
                api_key=os.getenv("API_KEY"),
                base_url=os.getenv("MODEL_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            )
        self._init_system_prompts(prompts_dir, default_prompts_dir)
        self._init_agents()
        self.router = IntentRouter(self.agents['classify'])
        self.last_intent = None
```

Modify `_init_system_prompts` to accept `prompts_dir` and `default_prompts_dir`:

```python
    def _init_system_prompts(self, prompts_dir=None, default_prompts_dir="prompts"):
        """Initialize agent prompts with optional account-level override.

        Loading priority (highest to lowest):
        1. {prompts_dir}/{name}.txt (account-specific, if prompts_dir is set)
        2. {default_prompts_dir}/hongmacode/{name}.txt (existing priority path)
        3. {default_prompts_dir}/{name}.txt (default shared)
        4. {default_prompts_dir}/{name}_example.txt (example fallback)
        """
        def load_prompt_content(name: str) -> str:
            # 1. Account-specific override
            if prompts_dir:
                account_path = os.path.join(prompts_dir, f"{name}.txt")
                if os.path.exists(account_path):
                    with open(account_path, "r", encoding="utf-8") as f:
                        content = f.read()
                        logger.debug(f"[{self.account_id}] 已加载账号专属 {name} 提示词: {account_path}")
                        return content

            # 2. hongmacode subdirectory
            hongmacode_path = os.path.join(default_prompts_dir, "hongmacode", f"{name}.txt")
            if os.path.exists(hongmacode_path):
                with open(hongmacode_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    logger.debug(f"[{self.account_id}] 已加载 {name} 提示词: {hongmacode_path}")
                    return content

            # 3. Default directory
            default_path = os.path.join(default_prompts_dir, f"{name}.txt")
            if os.path.exists(default_path):
                with open(default_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    logger.debug(f"[{self.account_id}] 已加载 {name} 提示词: {default_path}")
                    return content

            # 4. Example fallback
            example_path = os.path.join(default_prompts_dir, f"{name}_example.txt")
            with open(example_path, "r", encoding="utf-8") as f:
                content = f.read()
                logger.debug(f"[{self.account_id}] 已加载 {name} 示例提示词: {example_path}")
                return content

        try:
            self.classify_prompt = load_prompt_content("classify_prompt")
            self.price_prompt = load_prompt_content("price_prompt")
            self.tech_prompt = load_prompt_content("tech_prompt")
            self.default_prompt = load_prompt_content("default_prompt")
            logger.info(f"[{self.account_id}] 成功加载所有提示词")
        except Exception as e:
            logger.error(f"[{self.account_id}] 加载提示词时出错: {e}")
            raise
```

Also update `BaseAgent._call_llm` at line 225-234 to accept `model_name` instead of reading from env:

```python
    def _call_llm(self, messages: List[Dict], temperature: float = 0.2, model_name: str = None) -> str:
        """Call LLM API."""
        response = self.client.chat.completions.create(
            model=model_name or os.getenv("MODEL_NAME", "qwen-max"),
            messages=messages,
            temperature=temperature,
            max_tokens=500,
            top_p=0.8
        )
        return response.choices[0].message.content
```

**Step 4: Run tests**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_xianyu_agent.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add XianyuAgent.py tests/test_xianyu_agent.py
git commit -m "refactor: inject OpenAI client and prompts_dir into XianyuReplyBot"
```

---

### Task 7: Modify `XianyuLive` in `main.py` — parameterize from AccountConfig

**Files:**
- Modify: `main.py:20-71` (XianyuLive.__init__)
- Modify: `main.py:192-255` (analyze_image — use config instead of env)
- Modify: `main.py:862` (self.myid comparison)
- Modify: `main.py:929` (bot reference)

**Step 1: Modify `XianyuLive.__init__`**

Replace `main.py:20-71` — change constructor to accept `AccountConfig` and `XianyuReplyBot`:

```python
class XianyuLive:
    def __init__(self, account_config, bot, status_registry=None):
        """Initialize XianyuLive for a single account.

        Args:
            account_config: AccountConfig dataclass with all settings.
            bot: XianyuReplyBot instance for this account.
            status_registry: Optional AccountStatusRegistry for health reporting.
        """
        self.account_id = account_config.id
        self.account_name = account_config.name
        self.xianyu = XianyuApis(cookies=None, account_id=self.account_id)
        self.base_url = 'wss://wss-goofish.dingtalk.com/'
        self.cookies_str = account_config.cookies_str
        self.cookies = trans_cookies(self.cookies_str)
        self.xianyu.session.cookies.update(self.cookies)
        self.myid = self.cookies['unb']
        self.device_id = generate_device_id(self.myid)
        self.context_manager = ChatContextManager(
            max_history=account_config.max_history,
            db_path=f"data/{self.account_id}/chat_history.db",
        )
        self.bot = bot
        self.status_registry = status_registry

        # Config from AccountConfig (not env vars)
        self.heartbeat_interval = account_config.heartbeat_interval
        self.heartbeat_timeout = account_config.heartbeat_timeout
        self.last_heartbeat_time = 0
        self.last_heartbeat_response = 0
        self.heartbeat_task = None
        self.ws = None

        self.token_refresh_interval = account_config.token_refresh_interval
        self.token_retry_interval = account_config.token_retry_interval
        self.last_token_refresh_time = 0
        self.current_token = None
        self.token_refresh_task = None
        self.connection_restart_flag = False

        self.manual_mode_conversations = set()
        self.manual_mode_timeout = account_config.manual_mode_timeout
        self.manual_mode_timestamps = {}

        self.message_expire_time = account_config.message_expire_time * 1000
        self.toggle_keywords = account_config.toggle_keywords
        self.simulate_human_typing = account_config.simulate_human_typing

        self.refresh_interval = account_config.refresh_interval
        self.last_refresh_time = 0
        self.item_refresh_task = None

        self.message_merge_delay = account_config.message_merge_delay
        self.chat_locks = {}
        self.pending_messages = {}
        self.typing_status = {}

        # Vision config
        self.vision_model_enabled = account_config.vision_model_enabled
        self.vision_model_name = account_config.vision_model_name
        self.vision_model_base_url = account_config.vision_model_base_url
        self.vision_api_key = account_config.vision_api_key or account_config.api_key
        self.vision_max_tokens = account_config.vision_max_tokens
        self.vision_temperature = account_config.vision_temperature
```

**Step 2: Update all logger calls in XianyuLive to include `[account_id]` prefix**

Add `[{self.account_id}]` to all logger calls within the `XianyuLive` class. For example:
- `logger.info("开始刷新token...")` → `logger.info(f"[{self.account_id}] 开始刷新token...")`

**Step 3: Update `analyze_image` to use instance config instead of env vars**

Replace env var reads in `main.py:205-247` with `self.vision_*` attributes:

```python
    async def analyze_image(self, image_url: str, item_desc: str, user_message: str) -> str:
        """Use vision model to analyze image content."""
        try:
            vision_client = OpenAI(
                api_key=self.vision_api_key,
                base_url=self.vision_model_base_url,
            )
            # ... system_prompt unchanged ...
            response = vision_client.chat.completions.create(
                model=self.vision_model_name,
                messages=[...],  # unchanged
                max_tokens=self.vision_max_tokens,
                temperature=self.vision_temperature,
            )
            # ... rest unchanged ...
```

**Step 4: Update `handle_message_original` to use `self.bot` instead of global `bot`**

In `main.py:929` change:
```python
# Before:
bot_reply = bot.generate_reply(...)
# After:
bot_reply = self.bot.generate_reply(...)
```

In `main.py:944` change:
```python
# Before:
if bot.last_intent == "price":
# After:
if self.bot.last_intent == "price":
```

**Step 5: Update `handle_message_original` to use `self.vision_model_enabled` instead of env**

In `main.py:913` change:
```python
# Before:
if send_image and os.getenv("VISION_MODEL_ENABLED", "true").lower() == "true":
# After:
if send_image and self.vision_model_enabled:
```

**Step 6: Update status registry on connect/disconnect**

In `main.py:1047` (after successful WebSocket connect), add:
```python
if self.status_registry:
    self.status_registry.update(self.account_id, "online", name=self.account_name)
```

In reconnect/error sections, add:
```python
if self.status_registry:
    self.status_registry.update(self.account_id, "reconnecting", name=self.account_name, retry_count=retry_count)
```

**Step 7: Remove `sys.exit()` calls in XianyuLive**

The `XianyuApis.get_token()` calls `sys.exit()` on failure. For multi-account, this should raise an exception instead so only the affected account stops. Change `XianyuApis.py:145-146` and `155-156`:

```python
# Before:
sys.exit(1)
# After:
raise RuntimeError(f"[{self.account_id}] Cookie已完全失效，需要更新")
```

**Step 8: Commit**

```bash
git add main.py XianyuApis.py
git commit -m "refactor: parameterize XianyuLive from AccountConfig, remove global state"
```

---

### Task 8: Rewrite `main.py` entry point — multi-account startup

**Files:**
- Modify: `main.py:1170-1239` (replace `check_and_complete_env` + `__main__` block)

**Step 1: Write the new entry point**

Replace `main.py:1170-1239` with:

```python
async def run_account(account_id: str, live: 'XianyuLive', status_registry):
    """Run a single account with independent fault tolerance.

    Args:
        account_id: Account identifier for logging.
        live: XianyuLive instance for this account.
        status_registry: Health status registry.
    """
    retry_count = 0
    while True:
        try:
            logger.info(f"[{account_id}] 启动账号...")
            if status_registry:
                status_registry.update(account_id, "connecting", name=live.account_name)
            await live.main()
            retry_count = 0
        except Exception as e:
            retry_count += 1
            delay = min(5 * retry_count, 60)
            logger.error(f"[{account_id}] 连接异常: {e}，{delay}秒后重连 (第{retry_count}次)")
            if status_registry:
                status_registry.update(
                    account_id, "reconnecting",
                    name=live.account_name,
                    retry_count=retry_count,
                    error=str(e),
                )
            await asyncio.sleep(delay)


async def async_main():
    """Multi-account async entry point."""
    from account_config import load_accounts_config
    from health_server import AccountStatusRegistry, start_health_server

    config = load_accounts_config("accounts.yaml")

    # Create shared OpenAI client
    client = OpenAI(
        api_key=config.defaults["api_key"],
        base_url=config.defaults.get("model_base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    )

    # Create status registry
    status_registry = AccountStatusRegistry()

    # Create account tasks
    tasks = []
    for account in config.accounts:
        bot = XianyuReplyBot(
            client=client,
            account_id=account.id,
            prompts_dir=account.prompts_dir,
        )
        live = XianyuLive(account, bot, status_registry)
        tasks.append(run_account(account.id, live, status_registry))

    logger.info(f"准备启动 {len(tasks)} 个账号: {[a.id for a in config.accounts]}")

    # Start health server if enabled
    health_tasks = []
    if config.health_check.get("enabled", True):
        health_server = await start_health_server(config.health_check, status_registry)
        health_tasks.append(health_server.serve_forever())

    # Run all accounts concurrently
    await asyncio.gather(*health_tasks, *tasks)


if __name__ == '__main__':
    # Load .env for ${VAR} resolution in accounts.yaml
    if os.path.exists(".env"):
        load_dotenv()
        logger.info("已加载 .env 配置")

    # Configure logging
    log_level = os.getenv("LOG_LEVEL", "DEBUG").upper()
    logger.remove()
    logger.add(
        sys.stderr,
        level=log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
    )
    logger.info(f"日志级别设置为: {log_level}")

    asyncio.run(async_main())
```

**Step 2: Remove old `check_and_complete_env` function**

Delete `main.py:1170-1209` (the `check_and_complete_env` function).

**Step 3: Remove global `bot` variable usage**

The global `bot` variable at line 1236 is no longer needed. Each `XianyuLive` now has `self.bot`.

**Step 4: Commit**

```bash
git add main.py
git commit -m "feat: implement multi-account concurrent startup with independent fault tolerance"
```

---

### Task 9: Create configuration templates

**Files:**
- Create: `accounts.yaml.example`
- Modify: `.env.example:1-32`
- Modify: `.gitignore` (add `accounts.yaml`)

**Step 1: Create accounts.yaml.example**

```yaml
# Multi-account configuration for XianyuAutoAgent
# Copy this file to accounts.yaml and fill in your settings.
# Sensitive values (API keys, cookies) should use ${ENV_VAR} syntax
# and be defined in .env file.

# Global defaults (shared by all accounts, can be overridden per-account)
defaults:
  model_base_url: "${MODEL_BASE_URL}"
  model_name: "qwen-max"
  api_key: "${API_KEY}"
  heartbeat_interval: 15
  token_refresh_interval: 3600
  message_expire_time: 300
  manual_mode_timeout: 3600
  toggle_keywords: "。"
  simulate_human_typing: false
  max_history: 100
  message_merge_delay: 1.0
  refresh_interval: 86400

  # Vision model config
  vision_model_enabled: true
  vision_model_name: "Qwen/Qwen3-VL-30B-A3B-Instruct"
  vision_model_base_url: "${MODEL_BASE_URL}"
  vision_api_key: "${API_KEY}"

# Health check HTTP server
health_check:
  enabled: true
  port: 8080

# Account list
accounts:
  - id: "shop1"                      # Unique ID (used for logs and data directory)
    name: "我的店铺"                   # Display name
    cookies_str: "${SHOP1_COOKIES}"   # Reference .env variable
    enabled: true
    # Optional overrides:
    # prompts_dir: "prompts/shop1"    # Account-specific prompts
    # model_name: "other-model"

  # Uncomment to add more accounts:
  # - id: "shop2"
  #   name: "第二个店铺"
  #   cookies_str: "${SHOP2_COOKIES}"
  #   enabled: true
  #   prompts_dir: "prompts/shop2"
```

**Step 2: Update .env.example**

Add multi-account cookie examples to `.env.example`:

```bash
# LLM Configuration
API_KEY=your_api_key_here
MODEL_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
MODEL_NAME=qwen-max

# Vision Model Configuration
VISION_MODEL_ENABLED=true
VISION_MODEL_NAME=Qwen/Qwen3-VL-30B-A3B-Instruct
VISION_MODEL_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
VISION_API_KEY=your_vision_api_key_here
VISION_MAX_TOKENS=1000
VISION_TEMPERATURE=0.2

# Account Cookies (referenced from accounts.yaml via ${VAR} syntax)
SHOP1_COOKIES=your_shop1_cookies_here
# SHOP2_COOKIES=your_shop2_cookies_here

# Logging
LOG_LEVEL=DEBUG
```

**Step 3: Add accounts.yaml to .gitignore**

Append to `.gitignore`:

```
# Multi-account config (contains account-specific settings)
accounts.yaml
```

**Step 4: Commit**

```bash
git add accounts.yaml.example .env.example .gitignore
git commit -m "feat: add multi-account configuration templates"
```

---

### Task 10: Update XianyuApis cookie persistence for multi-account

**Files:**
- Modify: `XianyuApis.py:32-87` (update_env_cookies to support per-account env key)
- Modify: `main.py` (pass cookie env key to XianyuApis)

**Step 1: Add `cookie_env_key` to XianyuApis**

In `XianyuApis.__init__`, add `cookie_env_key` parameter:

```python
def __init__(self, cookies=None, account_id="default", cookie_env_key="COOKIES_STR"):
    self.account_id = account_id
    self.cookie_env_key = cookie_env_key
    # ... rest unchanged ...
```

Update `clear_duplicate_cookies` to use `self.cookie_env_key`:

```python
def clear_duplicate_cookies(self):
    # ... existing dedup logic unchanged ...
    self.update_env_cookies(self.cookie_env_key)
```

Update `update_env_cookies` to default to `self.cookie_env_key`:

```python
def update_env_cookies(self, env_key=None):
    env_key = env_key or self.cookie_env_key
    # ... rest uses env_key ...
```

**Step 2: Pass cookie_env_key in XianyuLive.__init__**

We need to extract the env var name from `accounts.yaml`. The `cookies_str` field in the YAML is `"${SHOP1_COOKIES}"` — we need to extract `SHOP1_COOKIES` before resolution.

Add a `cookie_env_key` field to `AccountConfig` in `account_config.py`:

```python
@dataclass
class AccountConfig:
    # ... existing fields ...
    cookie_env_key: str = "COOKIES_STR"  # The .env key for this account's cookies
```

In `load_accounts_config`, extract the env key before resolving:

```python
# Before resolving env vars, extract cookie env key from raw value
raw_cookies = raw_account.get("cookies_str", "")
cookie_env_key = "COOKIES_STR"
import re as _re
env_match = _re.match(r'^\$\{(\w+)\}$', str(raw_cookies))
if env_match:
    cookie_env_key = env_match.group(1)

# ... after building AccountConfig ...
account.cookie_env_key = cookie_env_key
```

In `XianyuLive.__init__`:

```python
self.xianyu = XianyuApis(
    cookies=None,
    account_id=self.account_id,
    cookie_env_key=account_config.cookie_env_key,
)
```

**Step 3: Commit**

```bash
git add XianyuApis.py account_config.py main.py
git commit -m "feat: per-account cookie persistence to .env via cookie_env_key"
```

---

### Task 11: Integration test — full multi-account startup

**Files:**
- Create: `tests/test_integration.py`

**Step 1: Write integration test**

```python
import os
import asyncio
import pytest
import yaml
from unittest.mock import MagicMock, AsyncMock, patch

from account_config import load_accounts_config


def test_full_config_loading(tmp_path):
    """Integration test: load config, create all instances, verify isolation."""
    # Create .env vars
    env_vars = {
        "API_KEY": "sk-test",
        "MODEL_BASE_URL": "https://api.example.com/v1",
        "SHOP1_COOKIES": "unb=111; _m_h5_tk=abc_123",
        "SHOP2_COOKIES": "unb=222; _m_h5_tk=def_456",
    }

    config_content = {
        "defaults": {
            "api_key": "${API_KEY}",
            "model_base_url": "${MODEL_BASE_URL}",
            "model_name": "test-model",
            "heartbeat_interval": 15,
            "token_refresh_interval": 3600,
            "message_expire_time": 300,
            "manual_mode_timeout": 3600,
            "toggle_keywords": "。",
            "simulate_human_typing": False,
        },
        "health_check": {"enabled": True, "port": 0},
        "accounts": [
            {"id": "shop1", "name": "Shop A", "cookies_str": "${SHOP1_COOKIES}", "enabled": True},
            {"id": "shop2", "name": "Shop B", "cookies_str": "${SHOP2_COOKIES}", "enabled": True},
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    with patch.dict(os.environ, env_vars):
        config = load_accounts_config(str(config_file))

    assert len(config.accounts) == 2
    assert config.accounts[0].cookies_str == "unb=111; _m_h5_tk=abc_123"
    assert config.accounts[1].cookies_str == "unb=222; _m_h5_tk=def_456"

    # Verify each account has its own identity
    from utils.xianyu_utils import trans_cookies
    cookies1 = trans_cookies(config.accounts[0].cookies_str)
    cookies2 = trans_cookies(config.accounts[1].cookies_str)
    assert cookies1["unb"] == "111"
    assert cookies2["unb"] == "222"


def test_database_isolation(tmp_path):
    """Verify each account gets its own database."""
    from context_manager import ChatContextManager

    cm1 = ChatContextManager(db_path=str(tmp_path / "shop1" / "chat.db"))
    cm2 = ChatContextManager(db_path=str(tmp_path / "shop2" / "chat.db"))

    cm1.add_message_by_chat("chat1", "user1", "item1", "user", "hello from shop1")
    cm2.add_message_by_chat("chat1", "user2", "item2", "user", "hello from shop2")

    # Same chat_id but different databases
    ctx1 = cm1.get_context_by_chat("chat1")
    ctx2 = cm2.get_context_by_chat("chat1")

    assert len(ctx1) == 1
    assert ctx1[0]["content"] == "hello from shop1"
    assert len(ctx2) == 1
    assert ctx2[0]["content"] == "hello from shop2"
```

**Step 2: Run integration test**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/test_integration.py -v`
Expected: PASS

**Step 3: Commit**

```bash
git add tests/test_integration.py
git commit -m "test: add integration tests for multi-account config and database isolation"
```

---

### Task 12: Run all tests and lint

**Step 1: Run full test suite**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m pytest tests/ -v`
Expected: All PASS

**Step 2: Run linting**

Run: `cd /Volumes/software/Projects/XianyuAutoAgent && python -m py_compile account_config.py && python -m py_compile health_server.py && python -m py_compile main.py && python -m py_compile XianyuAgent.py && python -m py_compile XianyuApis.py`
Expected: No errors

**Step 3: Final commit**

```bash
git add -A
git commit -m "feat: complete multi-account support implementation

- Add YAML-based multi-account configuration with ${ENV_VAR} resolution
- Each account runs independently with its own WebSocket, database, and prompts
- Shared OpenAI client across all accounts
- Independent fault tolerance with exponential backoff reconnection
- Health check HTTP server (stdlib) with /health and /status endpoints
- Account-specific prompt override with fallback to defaults
- Per-account cookie persistence to .env
- Comprehensive test coverage"
```

---

## Summary of Changes

| File | Action | Lines Changed (est.) |
|------|--------|---------------------|
| `account_config.py` | Create | ~160 |
| `health_server.py` | Create | ~120 |
| `accounts.yaml.example` | Create | ~45 |
| `main.py` | Modify | ~100 (init + entry point) |
| `XianyuAgent.py` | Modify | ~40 (constructor + prompts) |
| `XianyuApis.py` | Modify | ~30 (constructor + cookies) |
| `context_manager.py` | No change | 0 (already parameterized) |
| `.env.example` | Modify | ~15 |
| `.gitignore` | Modify | ~2 |
| `requirements.txt` | Modify | ~1 |
| `tests/` | Create | ~250 |
| **Total** | | **~760** |
