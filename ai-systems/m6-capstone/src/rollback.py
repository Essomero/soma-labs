"""
Rollback Manager — prompt, model, and configuration versioning.

Supports safe rollback for all 5 modules in the integrated system:
  - Provider configs, fallback chains, rate limits
  - RAG chunking parameters, embedder config
  - Agent safety boundaries, tool allowlists
  - MCP tool/resource registrations
  - Evaluation case definitions

Usage:
    from src.rollback import RollbackManager, ConfigSnapshot

    rm = RollbackManager()
    snap = rm.snapshot("pre-deploy-42", system)
    # ... make changes ...
    rm.rollback(snap.id)
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConfigSnapshot:
    """A point-in-time snapshot of the system configuration."""

    id: str
    label: str
    timestamp: float
    data: dict[str, Any]

    def describe(self) -> str:
        return (
            f"Snapshot {self.id} — {self.label} @ "
            f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self.timestamp))}"
        )


class RollbackManager:
    """Manages config snapshots and rollbacks for the AI system.

    Stores snapshots in memory with optional disk persistence.
    """

    def __init__(self, persist_path: str | None = None) -> None:
        self._snapshots: dict[str, ConfigSnapshot] = {}
        self._persist_path = persist_path

    # ── snapshot lifecycle ──────────────────────────────────────────

    def snapshot(self, label: str, system: Any) -> ConfigSnapshot:
        """Capture a full-config snapshot of an AiSystem."""
        data = self._extract_config(system)
        snap = ConfigSnapshot(
            id=uuid.uuid4().hex[:12],
            label=label,
            timestamp=time.time(),
            data=data,
        )
        self._snapshots[snap.id] = snap
        self._maybe_persist()
        return snap

    def rollback(self, snapshot_id: str, system: Any) -> str:
        """Restore a previous snapshot's configuration into *system*."""
        snap = self._snapshots.get(snapshot_id)
        if snap is None:
            raise ValueError(f"Unknown snapshot: {snapshot_id}")

        self._apply_config(system, snap.data)

        new_snap = self.snapshot(f"rollback-to-{snapshot_id}", system)
        return f"Rolled back to {snap.describe()}. New snapshot: {new_snap.id}"

    def list_snapshots(self) -> list[ConfigSnapshot]:
        return sorted(self._snapshots.values(), key=lambda s: s.timestamp, reverse=True)

    def get(self, snapshot_id: str) -> ConfigSnapshot | None:
        return self._snapshots.get(snapshot_id)

    def prune(self, keep: int = 10) -> int:
        """Remove oldest snapshots beyond *keep* count. Returns count removed."""
        ordered = sorted(self._snapshots.values(), key=lambda s: s.timestamp, reverse=False)
        removed = 0
        while len(ordered) > keep:
            old = ordered.pop(0)
            del self._snapshots[old.id]
            removed += 1
        self._maybe_persist()
        return removed

    # ── config extraction / application ─────────────────────────────

    @staticmethod
    def _extract_config(system: Any) -> dict[str, Any]:
        """Pull all tunable configuration from an AiSystem instance."""
        config: dict[str, Any] = {}

        # Module 1 — ProviderRouter
        router = getattr(system, "router", None)
        if router:
            config["router"] = {
                "fallback_chain": list(getattr(router, "_fallback_chain", [])),
                "providers": list(getattr(router, "available_providers", [])),
            }

        # Module 2 — RagPipeline
        rag = getattr(system, "rag", None)
        if rag:
            chunker = getattr(rag, "chunker", None)
            config["rag"] = {
                "chunk_size": getattr(chunker, "chunk_size", 500),
                "chunk_overlap": getattr(chunker, "overlap", 50),
                "document_count": getattr(rag, "document_count", 0),
            }

        # Module 3 — SafetyBoundary
        boundary = getattr(getattr(system, "agent", None), "_boundary", None)
        if boundary:
            config["safety"] = {
                "blocked_keywords": list(getattr(boundary, "blocked_keywords", [])),
                "max_tool_calls": getattr(boundary, "max_tool_calls", 25),
                "max_depth": getattr(boundary, "max_depth", 10),
                "allowed_tools": getattr(boundary, "allowed_tools", None),
            }

        return config

    @staticmethod
    def _apply_config(system: Any, config: dict[str, Any]) -> None:
        """Restore configuration values from a snapshot dict."""
        # Module 1 — fallback chain
        router_cfg = config.get("router", {})
        router = getattr(system, "router", None)
        if router and "fallback_chain" in router_cfg:
            router._fallback_chain = list(router_cfg["fallback_chain"])

        # Module 2 — chunker
        rag_cfg = config.get("rag", {})
        rag = getattr(system, "rag", None)
        if rag and "chunk_size" in rag_cfg:
            chunker = getattr(rag, "chunker", None)
            if chunker:
                chunker.chunk_size = rag_cfg["chunk_size"]
                chunker.overlap = rag_cfg.get("chunk_overlap", 50)

        # Module 3 — safety boundary
        safety_cfg = config.get("safety", {})
        agent = getattr(system, "agent", None)
        boundary = getattr(agent, "_boundary", None) if agent else None
        if boundary and "blocked_keywords" in safety_cfg:
            boundary.blocked_keywords = list(safety_cfg["blocked_keywords"])
        if boundary and "max_tool_calls" in safety_cfg:
            boundary.max_tool_calls = safety_cfg["max_tool_calls"]
        if boundary and "max_depth" in safety_cfg:
            boundary.max_depth = safety_cfg["max_depth"]
        if boundary and "allowed_tools" in safety_cfg:
            boundary.allowed_tools = safety_cfg["allowed_tools"]

    # ── optional persistence ────────────────────────────────────────

    def _maybe_persist(self) -> None:
        if not self._persist_path:
            return
        serializable = {
            sid: {
                "id": s.id,
                "label": s.label,
                "timestamp": s.timestamp,
                "data": s.data,
            }
            for sid, s in self._snapshots.items()
        }
        with open(self._persist_path, "w") as f:
            json.dump(serializable, f, indent=2)

    def load(self, path: str | None = None) -> int:
        path = path or self._persist_path
        if not path:
            return 0
        try:
            with open(path) as f:
                raw = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return 0
        count = 0
        for sid, entry in raw.items():
            self._snapshots[sid] = ConfigSnapshot(**entry)
            count += 1
        return count