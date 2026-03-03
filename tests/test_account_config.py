"""Tests for account_config module"""
import os
import tempfile
import pytest
from pathlib import Path
from account_config import (
    resolve_env_vars,
    _resolve_dict,
    AccountConfig,
    AppConfig,
    load_accounts_config,
)


class TestResolveEnvVars:
    """Test resolve_env_vars function"""

    def test_simple_substitution(self):
        """Test simple environment variable substitution"""
        os.environ["TEST_VAR"] = "test_value"
        result = resolve_env_vars("${TEST_VAR}")
        assert result == "test_value"
        del os.environ["TEST_VAR"]

    def test_missing_var_raises_error(self):
        """Test that missing environment variable raises ValueError"""
        with pytest.raises(ValueError, match="Environment variable 'NONEXISTENT_VAR' not found"):
            resolve_env_vars("${NONEXISTENT_VAR}")

    def test_non_string_passthrough(self):
        """Test that non-string values pass through unchanged"""
        assert resolve_env_vars(123) == 123
        assert resolve_env_vars(True) is True
        assert resolve_env_vars(None) is None
        assert resolve_env_vars([1, 2, 3]) == [1, 2, 3]

    def test_mixed_string(self):
        """Test string with mixed content and env vars"""
        os.environ["TEST_PREFIX"] = "prefix"
        os.environ["TEST_SUFFIX"] = "suffix"
        result = resolve_env_vars("${TEST_PREFIX}_middle_${TEST_SUFFIX}")
        assert result == "prefix_middle_suffix"
        del os.environ["TEST_PREFIX"]
        del os.environ["TEST_SUFFIX"]

    def test_no_env_var_in_string(self):
        """Test string without env vars passes through"""
        result = resolve_env_vars("plain_string")
        assert result == "plain_string"


class TestResolveDict:
    """Test _resolve_dict function"""

    def test_resolve_nested_dict(self):
        """Test resolving nested dictionary with env vars"""
        os.environ["TEST_KEY"] = "resolved_value"
        input_dict = {
            "simple": "${TEST_KEY}",
            "nested": {
                "inner": "${TEST_KEY}",
                "number": 42,
            },
            "list": ["${TEST_KEY}", "plain"],
        }
        result = _resolve_dict(input_dict)
        assert result["simple"] == "resolved_value"
        assert result["nested"]["inner"] == "resolved_value"
        assert result["nested"]["number"] == 42
        assert result["list"] == ["resolved_value", "plain"]
        del os.environ["TEST_KEY"]


class TestLoadAccountsConfig:
    """Test load_accounts_config function"""

    def test_minimal_valid_config(self):
        """Test loading minimal valid configuration"""
        config_content = """
defaults:
  model_name: qwen-max
  api_key: default_key

accounts:
  - id: account1
    cookies_str: cookie_value
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            assert len(app_config.accounts) == 1
            assert app_config.accounts[0].id == "account1"
            assert app_config.accounts[0].cookies_str == "cookie_value"
            assert app_config.accounts[0].model_name == "qwen-max"
            assert app_config.accounts[0].api_key == "default_key"
        finally:
            os.unlink(config_path)

    def test_env_var_resolution(self):
        """Test environment variable resolution in config"""
        os.environ["TEST_COOKIES"] = "resolved_cookies"
        os.environ["TEST_API_KEY"] = "resolved_api_key"

        config_content = """
defaults:
  api_key: ${TEST_API_KEY}

accounts:
  - id: account1
    cookies_str: ${TEST_COOKIES}
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            assert app_config.accounts[0].cookies_str == "resolved_cookies"
            assert app_config.accounts[0].api_key == "resolved_api_key"
        finally:
            os.unlink(config_path)
            del os.environ["TEST_COOKIES"]
            del os.environ["TEST_API_KEY"]

    def test_account_overrides_defaults(self):
        """Test that account-specific values override defaults"""
        config_content = """
defaults:
  model_name: default_model
  api_key: default_key
  heartbeat_interval: 15

accounts:
  - id: account1
    cookies_str: cookie1
    model_name: custom_model
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            account = app_config.accounts[0]
            assert account.model_name == "custom_model"  # overridden
            assert account.api_key == "default_key"  # from defaults
            assert account.heartbeat_interval == 15  # from defaults
        finally:
            os.unlink(config_path)

    def test_disabled_accounts_filtered(self):
        """Test that disabled accounts are filtered out"""
        config_content = """
defaults:
  api_key: default_key

accounts:
  - id: account1
    cookies_str: cookie1
    enabled: true
  - id: account2
    cookies_str: cookie2
    enabled: false
  - id: account3
    cookies_str: cookie3
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            assert len(app_config.accounts) == 2
            account_ids = [acc.id for acc in app_config.accounts]
            assert "account1" in account_ids
            assert "account3" in account_ids
            assert "account2" not in account_ids
        finally:
            os.unlink(config_path)

    def test_missing_cookies_str_raises_error(self):
        """Test that missing cookies_str raises ValueError"""
        config_content = """
defaults:
  api_key: default_key

accounts:
  - id: account1
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            with pytest.raises(ValueError, match="Account 'account1' missing required field: cookies_str"):
                load_accounts_config(config_path)
        finally:
            os.unlink(config_path)

    def test_missing_id_raises_error(self):
        """Test that missing id raises ValueError"""
        config_content = """
defaults:
  api_key: default_key

accounts:
  - cookies_str: cookie1
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            with pytest.raises(ValueError, match="Account missing required field: id"):
                load_accounts_config(config_path)
        finally:
            os.unlink(config_path)

    def test_health_check_parsing(self):
        """Test health check configuration parsing"""
        config_content = """
defaults:
  api_key: default_key

accounts:
  - id: account1
    cookies_str: cookie1

health_check:
  enabled: true
  port: 8080
  path: /health
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            assert app_config.health_check is not None
            assert app_config.health_check["enabled"] is True
            assert app_config.health_check["port"] == 8080
            assert app_config.health_check["path"] == "/health"
        finally:
            os.unlink(config_path)

    def test_cookie_env_key_extraction(self):
        """Test cookie_env_key extraction from raw ${VAR} pattern"""
        config_content = """
defaults:
  api_key: default_key

accounts:
  - id: account1
    cookies_str: ${XIANYU_COOKIES_ACCOUNT1}
"""
        os.environ["XIANYU_COOKIES_ACCOUNT1"] = "actual_cookie_value"

        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            account = app_config.accounts[0]
            # cookie_env_key should be extracted before resolution
            assert account.cookie_env_key == "XIANYU_COOKIES_ACCOUNT1"
            # cookies_str should be resolved
            assert account.cookies_str == "actual_cookie_value"
        finally:
            os.unlink(config_path)
            del os.environ["XIANYU_COOKIES_ACCOUNT1"]

    def test_cookie_env_key_none_for_plain_string(self):
        """Test cookie_env_key is None when cookies_str is plain string"""
        config_content = """
defaults:
  api_key: default_key

accounts:
  - id: account1
    cookies_str: plain_cookie_string
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            account = app_config.accounts[0]
            assert account.cookie_env_key is None
            assert account.cookies_str == "plain_cookie_string"
        finally:
            os.unlink(config_path)

    def test_all_account_config_fields(self):
        """Test that all AccountConfig fields are properly set"""
        config_content = """
defaults:
  name: Default Name
  enabled: true
  prompts_dir: prompts
  model_name: qwen-max
  model_base_url: https://api.example.com
  api_key: default_key
  heartbeat_interval: 15
  heartbeat_timeout: 5
  token_refresh_interval: 3600
  token_retry_interval: 60
  message_expire_time: 300000
  manual_mode_timeout: 3600
  toggle_keywords: "。"
  simulate_human_typing: false
  refresh_interval: 1.0
  message_merge_delay: 0.5
  max_history: 100
  vision_model_enabled: false
  vision_model_name: qwen-vl-max
  vision_model_base_url: https://api.example.com
  vision_api_key: vision_key
  vision_max_tokens: 1000
  vision_temperature: 0.7

accounts:
  - id: test_account
    cookies_str: test_cookies
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(config_content)
            config_path = f.name

        try:
            app_config = load_accounts_config(config_path)
            account = app_config.accounts[0]

            assert account.id == "test_account"
            assert account.name == "Default Name"
            assert account.cookies_str == "test_cookies"
            assert account.enabled is True
            assert account.prompts_dir == "prompts"
            assert account.model_name == "qwen-max"
            assert account.model_base_url == "https://api.example.com"
            assert account.api_key == "default_key"
            assert account.heartbeat_interval == 15
            assert account.heartbeat_timeout == 5
            assert account.token_refresh_interval == 3600
            assert account.token_retry_interval == 60
            assert account.message_expire_time == 300000
            assert account.manual_mode_timeout == 3600
            assert account.toggle_keywords == "。"
            assert account.simulate_human_typing is False
            assert account.refresh_interval == 1.0
            assert account.message_merge_delay == 0.5
            assert account.max_history == 100
            assert account.vision_model_enabled is False
            assert account.vision_model_name == "qwen-vl-max"
            assert account.vision_model_base_url == "https://api.example.com"
            assert account.vision_api_key == "vision_key"
            assert account.vision_max_tokens == 1000
            assert account.vision_temperature == 0.7
        finally:
            os.unlink(config_path)
