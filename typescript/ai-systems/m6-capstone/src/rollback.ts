/**
 * RollbackManager — versioned configuration, snapshot diffing,
 * model pinning, and safe rollback for AI system deployments.
 *
 * Module 6: Production Hardening — Capstone integration.
 */

import crypto from "node:crypto";

// ─── Types ───────────────────────────────────────────────────────────

export interface ConfigSnapshot {
  /** Unique snapshot identifier (hash of content + timestamp) */
  id: string;
  /** ISO-8601 timestamp of creation */
  createdAt: string;
  /** Semantic version tag (e.g. "v1.2.3") */
  version: string;
  /** Human-readable label */
  label: string;
  /** The configuration data (serializable) */
  config: Record<string, unknown>;
  /** Which AI model(s) are pinned */
  pinnedModels: Record<string, string>;
  /** Active feature flags */
  featureFlags: Record<string, boolean>;
  /** Environment this snapshot targets */
  environment: "development" | "staging" | "production";
  /** Optional metadata */
  metadata?: Record<string, string>;
}

export interface DiffEntry {
  /** Path to the changed key (dot-notation) */
  path: string;
  /** Previous value (null if added) */
  from: unknown;
  /** New value (null if removed) */
  to: unknown;
  /** Change type */
  type: "added" | "removed" | "modified";
}

export interface ModelPin {
  /** Logical name for the model slot (e.g. "chat", "embedding", "summary") */
  slot: string;
  /** Model identifier with version (e.g. "gpt-4o-2024-08-06") */
  modelId: string;
  /** Provider name */
  provider: string;
  /** Pinning reason */
  reason: string;
  /** When this pin was established */
  pinnedAt: string;
}

export interface RollbackPlan {
  /** The target snapshot to roll back to */
  target: ConfigSnapshot;
  /** Diffs from current to target */
  diffs: DiffEntry[];
  /** Model slots that would change */
  modelChanges: Array<{ slot: string; from: string; to: string }>;
  /** Feature flags that would toggle */
  flagChanges: Array<{ flag: string; from: boolean; to: boolean }>;
  /** Risk assessment */
  riskLevel: "low" | "medium" | "high";
  /** Reasoning for the risk level */
  riskReason: string;
}

// ─── RollbackManager ─────────────────────────────────────────────────

export class RollbackManager {
  private snapshots: ConfigSnapshot[] = [];
  private currentIndex = -1;
  private modelPins: ModelPin[] = [];
  private maxHistory: number;

  constructor(maxHistory = 50) {
    this.maxHistory = maxHistory;
  }

  // ─── Snapshot management ──────────────────────────

  /** Create a new configuration snapshot and push it onto the history */
  createSnapshot(params: {
    version: string;
    label: string;
    config: Record<string, unknown>;
    pinnedModels?: Record<string, string>;
    featureFlags?: Record<string, boolean>;
    environment?: "development" | "staging" | "production";
    metadata?: Record<string, string>;
  }): ConfigSnapshot {
    const timestamp = new Date().toISOString();
    const raw = `${timestamp}:${params.version}:${JSON.stringify(params.config)}`;
    const id = crypto.createHash("sha256").update(raw).digest("hex").slice(0, 16);

    const snapshot: ConfigSnapshot = {
      id,
      createdAt: timestamp,
      version: params.version,
      label: params.label,
      config: params.config,
      pinnedModels: params.pinnedModels ?? {},
      featureFlags: params.featureFlags ?? {},
      environment: params.environment ?? "development",
      metadata: params.metadata,
    };

    // Trim history if at capacity
    if (this.snapshots.length >= this.maxHistory) {
      this.snapshots.shift();
      if (this.currentIndex >= 0) this.currentIndex--;
    }

    this.snapshots.push(snapshot);
    this.currentIndex = this.snapshots.length - 1;
    return snapshot;
  }

  /** Get all stored snapshots, newest first */
  getHistory(): ConfigSnapshot[] {
    return [...this.snapshots].reverse();
  }

  /** Find a snapshot by id, version, or label prefix */
  findSnapshot(query: string): ConfigSnapshot | undefined {
    return this.snapshots.find(
      (s) =>
        s.id === query ||
        s.version === query ||
        s.label.startsWith(query) ||
        s.label.includes(query),
    );
  }

  /** Get the current (latest) snapshot */
  getCurrent(): ConfigSnapshot | undefined {
    if (this.currentIndex < 0 || this.currentIndex >= this.snapshots.length) {
      return undefined;
    }
    return this.snapshots[this.currentIndex];
  }

  // ─── Diff & rollback ──────────────────────────────

  /** Compute differences between two config objects (dot-notation paths) */
  diffConfigs(
    from: Record<string, unknown>,
    to: Record<string, unknown>,
  ): DiffEntry[] {
    const diffs: DiffEntry[] = [];
    const allKeys = new Set([...Object.keys(from), ...Object.keys(to)]);

    for (const key of allKeys) {
      if (key in from && !(key in to)) {
        diffs.push({ path: key, from: from[key], to: null, type: "removed" });
      } else if (!(key in from) && key in to) {
        diffs.push({ path: key, from: null, to: to[key], type: "added" });
      } else if (
        !deepEqual(from[key], to[key])
      ) {
        diffs.push({ path: key, from: from[key], to: to[key], type: "modified" });
      }
    }
    return diffs;
  }

  /** Build a rollback plan from current state to a target snapshot */
  planRollback(targetId: string): RollbackPlan | { error: string } {
    const target = this.findSnapshot(targetId);
    if (!target) return { error: `Snapshot "${targetId}" not found` };

    const current = this.getCurrent();
    if (!current) return { error: "No current snapshot to roll back from" };

    if (target.id === current.id) {
      return { error: "Target snapshot is the current snapshot — nothing to roll back" };
    }

    // Config diffs
    const configDiffs = this.diffConfigs(current.config, target.config);

    // Model changes
    const modelChanges: RollbackPlan["modelChanges"] = [];
    const allSlots = new Set([
      ...Object.keys(current.pinnedModels),
      ...Object.keys(target.pinnedModels),
    ]);
    for (const slot of allSlots) {
      const from = current.pinnedModels[slot] ?? "(none)";
      const to = target.pinnedModels[slot] ?? "(none)";
      if (from !== to) {
        modelChanges.push({ slot, from, to });
      }
    }

    // Feature flag changes
    const flagChanges: RollbackPlan["flagChanges"] = [];
    const allFlags = new Set([
      ...Object.keys(current.featureFlags),
      ...Object.keys(target.featureFlags),
    ]);
    for (const flag of allFlags) {
      const from = current.featureFlags[flag] ?? false;
      const to = target.featureFlags[flag] ?? false;
      if (from !== to) {
        flagChanges.push({ flag, from, to });
      }
    }

    // Risk assessment
    const risk = this.assessRisk(configDiffs, modelChanges, flagChanges);

    return {
      target,
      diffs: configDiffs,
      modelChanges,
      flagChanges,
      riskLevel: risk.level,
      riskReason: risk.reason,
    };
  }

  /** Execute a planned rollback (advance current index to the target) */
  executeRollback(targetId: string): { success: boolean; snapshot: ConfigSnapshot; diffs: DiffEntry[] } | { error: string } {
    const plan = this.planRollback(targetId);
    if ("error" in plan) return plan;

    const idx = this.snapshots.findIndex((s) => s.id === plan.target.id);
    if (idx < 0) return { error: "Target snapshot disappeared from history" };

    this.currentIndex = idx;
    const diffs = plan.diffs;
    return {
      success: true,
      snapshot: this.snapshots[idx],
      diffs,
    };
  }

  // ─── Model pinning ─────────────────────────────────

  /** Pin a model to a specific slot */
  pinModel(pin: Omit<ModelPin, "pinnedAt">): ModelPin {
    const existing = this.modelPins.findIndex((p) => p.slot === pin.slot);
    const newPin: ModelPin = { ...pin, pinnedAt: new Date().toISOString() };

    if (existing >= 0) {
      this.modelPins[existing] = newPin;
    } else {
      this.modelPins.push(newPin);
    }
    return newPin;
  }

  /** Remove a model pin for a given slot */
  unpinModel(slot: string): boolean {
    const idx = this.modelPins.findIndex((p) => p.slot === slot);
    if (idx < 0) return false;
    this.modelPins.splice(idx, 1);
    return true;
  }

  /** Get all active model pins */
  getPins(): ModelPin[] {
    return [...this.modelPins];
  }

  /** Enforce model pins on a config — ensures pinned models are used */
  enforcePins(
    config: Record<string, unknown>,
  ): { config: Record<string, unknown>; violations: string[] } {
    const violations: string[] = [];
    const enforced = { ...config };

    for (const pin of this.modelPins) {
      const currentModel = enforced[pin.slot] as string | undefined;
      if (currentModel && currentModel !== pin.modelId) {
        violations.push(
          `Slot "${pin.slot}" has "${currentModel}" but pin requires "${pin.modelId}"`,
        );
        enforced[pin.slot] = pin.modelId;
      }
    }

    return { config: enforced, violations };
  }

  // ─── Private helpers ──────────────────────────────

  private assessRisk(
    configDiffs: DiffEntry[],
    modelChanges: RollbackPlan["modelChanges"],
    flagChanges: RollbackPlan["flagChanges"],
  ): { level: "low" | "medium" | "high"; reason: string } {
    const reasons: string[] = [];

    if (modelChanges.length > 0) {
      reasons.push(`${modelChanges.length} model slot(s) would change`);
    }

    const destructiveKeys = configDiffs.filter(
      (d) =>
        d.path.includes("rate_limit") ||
        d.path.includes("timeout") ||
        d.path.includes("concurrency") ||
        d.path.includes("database") ||
        d.path.includes("auth"),
    );
    if (destructiveKeys.length > 0) {
      reasons.push(
        `${destructiveKeys.length} infrastructure-affecting key(s) change (${destructiveKeys.map((d) => d.path).join(", ")})`,
      );
    }

    const criticalFlagChanges = flagChanges.filter(
      (f) =>
        f.flag.includes("maintenance") ||
        f.flag.includes("disable") ||
        f.flag.includes("readonly"),
    );
    if (criticalFlagChanges.length > 0) {
      reasons.push(
        `${criticalFlagChanges.length} critical feature flag(s) would toggle (${criticalFlagChanges.map((f) => f.flag).join(", ")})`,
      );
    }

    if (modelChanges.length >= 2 || destructiveKeys.length >= 2) {
      return { level: "high", reason: reasons.join("; ") || "Multiple high-impact changes" };
    }
    if (modelChanges.length === 1 || destructiveKeys.length === 1 || reasons.length >= 2) {
      return { level: "medium", reason: reasons.join("; ") || "Moderate-impact changes" };
    }
    return { level: "low", reason: reasons.join("; ") || "Minor configuration adjustments" };
  }
}

// ─── Snapshot serialization ──────────────────────────────────────────

/** Serialize a snapshot to JSON for storage */
export function serializeSnapshot(snapshot: ConfigSnapshot): string {
  return JSON.stringify(snapshot, null, 2);
}

/** Deserialize a snapshot from JSON */
export function deserializeSnapshot(json: string): ConfigSnapshot {
  return JSON.parse(json) as ConfigSnapshot;
}

/** Create a Guardrails config with pinned models enforced */
export function createPinnedConfig(
  baseConfig: Record<string, unknown>,
  pins: ModelPin[],
): Record<string, unknown> {
  const config = { ...baseConfig };
  for (const pin of pins) {
    config[`${pin.slot}_model`] = pin.modelId;
    config[`${pin.slot}_provider`] = pin.provider;
  }
  return config;
}

// ─── Helpers ─────────────────────────────────────────────────────────

/** Deep equality check for JSON-serializable values */
function deepEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a == null || b == null) return a === b;
  if (typeof a !== typeof b) return false;
  if (typeof a !== "object") return a === b;

  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    return a.every((val, i) => deepEqual(val, b[i]));
  }

  const aKeys = Object.keys(a as Record<string, unknown>);
  const bKeys = Object.keys(b as Record<string, unknown>);
  if (aKeys.length !== bKeys.length) return false;

  for (const key of aKeys) {
    if (!(key in (b as Record<string, unknown>))) return false;
    if (!deepEqual((a as Record<string, unknown>)[key], (b as Record<string, unknown>)[key])) return false;
  }
  return true;
}