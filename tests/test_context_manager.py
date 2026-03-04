"""Tests for ChatContextManager with parameterized db_path."""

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
    assert context[1]["content"] == "hi there"


def test_database_isolation(tmp_path):
    """Verify each account gets its own isolated database."""
    cm1 = ChatContextManager(db_path=str(tmp_path / "shop1" / "chat.db"))
    cm2 = ChatContextManager(db_path=str(tmp_path / "shop2" / "chat.db"))

    cm1.add_message_by_chat("chat1", "user1", "item1", "user", "hello from shop1")
    cm2.add_message_by_chat("chat1", "user2", "item2", "user", "hello from shop2")

    # Same chat_id but different databases — fully isolated
    ctx1 = cm1.get_context_by_chat("chat1")
    ctx2 = cm2.get_context_by_chat("chat1")

    assert len(ctx1) == 1
    assert ctx1[0]["content"] == "hello from shop1"
    assert len(ctx2) == 1
    assert ctx2[0]["content"] == "hello from shop2"


def test_custom_max_history(tmp_path):
    """Test that max_history parameter is respected."""
    db_path = str(tmp_path / "test" / "chat.db")
    cm = ChatContextManager(max_history=3, db_path=db_path)

    # Add 5 messages
    for i in range(5):
        cm.add_message_by_chat("chat1", "user1", "item1", "user", f"msg {i}")

    context = cm.get_context_by_chat("chat1")
    assert len(context) <= 3
