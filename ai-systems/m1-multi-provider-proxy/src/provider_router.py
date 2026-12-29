"""LLM Router — multi-provider model selection with capability matching and fallback."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, Self

import httpx


class Capability(Enum):
    """Capabilities an LLM model may support."""

    CHAT = "chat"
    COMPLETION = "completion"
    EMBEDDING = "embedding"
    FUNCTION_CALLING = "function_calling"
    STREAMING = "streaming"
    VISION = "vision"
    JSON_MODE = "json_mode"


# ---------------------------------------------------------------------------
# Priority ordering for fallback — least essential first.
_FALLBACK_ORDER: list[Capability] = [
    Capability.VISION,
    Capability.EMBEDDING,
    Capability.FUNCTION_CALLING,
    Capability.STREAMING,
    Capability.JSON_MODE,
    Capability.COMPLETION,
]


@dataclass
class ModelConfig:
    """Configuration for a single LLM model endpoint.

    Attributes:
        name: Human-readable model identifier (e.g. ``"gpt-4o"``).
        provider: Provider slug (e.g. ``"openai"``, ``"anthropic"``).
        capabilities: Set of capabilities this model supports.
        max_tokens: Maximum output tokens the model can produce.
        cost_per_1k_tokens: Cost in USD per 1K output tokens (used for
            cost-aware routing).
        endpoint: Optional full URL override for the provider's API.
    """

    name: str
    provider: str
    capabilities: set[Capability] = field(default_factory=set)
    max_tokens: int = 4096
    cost_per_1k_tokens: float = 0.0
    endpoint: str | None = None

    # ------------------------------------------------------------------
    # Validation (invoked from __post_init__ when frozen, but we do it
    # explicitly in a factory or check method for mutability).
    def check(self) -> Self:
        """Validate model config invariants."""
        if not self.name:
            raise ValueError("model name must not be empty")
        if not self.provider:
            raise ValueError("provider must not be empty")
        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        if self.cost_per_1k_tokens < 0:
            raise ValueError("cost_per_1k_tokens must be non-negative")
        return self

    def supports(self, capability: Capability) -> bool:
        """Return True if this model advertises *capability*."""
        return capability in self.capabilities

    def supports_all(self, capabilities: set[Capability]) -> bool:
        """Return True if this model supports every requested capability."""
        return capabilities.issubset(self.capabilities)


# ---------------------------------------------------------------------------
# Built-in model registry  —  a curated set of well-known models.
# Learners can extend this at runtime via Router.register().
BUILTIN_MODELS: list[ModelConfig] = [
    ModelConfig(
        name="gpt-4o",
        provider="openai",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.FUNCTION_CALLING,
            Capability.VISION,
            Capability.JSON_MODE,
        },
        max_tokens=16384,
        cost_per_1k_tokens=0.015,
    ),
    ModelConfig(
        name="gpt-4o-mini",
        provider="openai",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.FUNCTION_CALLING,
            Capability.JSON_MODE,
        },
        max_tokens=16384,
        cost_per_1k_tokens=0.003,
    ),
    ModelConfig(
        name="claude-3-5-sonnet",
        provider="anthropic",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.FUNCTION_CALLING,
            Capability.VISION,
        },
        max_tokens=8192,
        cost_per_1k_tokens=0.015,
    ),
    ModelConfig(
        name="claude-3-haiku",
        provider="anthropic",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.VISION,
        },
        max_tokens=4096,
        cost_per_1k_tokens=0.0025,
    ),
    ModelConfig(
        name="gemini-1.5-pro",
        provider="google",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.FUNCTION_CALLING,
            Capability.VISION,
            Capability.JSON_MODE,
        },
        max_tokens=8192,
        cost_per_1k_tokens=0.01,
    ),
    ModelConfig(
        name="text-embedding-3-small",
        provider="openai",
        capabilities={Capability.EMBEDDING},
        max_tokens=1,
        cost_per_1k_tokens=0.00002,
    ),
    ModelConfig(
        name="llama-3-70b",
        provider="together",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.FUNCTION_CALLING,
        },
        max_tokens=8192,
        cost_per_1k_tokens=0.0059,
    ),
    ModelConfig(
        name="deepseek-chat",
        provider="deepseek",
        capabilities={
            Capability.CHAT,
            Capability.STREAMING,
            Capability.JSON_MODE,
        },
        max_tokens=8192,
        cost_per_1k_tokens=0.002,
    ),
]


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------


class Router:
    """Selects LLM models based on capability requirements and cost constraints.

    The router maintains a registry of :class:`ModelConfig` entries and
    provides :meth:`select` to find the best matching model, with optional
    fallback when the strict capability set cannot be satisfied.

    Usage::

        router = Router()
        matches = router.select({Capability.CHAT, Capability.STREAMING})
        best = matches[0]  # cheapest model with the required capabilities
    """

    def __init__(self, models: list[ModelConfig] | None = None) -> None:
        self._models: list[ModelConfig] = list(models or BUILTIN_MODELS)

    # ------------------------------------------------------------------
    # Registry management
    # ------------------------------------------------------------------

    def register(self, config: ModelConfig) -> Self:
        """Register a new model config.

        If a model with the same name already exists it is **replaced**
        so that callers can override built-in entries.
        """
        config.check()
        self._unregister(config.name)
        self._models.append(config)
        return self

    def _unregister(self, name: str) -> None:
        self._models[:] = [m for m in self._models if m.name != name]

    @property
    def models(self) -> list[ModelConfig]:
        """Return a snapshot of registered models."""
        return list(self._models)

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------

    def select(
        self,
        required: set[Capability],
        *,
        preferred_provider: str | None = None,
        max_cost: float | None = None,
        allow_fallback: bool = True,
    ) -> list[ModelConfig]:
        """Return matching models sorted by cost (cheapest first).

        Parameters
        ----------
        required:
            Capabilities the selected model **must** satisfy.
        preferred_provider:
            If given, only consider models from this provider.
        max_cost:
            Maximum cost per 1K tokens (USD). Models exceeding this are
            excluded.
        allow_fallback:
            If *True* and no model supports all *required* capabilities,
            the router retries after dropping non-essential capabilities
            in order of least importance (:data:`_FALLBACK_ORDER`).

        Returns
        -------
        list[ModelConfig]
            Matching models sorted ascending by *cost_per_1k_tokens*.
            Empty when no model matches.
        """
        candidates = self._filter_base(required, preferred_provider, max_cost)

        # Strict match
        results = [m for m in candidates if m.supports_all(required)]

        # Fallback: drop capabilities one at a time
        if not results and allow_fallback:
            remaining = set(required)
            for cap in _FALLBACK_ORDER:
                remaining.discard(cap)
                if not remaining:
                    break
                results = [m for m in candidates if m.supports_all(remaining)]
                if results:
                    break

        results.sort(key=lambda m: m.cost_per_1k_tokens)
        return results

    def select_one(
        self,
        required: set[Capability],
        *,
        preferred_provider: str | None = None,
        max_cost: float | None = None,
        allow_fallback: bool = True,
    ) -> ModelConfig | None:
        """Convenience: return the single cheapest match or *None*."""
        matches = self.select(
            required,
            preferred_provider=preferred_provider,
            max_cost=max_cost,
            allow_fallback=allow_fallback,
        )
        return matches[0] if matches else None

    def _filter_base(
        self,
        required: set[Capability],
        preferred_provider: str | None,
        max_cost: float | None,
    ) -> list[ModelConfig]:
        candidates: list[ModelConfig] = []
        for m in self._models:
            if preferred_provider and m.provider != preferred_provider:
                continue
            if max_cost is not None and m.cost_per_1k_tokens > max_cost:
                continue
            if required and not m.capabilities.intersection(required):
                continue
            candidates.append(m)
        return candidates

    # ------------------------------------------------------------------
    # Cost estimation helpers
    # ------------------------------------------------------------------

    def estimate_cost(self, model_name: str, tokens: int) -> float | None:
        """Return estimated cost in USD for *tokens* output on *model_name*.

        Returns *None* if the model is not registered.
        """
        for m in self._models:
            if m.name == model_name:
                return m.cost_per_1k_tokens * (tokens / 1000.0)
        return None

    # ------------------------------------------------------------------
    # Provider health (exercises httpx integration)
    # ------------------------------------------------------------------

    async def check_endpoint(self, model_name: str, timeout: float = 5.0) -> bool:
        """Ping the model's endpoint to verify reachability.

        Uses *endpoint* from the model config when set, otherwise builds a
        well-known URL for the provider.

        Returns *True* if the endpoint responds with a non-5xx status.
        """
        config = self._find(model_name)
        if config is None:
            return False
        url = config.endpoint or self._default_endpoint(config.provider)
        if not url:
            return False
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout)) as client:
                resp = await client.head(url, follow_redirects=True)
                return resp.status_code < 500
        except (httpx.RequestError, httpx.TimeoutException):
            return False

    def _find(self, name: str) -> ModelConfig | None:
        for m in self._models:
            if m.name == name:
                return m
        return None

    @staticmethod
    def _default_endpoint(provider: str) -> str | None:
        mapping: dict[str, str] = {
            "openai": "https://api.openai.com/v1",
            "anthropic": "https://api.anthropic.com",
            "google": "https://generativelanguage.googleapis.com",
            "together": "https://api.together.xyz",
            "deepseek": "https://api.deepseek.com",
        }
        return mapping.get(provider)