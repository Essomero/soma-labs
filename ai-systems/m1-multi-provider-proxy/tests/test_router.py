"""Tests for the LLM Router — selection logic, fallback, capability matching."""

from __future__ import annotations

import pytest

from src.provider_router import (
    BUILTIN_MODELS,
    Capability,
    ModelConfig,
    Router,
)


# ===================================================================
# ModelConfig
# ===================================================================


class TestModelConfig:
    def test_valid_config(self) -> None:
        cfg = ModelConfig(
            name="test-model",
            provider="test-provider",
            capabilities={Capability.CHAT},
            max_tokens=4096,
            cost_per_1k_tokens=0.01,
        ).check()
        assert cfg.name == "test-model"
        assert cfg.supports(Capability.CHAT)
        assert not cfg.supports(Capability.VISION)

    def test_empty_name_raises(self) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            ModelConfig(name="", provider="p", max_tokens=100).check()

    def test_empty_provider_raises(self) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            ModelConfig(name="m", provider="", max_tokens=100).check()

    def test_zero_max_tokens_raises(self) -> None:
        with pytest.raises(ValueError, match="must be positive"):
            ModelConfig(name="m", provider="p", max_tokens=0).check()

    def test_negative_cost_raises(self) -> None:
        with pytest.raises(ValueError, match="must be non-negative"):
            ModelConfig(name="m", provider="p", cost_per_1k_tokens=-0.01).check()

    def test_supports_all(self) -> None:
        cfg = ModelConfig(
            name="m",
            provider="p",
            capabilities={Capability.CHAT, Capability.STREAMING},
        )
        assert cfg.supports_all({Capability.CHAT})
        assert cfg.supports_all({Capability.CHAT, Capability.STREAMING})
        assert not cfg.supports_all({Capability.CHAT, Capability.VISION})


# ===================================================================
# Router — built-in models
# ===================================================================


class TestRouterBuiltins:
    def test_has_builtin_models(self) -> None:
        router = Router()
        assert len(router.models) == len(BUILTIN_MODELS)

    def test_builtin_names(self) -> None:
        names = {m.name for m in Router().models}
        assert "gpt-4o" in names
        assert "claude-3-5-sonnet" in names
        assert "gemini-1.5-pro" in names
        assert "deepseek-chat" in names

    def test_register_replaces_duplicate(self) -> None:
        router = Router()
        custom = ModelConfig(
            name="gpt-4o",
            provider="custom",
            capabilities={Capability.CHAT},
        )
        router.register(custom)
        matches = router.select({Capability.CHAT})
        assert len(matches) >= 1
        # Our custom gpt-4o should be the only gpt-4o now
        gpt4os = [m for m in router.models if m.name == "gpt-4o"]
        assert len(gpt4os) == 1
        assert gpt4os[0].provider == "custom"

    def test_register_invalid_rejected(self) -> None:
        router = Router()
        with pytest.raises(ValueError, match="must be positive"):
            router.register(
                ModelConfig(name="bad", provider="p", max_tokens=0)
            )


# ===================================================================
# Router — selection
# ===================================================================


class TestRouterSelection:
    def test_select_chat_models(self) -> None:
        router = Router()
        matches = router.select({Capability.CHAT})
        assert len(matches) > 0
        # Every result must support CHAT
        for m in matches:
            assert m.supports(Capability.CHAT)

    def test_select_sorted_by_cost(self) -> None:
        router = Router()
        matches = router.select({Capability.CHAT})
        costs = [m.cost_per_1k_tokens for m in matches]
        assert costs == sorted(costs)

    def test_select_by_provider(self) -> None:
        router = Router()
        matches = router.select({Capability.CHAT}, preferred_provider="anthropic")
        assert all(m.provider == "anthropic" for m in matches)

    def test_select_by_max_cost(self) -> None:
        router = Router()
        matches = router.select({Capability.CHAT}, max_cost=0.003)
        assert all(m.cost_per_1k_tokens <= 0.003 for m in matches)

    def test_select_no_match(self) -> None:
        router = Router()
        matches = router.select(
            {Capability.EMBEDDING, Capability.VISION},
            allow_fallback=False,
        )
        # No model supports both embedding and vision
        assert len(matches) == 0

    def test_select_no_match_with_fallback(self) -> None:
        """With fallback, EMBEDDING+VISION should match text-embedding-3-small
        (fallback drops VISION, leaving EMBEDDING which the embedding model supports)."""
        router = Router()
        matches = router.select({Capability.EMBEDDING, Capability.VISION})
        assert len(matches) >= 1
        assert matches[0].name == "text-embedding-3-small"

    def test_select_one_returns_cheapest(self) -> None:
        router = Router()
        best = router.select_one({Capability.CHAT, Capability.STREAMING})
        assert best is not None
        assert best.supports(Capability.CHAT)
        assert best.supports(Capability.STREAMING)

    def test_select_one_returns_none(self) -> None:
        router = Router()
        best = router.select_one(
            {Capability.EMBEDDING, Capability.VISION},
            allow_fallback=False,
        )
        assert best is None


# ===================================================================
# Router — fallback
# ===================================================================


class TestRouterFallback:
    """Verify fallback drops non-essential capabilities."""

    def test_fallback_drops_vision(self) -> None:
        router = Router()
        # Many models don't have VISION, but fallback should drop it
        matches = router.select({Capability.CHAT, Capability.VISION})
        assert len(matches) > 0
        # The matched models should still support CHAT
        assert all(m.supports(Capability.CHAT) for m in matches)

    def test_fallback_drops_json_mode(self) -> None:
        router = Router()
        # claude-3-haiku doesn't have JSON_MODE, but many have CHAT+STREAMING
        matches = router.select(
            {Capability.CHAT, Capability.STREAMING, Capability.JSON_MODE},
        )
        assert len(matches) > 0
        # At least one result should have JSON_MODE in strict match,
        # but if fallback kicked in, some may not.
        # The important thing: every result supports CHAT+STREAMING
        assert all(m.supports(Capability.STREAMING) for m in matches)

    def test_fallback_drops_function_calling(self) -> None:
        router = Router()
        matches = router.select(
            {Capability.CHAT, Capability.FUNCTION_CALLING, Capability.VISION},
        )
        # claude-3-haiku doesn't have FUNCTION_CALLING but has CHAT+VISION
        assert len(matches) > 0
        assert all(m.supports(Capability.CHAT) for m in matches)

    def test_fallback_disabled_returns_empty(self) -> None:
        router = Router()
        matches = router.select(
            {Capability.CHAT, Capability.EMBEDDING},
            allow_fallback=False,
        )
        assert len(matches) == 0


# ===================================================================
# Router — cost estimation
# ===================================================================


class TestRouterCost:
    def test_estimate_cost_known_model(self) -> None:
        router = Router()
        cost = router.estimate_cost("gpt-4o", 1000)
        assert cost is not None
        assert cost == 0.015  # 1000 tokens at $0.015/1K

    def test_estimate_cost_unknown_model(self) -> None:
        router = Router()
        cost = router.estimate_cost("nonexistent-model", 1000)
        assert cost is None

    def test_estimate_cost_scales(self) -> None:
        router = Router()
        cost_500 = router.estimate_cost("gpt-4o-mini", 500)
        cost_2000 = router.estimate_cost("gpt-4o-mini", 2000)
        assert cost_2000 == cost_500 * 4


# ===================================================================
# Router — endpoint checking (unit, no real network)
# ===================================================================


class TestRouterEndpoint:
    def test_check_endpoint_unknown_model(self) -> None:
        router = Router()
        result = router.select_one(
            {Capability.CHAT},
            preferred_provider="unknown_provider",
        )
        assert result is None

    def test_find_model(self) -> None:
        router = Router()
        cfg = router._find("gpt-4o")
        assert cfg is not None
        assert cfg.provider == "openai"

    def test_find_missing(self) -> None:
        router = Router()
        assert router._find("nonexistent") is None

    def test_default_endpoint_openai(self) -> None:
        url = Router._default_endpoint("openai")
        assert url == "https://api.openai.com/v1"

    def test_default_endpoint_unknown(self) -> None:
        url = Router._default_endpoint("unknown-provider")
        assert url is None


# ===================================================================
# Router — custom model registration
# ===================================================================


class TestRouterCustomModels:
    def test_register_and_select_custom(self) -> None:
        router = Router()
        router.register(
            ModelConfig(
                name="my-local-model",
                provider="ollama",
                capabilities={
                    Capability.CHAT,
                    Capability.STREAMING,
                    Capability.VISION,
                },
                max_tokens=4096,
                cost_per_1k_tokens=0.0,
            )
        )
        matches = router.select(
            {Capability.CHAT, Capability.VISION},
            preferred_provider="ollama",
        )
        assert len(matches) == 1
        assert matches[0].name == "my-local-model"

    def test_multiple_custom_models(self) -> None:
        router = Router()
        router.register(
            ModelConfig(
                name="fast-model",
                provider="local",
                capabilities={Capability.CHAT},
                cost_per_1k_tokens=0.001,
            )
        )
        router.register(
            ModelConfig(
                name="smart-model",
                provider="local",
                capabilities={Capability.CHAT, Capability.FUNCTION_CALLING},
                cost_per_1k_tokens=0.005,
            )
        )
        matches = router.select({Capability.CHAT})
        # Both should match; cheapest first
        assert len(matches) >= 2
        assert matches[0].cost_per_1k_tokens <= matches[1].cost_per_1k_tokens


# ===================================================================
# Router — edge cases
# ===================================================================


class TestRouterEdgeCases:
    def test_empty_required_capabilities(self) -> None:
        router = Router()
        matches = router.select(set())
        assert len(matches) > 0  # all models match nothing

    def test_all_capabilities_no_match(self) -> None:
        router = Router()
        all_caps = set(Capability)
        matches = router.select(all_caps, allow_fallback=False)
        # No single model supports everything
        assert len(matches) == 0

    def test_all_capabilities_with_fallback(self) -> None:
        """With fallback, all capabilities should eventually match every model
        as each capability gets dropped one by one."""
        router = Router()
        all_caps = set(Capability)
        matches = router.select(all_caps, allow_fallback=True)
        assert len(matches) > 0

    def test_preferred_provider_no_match(self) -> None:
        router = Router()
        matches = router.select(
            {Capability.CHAT},
            preferred_provider="nonexistent",
        )
        assert len(matches) == 0

    def test_models_property_isolation(self) -> None:
        router = Router()
        snapshot = router.models
        snapshot.append(
            ModelConfig(name="extra", provider="p")
        )
        assert len(router.models) == len(BUILTIN_MODELS)

    def test_register_empty_name_rejected(self) -> None:
        router = Router()
        with pytest.raises(ValueError, match="must not be empty"):
            router.register(ModelConfig(name="", provider="p"))