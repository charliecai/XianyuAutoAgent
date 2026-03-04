"""Integration tests for multi-account configuration and database isolation."""

import os
from unittest.mock import patch

import pytest
import yaml

from account_config import load_accounts_config
from context_manager import ChatContextManager
from utils.xianyu_utils import trans_cookies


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
    cookies1 = trans_cookies(config.accounts[0].cookies_str)
    cookies2 = trans_cookies(config.accounts[1].cookies_str)
    assert cookies1["unb"] == "111"
    assert cookies2["unb"] == "222"


def test_database_isolation(tmp_path):
    """Verify each account gets its own database."""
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


def test_cookie_env_key_extraction(tmp_path):
    """Verify cookie_env_key is correctly extracted from ${VAR} pattern."""
    env_vars = {
        "API_KEY": "sk-test",
        "MODEL_BASE_URL": "https://api.example.com/v1",
        "SHOP1_COOKIES": "unb=111; key=val",
        "SHOP2_COOKIES": "unb=222; key=val2",
    }

    config_content = {
        "defaults": {
            "api_key": "${API_KEY}",
            "model_base_url": "${MODEL_BASE_URL}",
            "model_name": "test-model",
        },
        "accounts": [
            {"id": "shop1", "name": "Shop A", "cookies_str": "${SHOP1_COOKIES}", "enabled": True},
            {"id": "shop2", "name": "Shop B", "cookies_str": "${SHOP2_COOKIES}", "enabled": True},
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    with patch.dict(os.environ, env_vars):
        config = load_accounts_config(str(config_file))

    # Verify cookie_env_key was extracted correctly
    assert config.accounts[0].cookie_env_key == "SHOP1_COOKIES"
    assert config.accounts[1].cookie_env_key == "SHOP2_COOKIES"


def test_account_specific_prompts_dir(tmp_path):
    """Verify account-specific prompts_dir is preserved."""
    env_vars = {
        "API_KEY": "sk-test",
        "MODEL_BASE_URL": "https://api.example.com/v1",
        "SHOP1_COOKIES": "unb=111",
    }

    config_content = {
        "defaults": {
            "api_key": "${API_KEY}",
            "model_base_url": "${MODEL_BASE_URL}",
            "model_name": "test-model",
        },
        "accounts": [
            {
                "id": "shop1",
                "name": "Shop A",
                "cookies_str": "${SHOP1_COOKIES}",
                "enabled": True,
                "prompts_dir": "prompts/shop1",
            },
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    with patch.dict(os.environ, env_vars):
        config = load_accounts_config(str(config_file))

    assert config.accounts[0].prompts_dir == "prompts/shop1"


def test_disabled_accounts_filtered(tmp_path):
    """Verify disabled accounts are excluded from loaded config."""
    env_vars = {
        "API_KEY": "sk-test",
        "MODEL_BASE_URL": "https://api.example.com/v1",
        "SHOP1_COOKIES": "unb=111",
        "SHOP2_COOKIES": "unb=222",
        "SHOP3_COOKIES": "unb=333",
    }

    config_content = {
        "defaults": {
            "api_key": "${API_KEY}",
            "model_base_url": "${MODEL_BASE_URL}",
            "model_name": "test-model",
        },
        "accounts": [
            {"id": "shop1", "name": "A", "cookies_str": "${SHOP1_COOKIES}", "enabled": True},
            {"id": "shop2", "name": "B", "cookies_str": "${SHOP2_COOKIES}", "enabled": False},
            {"id": "shop3", "name": "C", "cookies_str": "${SHOP3_COOKIES}", "enabled": True},
        ],
    }

    config_file = tmp_path / "accounts.yaml"
    config_file.write_text(yaml.dump(config_content))

    with patch.dict(os.environ, env_vars):
        config = load_accounts_config(str(config_file))

    assert len(config.accounts) == 2
    assert config.accounts[0].id == "shop1"
    assert config.accounts[1].id == "shop3"
