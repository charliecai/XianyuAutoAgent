"""
Account configuration loading module for multi-account support.

This module provides functionality to load and parse YAML configuration files
with environment variable substitution support.
"""
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import yaml
from loguru import logger


def resolve_env_vars(value: Any) -> Any:
    """
    Replace ${VAR_NAME} in strings with environment variable values.

    Args:
        value: The value to resolve. Can be any type.

    Returns:
        The resolved value. Non-string values pass through unchanged.

    Raises:
        ValueError: If an environment variable is referenced but not defined.
    """
    if not isinstance(value, str):
        return value

    # Pattern to match ${VAR_NAME} - only valid env var names (alphanumeric + underscore)
    pattern = r'\$\{(\w+)\}'

    def replacer(match):
        var_name = match.group(1)
        if var_name not in os.environ:
            raise ValueError(f"环境变量 {var_name} 未定义")
        return os.environ[var_name]

    return re.sub(pattern, replacer, value)


def _resolve_dict(d: Dict[str, Any]) -> Dict[str, Any]:
    """
    Recursively resolve environment variables in a dictionary.

    Args:
        d: Dictionary to resolve

    Returns:
        Dictionary with all environment variables resolved
    """
    result = {}
    for key, value in d.items():
        if isinstance(value, dict):
            result[key] = _resolve_dict(value)
        elif isinstance(value, list):
            result[key] = [resolve_env_vars(item) if not isinstance(item, dict) else _resolve_dict(item)
                          for item in value]
        else:
            result[key] = resolve_env_vars(value)
    return result


@dataclass
class AccountConfig:
    """Configuration for a single account"""
    id: str
    name: Optional[str] = None
    cookies_str: Optional[str] = None
    enabled: bool = True
    prompts_dir: str = "prompts"
    model_name: str = "qwen-max"
    model_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    api_key: Optional[str] = None
    heartbeat_interval: int = 15
    heartbeat_timeout: int = 5
    token_refresh_interval: int = 3600
    token_retry_interval: int = 60
    message_expire_time: int = 300000
    manual_mode_timeout: int = 3600
    toggle_keywords: str = "。"
    simulate_human_typing: bool = False
    refresh_interval: float = 1.0
    message_merge_delay: float = 0.5
    max_history: int = 100
    vision_model_enabled: bool = False
    vision_model_name: str = "qwen-vl-max"
    vision_model_base_url: Optional[str] = None
    vision_api_key: Optional[str] = None
    vision_max_tokens: int = 1000
    vision_temperature: float = 0.7
    cookie_env_key: Optional[str] = None


@dataclass
class AppConfig:
    """Application configuration containing defaults and accounts"""
    defaults: Dict[str, Any] = field(default_factory=dict)
    accounts: List[AccountConfig] = field(default_factory=list)
    health_check: Optional[Dict[str, Any]] = None


def load_accounts_config(config_path: str) -> AppConfig:
    """
    Load accounts configuration from YAML file.

    This function:
    1. Loads YAML configuration
    2. Extracts cookie_env_key from raw ${VAR} pattern before resolution
    3. Resolves environment variables in the config
    4. Merges defaults into each account
    5. Filters out disabled accounts
    6. Validates required fields

    Args:
        config_path: Path to the YAML configuration file

    Returns:
        AppConfig object with loaded configuration

    Raises:
        ValueError: If required fields are missing or invalid
        FileNotFoundError: If config file doesn't exist
    """
    logger.info(f"Loading accounts configuration from: {config_path}")

    # Load raw YAML
    with open(config_path, 'r', encoding='utf-8') as f:
        raw_config = yaml.safe_load(f)

    if not raw_config:
        raise ValueError("Configuration file is empty")

    # Extract defaults
    defaults = raw_config.get('defaults', {})
    accounts_raw = raw_config.get('accounts', [])
    health_check = raw_config.get('health_check')

    # Process each account
    accounts = []
    for account_data in accounts_raw:
        # Extract cookie_env_key BEFORE resolving env vars
        cookie_env_key = None
        cookies_str_raw = account_data.get('cookies_str')
        if isinstance(cookies_str_raw, str):
            match = re.match(r'^\$\{(\w+)\}$', cookies_str_raw)
            if match:
                cookie_env_key = match.group(1)

        # Merge defaults with account-specific config
        merged = {**defaults, **account_data}

        # Resolve environment variables
        resolved = _resolve_dict(merged)

        # Add cookie_env_key to resolved config
        resolved['cookie_env_key'] = cookie_env_key

        # Validate required fields
        if 'id' not in resolved:
            raise ValueError("Account missing required field: id")

        account_id = resolved['id']

        if 'cookies_str' not in resolved or not resolved['cookies_str']:
            raise ValueError(f"Account '{account_id}' missing required field: cookies_str")

        # Filter out disabled accounts
        if not resolved.get('enabled', True):
            logger.info(f"Skipping disabled account: {account_id}")
            continue

        # Create AccountConfig object
        account_config = AccountConfig(**resolved)
        accounts.append(account_config)
        logger.debug(f"Loaded account: {account_id}")

    # Resolve health_check if present
    if health_check:
        health_check = _resolve_dict(health_check)

    logger.info(f"Successfully loaded {len(accounts)} account(s)")

    return AppConfig(
        defaults=defaults,
        accounts=accounts,
        health_check=health_check
    )
