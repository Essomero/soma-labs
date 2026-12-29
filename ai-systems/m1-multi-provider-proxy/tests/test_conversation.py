"""Tests for conversation state manager — compaction, token counting, export."""

from __future__ import annotations

import pytest

from src.conversation import ConversationState, Message, estimate_tokens


# ===================================================================
# Token estimation
# ===================================================================


class TestTokenEstimation:
    def test_empty_string(self) -> None:
        assert estimate_tokens("") == 0

    def test_short_text(self) -> None:
        tokens = estimate_tokens("Hello, world!")
        assert tokens > 0

    def test_longer_text(self) -> None:
        text = "Hello, world! " * 100
        tokens = estimate_tokens(text)
        # 1300 chars / 4 = 325, plus ~100 newlines = ~425
        assert tokens > 300

    def test_newlines_counted(self) -> None:
        single_line = estimate_tokens("Hello world")
        multi_line = estimate_tokens("Hello\nworld\nfoo\nbar")
        assert multi_line > single_line

    def test_whitespace(self) -> None:
        assert estimate_tokens("   ") > 0


# ===================================================================
# Message
# ===================================================================


class TestMessage:
    def test_message_auto_token_count(self) -> None:
        msg = Message(role="user", content="Hello, world!")
        assert msg.token_count > 0

    def test_message_explicit_token_count(self) -> None:
        msg = Message(role="user", content="Hello", token_count=42)
        assert msg.token_count == 42

    def test_message_roles(self) -> None:
        for role in ("system", "user", "assistant", "tool"):
            msg = Message(role=role, content="test")  # type: ignore[arg-type]
            assert msg.role == role


# ===================================================================
# ConversationState — construction
# ===================================================================


class TestConversationStateConstruction:
    def test_empty_conversation(self) -> None:
        conv = ConversationState()
        assert len(conv) == 0
        assert conv.token_count == 0
        assert conv.turn_count == 0

    def test_with_system_prompt(self) -> None:
        conv = ConversationState(system_prompt="You are a helpful assistant.")
        assert len(conv) == 1
        assert conv.messages[0].role == "system"
        assert conv.token_count > 0

    def test_negative_max_tokens_raises(self) -> None:
        with pytest.raises(ValueError, match="must be positive"):
            ConversationState(max_tokens=-1)

    def test_zero_max_tokens_raises(self) -> None:
        with pytest.raises(ValueError, match="must be positive"):
            ConversationState(max_tokens=0)

    def test_default_max_tokens(self) -> None:
        conv = ConversationState()
        assert conv.max_tokens == 8192


# ===================================================================
# ConversationState — messages
# ===================================================================


class TestConversationStateMessages:
    def test_add_message(self) -> None:
        conv = ConversationState()
        msg = conv.add_message("user", "Hello")
        assert msg.role == "user"
        assert msg.content == "Hello"
        assert len(conv) == 1

    def test_add_user_message(self) -> None:
        conv = ConversationState()
        conv.add_user_message("User question")
        assert len(conv) == 1
        assert conv.messages[0].role == "user"

    def test_add_assistant_message(self) -> None:
        conv = ConversationState()
        conv.add_assistant_message("Assistant reply")
        assert len(conv) == 1
        assert conv.messages[0].role == "assistant"

    def test_turn_count(self) -> None:
        conv = ConversationState()
        assert conv.turn_count == 0
        conv.add_user_message("Q1")
        conv.add_assistant_message("A1")
        assert conv.turn_count == 1
        conv.add_user_message("Q2")
        conv.add_assistant_message("A2")
        assert conv.turn_count == 2

    def test_pop_last(self) -> None:
        conv = ConversationState()
        conv.add_user_message("Hello")
        conv.add_assistant_message("Hi there")
        popped = conv.pop_last()
        assert popped is not None
        assert popped.content == "Hi there"
        assert len(conv) == 1

    def test_pop_last_empty(self) -> None:
        conv = ConversationState()
        assert conv.pop_last() is None

    def test_clear(self) -> None:
        conv = ConversationState(system_prompt="You are a bot.")
        conv.add_user_message("Hello")
        conv.add_assistant_message("Hi")
        conv.clear()
        assert len(conv) == 1  # system prompt remains
        assert conv.messages[0].role == "system"

    def test_token_count_increases(self) -> None:
        conv = ConversationState()
        before = conv.token_count
        conv.add_user_message("Hello, this is a longer message to increase the count.")
        after = conv.token_count
        assert after > before

    def test_is_above_budget(self) -> None:
        conv = ConversationState(max_tokens=10)
        conv.add_user_message("This is a very long message that should exceed the budget")
        assert conv.is_above_budget


# ===================================================================
# ConversationState — max_tokens setter
# ===================================================================


class TestConversationStateMaxTokens:
    def test_set_max_tokens(self) -> None:
        conv = ConversationState()
        conv.max_tokens = 4096
        assert conv.max_tokens == 4096

    def test_set_max_tokens_zero_raises(self) -> None:
        conv = ConversationState()
        with pytest.raises(ValueError, match="must be positive"):
            conv.max_tokens = 0


# ===================================================================
# ConversationState — compaction
# ===================================================================


class TestConversationCompaction:
    def test_compact_no_op_when_under_budget(self) -> None:
        conv = ConversationState(max_tokens=100_000)
        conv.add_user_message("Hello")
        conv.add_assistant_message("Hi")
        removed = conv.compact()
        assert removed == 0
        assert len(conv) == 2

    def test_compact_removes_tokens(self) -> None:
        conv = ConversationState(max_tokens=100)
        # Add enough text to go over budget
        conv.add_user_message("A" * 200)
        conv.add_assistant_message("B" * 200)
        assert conv.is_above_budget
        removed = conv.compact()
        assert removed > 0
        assert not conv.is_above_budget

    def test_compact_preserves_system_prompt(self) -> None:
        conv = ConversationState(
            max_tokens=100,
            system_prompt="You are a helpful assistant.",
        )
        conv.add_user_message("A" * 200)
        conv.add_assistant_message("B" * 200)
        conv.compact()
        assert conv.messages[0].role == "system"
        assert "helpful assistant" in conv.messages[0].content

    def test_compact_preserves_recent_turns(self) -> None:
        conv = ConversationState(max_tokens=500)
        # Add several turns with enough text to exceed budget
        for i in range(5):
            conv.add_user_message(f"Long question number {i} with extra padding text to increase token count significantly.")
            conv.add_assistant_message(f"Long answer number {i} with extra padding text to increase token count significantly.")
        # Force compact with preserve_turns=1
        conv.max_tokens = 100
        removed = conv.compact(preserve_turns=1)
        assert removed > 0
        # Should keep at least the last turn (2 messages)
        messages = conv.messages
        assert len(messages) >= 2
        assert "question number 4" in messages[-2].content or "Compacted" in messages[-2].content

    def test_compact_with_summary_placeholder(self) -> None:
        conv = ConversationState(max_tokens=500)
        for i in range(4):
            conv.add_user_message("Long question " + "x" * 100)
            conv.add_assistant_message("Long answer " + "y" * 100)
        # Tight budget forces compaction
        conv.max_tokens = 200
        conv.compact(preserve_turns=1)
        messages = conv.messages
        # There should be a compacted summary message
        summaries = [m for m in messages if "Compacted summary" in m.content]
        assert len(summaries) >= 1

    def test_compact_multiple_times(self) -> None:
        conv = ConversationState(max_tokens=100)
        conv.add_user_message("A" * 300)
        conv.compact()
        conv.add_assistant_message("B" * 300)
        conv.compact()
        # Should still have at least one message
        assert len(conv) >= 1
        assert conv.token_count <= conv.max_tokens

    def test_compact_empty(self) -> None:
        conv = ConversationState()
        assert conv.compact() == 0

    def test_compact_single_message(self) -> None:
        conv = ConversationState(max_tokens=50)
        conv.add_user_message("A" * 500)
        removed = conv.compact()
        assert removed > 0
        assert len(conv) >= 1

    def test_compact_preserve_turns_parameter(self) -> None:
        conv = ConversationState(max_tokens=200)
        for i in range(6):
            conv.add_user_message(f"Q{i}")
            conv.add_assistant_message(f"A{i}")
        conv.max_tokens = 80
        conv.compact(preserve_turns=2)
        # Should have at least 4 messages (2 turns * 2)
        assert len(conv.messages) >= 4


# ===================================================================
# ConversationState — export
# ===================================================================


class TestConversationExport:
    def test_to_openai_messages(self) -> None:
        conv = ConversationState(system_prompt="Be helpful.")
        conv.add_user_message("Hello")
        conv.add_assistant_message("Hi there")
        msgs = conv.to_openai_messages()
        assert len(msgs) == 3
        assert msgs[0]["role"] == "system"
        assert msgs[1]["role"] == "user"
        assert msgs[2]["role"] == "assistant"

    def test_to_openai_messages_no_system(self) -> None:
        conv = ConversationState()
        conv.add_user_message("Hello")
        msgs = conv.to_openai_messages()
        assert len(msgs) == 1

    def test_to_anthropic_messages(self) -> None:
        conv = ConversationState(system_prompt="Be concise.")
        conv.add_user_message("Hello")
        msgs, system = conv.to_anthropic_messages()
        assert system == "Be concise."
        assert len(msgs) == 1
        assert msgs[0]["role"] == "user"

    def test_to_anthropic_messages_no_system(self) -> None:
        conv = ConversationState()
        conv.add_user_message("Hello")
        msgs, system = conv.to_anthropic_messages()
        assert system is None
        assert len(msgs) == 1


# ===================================================================
# ConversationState — repr
# ===================================================================


class TestConversationRepr:
    def test_repr_empty(self) -> None:
        conv = ConversationState()
        r = repr(conv)
        assert "ConversationState" in r
        assert "messages=0" in r

    def test_repr_with_messages(self) -> None:
        conv = ConversationState()
        conv.add_user_message("Hello")
        r = repr(conv)
        assert "messages=1" in r
        assert "tokens=" in r


# ===================================================================
# ConversationState — edge cases
# ===================================================================


class TestConversationEdgeCases:
    def test_large_number_of_messages(self) -> None:
        conv = ConversationState(max_tokens=500_000)
        for i in range(100):
            conv.add_user_message(f"Message {i}")
        assert len(conv) == 100
        assert conv.turn_count == 50

    def test_token_count_consistency(self) -> None:
        conv = ConversationState()
        conv.add_user_message("Hello")
        count_before = conv.token_count
        conv.add_assistant_message("World")
        count_after = conv.token_count
        assert count_after > count_before

    def test_messages_property_isolation(self) -> None:
        conv = ConversationState()
        conv.add_user_message("Hello")
        msgs = conv.messages
        msgs.append(Message(role="user", content="extra"))
        assert len(conv) == 1