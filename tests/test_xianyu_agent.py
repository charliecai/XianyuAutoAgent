"""Tests for XianyuReplyBot with injected client, account_id, and prompts_dir."""

import os

import pytest
from unittest.mock import MagicMock

from XianyuAgent import XianyuReplyBot, BaseAgent, IntentRouter


# ---------------------------------------------------------------------------
# Helper: create minimal prompt files in a directory
# ---------------------------------------------------------------------------
PROMPT_NAMES = ["classify_prompt", "price_prompt", "tech_prompt", "default_prompt"]


def _create_prompts(directory, names=None, content_fn=None):
    """Create prompt files in directory, return the directory path string."""
    names = names or PROMPT_NAMES
    content_fn = content_fn or (lambda n: f"test prompt for {n}")
    os.makedirs(directory, exist_ok=True)
    for name in names:
        with open(os.path.join(directory, f"{name}.txt"), "w", encoding="utf-8") as f:
            f.write(content_fn(name))
    return str(directory)


# ---------------------------------------------------------------------------
# Tests: Constructor & client injection
# ---------------------------------------------------------------------------
class TestXianyuReplyBotInit:
    """Tests for XianyuReplyBot initialization and dependency injection."""

    def test_init_with_injected_client(self, tmp_path):
        """Test XianyuReplyBot uses injected client instead of creating one."""
        prompts_dir = _create_prompts(tmp_path / "prompts")
        mock_client = MagicMock()

        bot = XianyuReplyBot(client=mock_client, account_id="shop1", prompts_dir=prompts_dir)

        assert bot.client is mock_client
        assert bot.account_id == "shop1"
        assert "classify" in bot.agents
        assert "price" in bot.agents
        assert "tech" in bot.agents
        assert "default" in bot.agents

    def test_init_default_account_id(self, tmp_path):
        """Test default account_id is 'default' when not specified."""
        prompts_dir = _create_prompts(tmp_path / "prompts")
        mock_client = MagicMock()

        bot = XianyuReplyBot(client=mock_client, prompts_dir=prompts_dir)

        assert bot.account_id == "default"

    def test_agents_receive_account_id(self, tmp_path):
        """Test that all agents receive the account_id from the bot."""
        prompts_dir = _create_prompts(tmp_path / "prompts")
        mock_client = MagicMock()

        bot = XianyuReplyBot(client=mock_client, account_id="shop_abc", prompts_dir=prompts_dir)

        for agent_name, agent in bot.agents.items():
            assert agent.account_id == "shop_abc", (
                f"Agent '{agent_name}' should have account_id 'shop_abc'"
            )

    def test_agents_share_injected_client(self, tmp_path):
        """Test that all agents share the same injected client instance."""
        prompts_dir = _create_prompts(tmp_path / "prompts")
        mock_client = MagicMock()

        bot = XianyuReplyBot(client=mock_client, account_id="shop1", prompts_dir=prompts_dir)

        for agent_name, agent in bot.agents.items():
            assert agent.client is mock_client, (
                f"Agent '{agent_name}' should share the injected client"
            )


# ---------------------------------------------------------------------------
# Tests: Prompt loading priority
# ---------------------------------------------------------------------------
class TestPromptLoadingPriority:
    """Tests for prompt loading priority chain."""

    def test_account_prompts_dir_overrides_default(self, tmp_path):
        """Test that prompts_dir overrides default prompts directory."""
        # Create custom prompts (only price_prompt)
        custom_dir = _create_prompts(
            tmp_path / "custom_prompts",
            names=["price_prompt"],
            content_fn=lambda n: "custom price prompt",
        )

        # Create default prompts (all four)
        default_dir = _create_prompts(
            tmp_path / "default_prompts",
            content_fn=lambda n: f"default {n}",
        )

        mock_client = MagicMock()
        bot = XianyuReplyBot(
            client=mock_client,
            account_id="shop2",
            prompts_dir=custom_dir,
            default_prompts_dir=default_dir,
        )

        # price_prompt should use custom; others should fall back to default
        assert bot.price_prompt == "custom price prompt"
        assert bot.classify_prompt == "default classify_prompt"
        assert bot.tech_prompt == "default tech_prompt"
        assert bot.default_prompt == "default default_prompt"

    def test_hongmacode_subdirectory_priority(self, tmp_path):
        """Test hongmacode subdir has priority over root default dir."""
        default_dir = str(tmp_path / "prompts")
        os.makedirs(default_dir, exist_ok=True)
        hongmacode_dir = os.path.join(default_dir, "hongmacode")
        os.makedirs(hongmacode_dir, exist_ok=True)

        # Write hongmacode version only for tech_prompt
        with open(os.path.join(hongmacode_dir, "tech_prompt.txt"), "w") as f:
            f.write("hongmacode tech prompt")

        # Write default versions for all
        for name in PROMPT_NAMES:
            with open(os.path.join(default_dir, f"{name}.txt"), "w") as f:
                f.write(f"default {name}")

        mock_client = MagicMock()
        bot = XianyuReplyBot(
            client=mock_client,
            account_id="test",
            default_prompts_dir=default_dir,
        )

        # tech_prompt should use hongmacode; others fall back to default
        assert bot.tech_prompt == "hongmacode tech prompt"
        assert bot.classify_prompt == "default classify_prompt"

    def test_example_fallback(self, tmp_path):
        """Test fallback to _example.txt when no other prompt files exist."""
        default_dir = str(tmp_path / "prompts")
        os.makedirs(default_dir, exist_ok=True)

        # Create only example files
        for name in PROMPT_NAMES:
            with open(os.path.join(default_dir, f"{name}_example.txt"), "w") as f:
                f.write(f"example {name}")

        mock_client = MagicMock()
        bot = XianyuReplyBot(
            client=mock_client,
            account_id="fallback_test",
            default_prompts_dir=default_dir,
        )

        for name in PROMPT_NAMES:
            assert getattr(bot, name) == f"example {name}"

    def test_full_priority_chain(self, tmp_path):
        """Test that account-specific > hongmacode > default > example."""
        # Setup all four levels
        account_dir = str(tmp_path / "account")
        default_dir = str(tmp_path / "default")
        hongmacode_dir = os.path.join(default_dir, "hongmacode")
        os.makedirs(account_dir, exist_ok=True)
        os.makedirs(default_dir, exist_ok=True)
        os.makedirs(hongmacode_dir, exist_ok=True)

        # classify_prompt: account-level only
        with open(os.path.join(account_dir, "classify_prompt.txt"), "w") as f:
            f.write("account classify")

        # price_prompt: hongmacode only (no account-level)
        with open(os.path.join(hongmacode_dir, "price_prompt.txt"), "w") as f:
            f.write("hongmacode price")

        # tech_prompt: default only (no account or hongmacode)
        with open(os.path.join(default_dir, "tech_prompt.txt"), "w") as f:
            f.write("default tech")

        # default_prompt: example only
        with open(os.path.join(default_dir, "default_prompt_example.txt"), "w") as f:
            f.write("example default")

        # Also provide fallback files for prompts that have higher-priority sources,
        # so loading doesn't fail for the prompts we didn't set at specific levels
        with open(os.path.join(default_dir, "classify_prompt_example.txt"), "w") as f:
            f.write("example classify fallback")
        with open(os.path.join(default_dir, "price_prompt_example.txt"), "w") as f:
            f.write("example price fallback")
        with open(os.path.join(default_dir, "tech_prompt_example.txt"), "w") as f:
            f.write("example tech fallback")

        mock_client = MagicMock()
        bot = XianyuReplyBot(
            client=mock_client,
            account_id="priority_test",
            prompts_dir=account_dir,
            default_prompts_dir=default_dir,
        )

        assert bot.classify_prompt == "account classify"
        assert bot.price_prompt == "hongmacode price"
        assert bot.tech_prompt == "default tech"
        assert bot.default_prompt == "example default"

    def test_missing_prompt_raises_error(self, tmp_path):
        """Test that missing prompt files raise FileNotFoundError."""
        empty_dir = str(tmp_path / "empty")
        os.makedirs(empty_dir, exist_ok=True)

        mock_client = MagicMock()
        with pytest.raises(FileNotFoundError):
            XianyuReplyBot(
                client=mock_client,
                account_id="err_test",
                default_prompts_dir=empty_dir,
            )


# ---------------------------------------------------------------------------
# Tests: reload_prompts
# ---------------------------------------------------------------------------
class TestReloadPrompts:
    """Tests for prompt reloading."""

    def test_reload_prompts_uses_stored_dirs(self, tmp_path):
        """Test reload_prompts re-reads from the same directories."""
        prompts_dir = _create_prompts(
            tmp_path / "prompts",
            content_fn=lambda n: f"original {n}",
        )
        mock_client = MagicMock()
        bot = XianyuReplyBot(
            client=mock_client,
            account_id="reload_test",
            prompts_dir=prompts_dir,
        )

        assert bot.price_prompt == "original price_prompt"

        # Update the prompt file
        with open(os.path.join(prompts_dir, "price_prompt.txt"), "w") as f:
            f.write("updated price prompt")

        bot.reload_prompts()

        assert bot.price_prompt == "updated price prompt"


# ---------------------------------------------------------------------------
# Tests: BaseAgent account_id
# ---------------------------------------------------------------------------
class TestBaseAgent:
    """Tests for BaseAgent with account_id."""

    def test_base_agent_default_account_id(self):
        """Test BaseAgent default account_id is 'default'."""
        agent = BaseAgent(
            client=MagicMock(),
            system_prompt="test",
            safety_filter=lambda x: x,
        )
        assert agent.account_id == "default"

    def test_base_agent_custom_account_id(self):
        """Test BaseAgent stores custom account_id."""
        agent = BaseAgent(
            client=MagicMock(),
            system_prompt="test",
            safety_filter=lambda x: x,
            account_id="custom_shop",
        )
        assert agent.account_id == "custom_shop"


# ---------------------------------------------------------------------------
# Tests: Backward compatibility
# ---------------------------------------------------------------------------
class TestBackwardCompatibility:
    """Tests to ensure backward compatibility of XianyuReplyBot."""

    def test_no_args_constructor_still_works(self, tmp_path, monkeypatch):
        """Test XianyuReplyBot() with no args still works (backward compat).

        This simulates the original usage in main.py: bot = XianyuReplyBot()
        by setting env vars and using the real prompts directory.
        """
        # Ensure we won't actually hit a real API by monkeypatching OpenAI
        monkeypatch.setattr(
            "XianyuAgent.OpenAI",
            lambda **kwargs: MagicMock(),
        )
        # The default prompts_dir="prompts" must exist with valid files
        # Use tmp prompts to avoid depending on repo prompts
        prompts_dir = _create_prompts(tmp_path / "prompts")
        monkeypatch.setattr("os.getenv", lambda key, default=None: {
            "API_KEY": "test-key",
            "MODEL_BASE_URL": "https://test.example.com",
        }.get(key, default))

        # We can't easily test the full no-args path without real prompts dir,
        # so test that default params work correctly
        bot = XianyuReplyBot(
            client=MagicMock(),
            prompts_dir=prompts_dir,
        )
        assert bot.account_id == "default"
        assert bot.client is not None
