/**
 * Architecture — document template system, failure mode analysis,
 * system component registry, and deployment topology for AI systems.
 *
 * Module 6: Production Hardening — Capstone integration.
 */

// ─── Core types ──────────────────────────────────────────────────────

export type ComponentType =
  | "llm_gateway"
  | "rag_pipeline"
  | "agent_orchestrator"
  | "mcp_server"
  | "eval_harness"
  | "prompt_router"
  | "guardrails"
  | "data_ingestion"
  | "monitoring"
  | "cache_layer";

export type FailureModeCategory =
  | "latency"
  | "accuracy"
  | "safety"
  | "reliability"
  | "security"
  | "cost"
  | "data_integrity";

export type MitigationPriority = "p0_critical" | "p1_high" | "p2_medium" | "p3_low";

export interface SystemComponent {
  /** Unique component name */
  name: string;
  /** Component type */
  type: ComponentType;
  /** What this component does */
  purpose: string;
  /** One-line description of inputs */
  inputs: string;
  /** One-line description of outputs */
  outputs: string;
  /** Dependencies on other components (by name) */
  dependsOn: string[];
  /** Whether this is a single point of failure */
  isSPOF: boolean;
  /** Notes on scaling behavior */
  scaling: string;
}

export interface FailureMode {
  /** Unique identifier for the failure mode */
  id: string;
  /** What can go wrong */
  description: string;
  /** Category this failure falls under */
  category: FailureModeCategory;
  /** Likelihood (0-1) */
  likelihood: number;
  /** Impact severity (0-1) */
  impact: number;
  /** Calculated risk score (likelihood × impact) */
  riskScore: number;
  /** Concrete effect on users */
  userImpact: string;
  /** Actionable mitigation strategy */
  mitigation: string;
  /** Priority based on risk score */
  priority: MitigationPriority;
  /** Which component(s) are involved */
  affectedComponents: string[];
}

export interface ArchitectureDocument {
  /** System name */
  systemName: string;
  /** Document version */
  version: string;
  /** When the document was generated */
  generatedAt: string;
  /** High-level overview */
  overview: string;
  /** Component registry */
  components: SystemComponent[];
  /** Failure mode analysis */
  failureModes: FailureMode[];
  /** Data flow description */
  dataFlow: string[];
  /** Deployment topology */
  topology: DeploymentTopology;
  /** Guardrails and safety measures */
  guardrails: string[];
  /** Monitoring and observability */
  observability: string[];
  /** Rollback strategy summary */
  rollbackStrategy: string;
}

export interface DeploymentTopology {
  /** Number of environments */
  environments: number;
  /** Environment names in promotion order */
  environmentNames: string[];
  /** Deployment strategy */
  strategy: "blue_green" | "canary" | "rolling" | "recreate";
  /** Whether feature flags are used */
  usesFeatureFlags: boolean;
  /** Whether model pins are enforced */
  usesModelPins: boolean;
  /** Region or location */
  region: string;
}

// ─── ArchitectureDocumentBuilder ─────────────��───────────────────────

export class ArchitectureDocumentBuilder {
  private doc: ArchitectureDocument;

  constructor(systemName: string, version: string) {
    this.doc = {
      systemName,
      version,
      generatedAt: new Date().toISOString(),
      overview: "",
      components: [],
      failureModes: [],
      dataFlow: [],
      topology: {
        environments: 1,
        environmentNames: ["production"],
        strategy: "rolling",
        usesFeatureFlags: false,
        usesModelPins: false,
        region: "auto",
      },
      guardrails: [],
      observability: [],
      rollbackStrategy: "",
    };
  }

  setOverview(overview: string): this {
    this.doc.overview = overview;
    return this;
  }

  addComponent(component: SystemComponent): this {
    // Check for duplicate names
    if (this.doc.components.some((c) => c.name === component.name)) {
      throw new Error(`Component "${component.name}" already exists`);
    }
    this.doc.components.push(component);
    return this;
  }

  addFailureMode(mode: Omit<FailureMode, "riskScore" | "priority">): this {
    const riskScore = Math.round(mode.likelihood * mode.impact * 100) / 100;
    const priority = computePriority(riskScore);
    this.doc.failureModes.push({ ...mode, riskScore, priority });
    return this;
  }

  addDataFlowStep(step: string): this {
    this.doc.dataFlow.push(step);
    return this;
  }

  setTopology(topology: Partial<DeploymentTopology>): this {
    this.doc.topology = { ...this.doc.topology, ...topology };
    return this;
  }

  addGuardrail(guardrail: string): this {
    this.doc.guardrails.push(guardrail);
    return this;
  }

  addObservabilityItem(item: string): this {
    this.doc.observability.push(item);
    return this;
  }

  setRollbackStrategy(strategy: string): this {
    this.doc.rollbackStrategy = strategy;
    return this;
  }

  /** Validate the document for completeness */
  validate(): string[] {
    const warnings: string[] = [];

    if (!this.doc.overview) warnings.push("Missing system overview");
    if (this.doc.components.length === 0) warnings.push("No components defined");
    if (this.doc.failureModes.length === 0) warnings.push("No failure modes defined");
    if (this.doc.dataFlow.length === 0) warnings.push("No data flow defined");
    if (!this.doc.rollbackStrategy) warnings.push("Missing rollback strategy");
    if (this.doc.guardrails.length === 0) warnings.push("No guardrails defined");
    if (this.doc.observability.length === 0) warnings.push("No observability defined");

    // Check for orphaned components (dependencies that don't exist)
    const componentNames = new Set(this.doc.components.map((c) => c.name));
    for (const comp of this.doc.components) {
      for (const dep of comp.dependsOn) {
        if (!componentNames.has(dep)) {
          warnings.push(`Component "${comp.name}" depends on "${dep}" which is not defined`);
        }
      }
    }

    // Check for SPOFs
    const spofs = this.doc.components.filter((c) => c.isSPOF);
    if (spofs.length > 0) {
      warnings.push(`Single points of failure: ${spofs.map((c) => c.name).join(", ")}`);
    }

    return warnings;
  }

  /** Generate the final ArchitectureDocument */
  build(): ArchitectureDocument {
    return { ...this.doc };
  }

  /** Serialize to JSON */
  toJSON(): string {
    return JSON.stringify(this.doc, null, 2);
  }
}

// ─── Failure mode analysis ───────────────────────────────────────────

export class FailureModeAnalyzer {
  /** Compute risk score from likelihood and impact */
  static computeRiskScore(likelihood: number, impact: number): number {
    return Math.round(likelihood * impact * 100) / 100;
  }

  /** Prioritize failure modes — sort by risk score descending */
  static prioritize(failureModes: FailureMode[]): FailureMode[] {
    return [...failureModes].sort((a, b) => b.riskScore - a.riskScore);
  }

  /** Group failure modes by category with aggregated stats */
  static groupByCategory(
    failureModes: FailureMode[],
  ): Map<FailureModeCategory, { modes: FailureMode[]; avgRisk: number }> {
    const grouped = new Map<FailureModeCategory, FailureMode[]>();
    for (const mode of failureModes) {
      const list = grouped.get(mode.category) ?? [];
      list.push(mode);
      grouped.set(mode.category, list);
    }

    const result = new Map<
      FailureModeCategory,
      { modes: FailureMode[]; avgRisk: number }
    >();
    for (const [category, modes] of grouped) {
      const avgRisk =
        modes.reduce((sum, m) => sum + m.riskScore, 0) / modes.length;
      result.set(category, { modes, avgRisk: Math.round(avgRisk * 100) / 100 });
    }
    return result;
  }

  /** Generate a plain-text summary of a failure mode table */
  static formatTable(failureModes: FailureMode[]): string {
    const sorted = this.prioritize(failureModes);
    const rows = sorted.map(
      (m) =>
        `| ${m.id.padEnd(8)} | ${m.description.padEnd(40)} | ${m.category.padEnd(14)} | ${(m.likelihood * 100).toFixed(0).padStart(3)}% | ${(m.impact * 100).toFixed(0).padStart(3)}% | ${m.riskScore.toFixed(2).padStart(5)} | ${m.priority.padEnd(14)} |`,
    );

    return [
      `# Failure Mode Analysis — ${sorted.length} modes`,
      "",
      "| ID        | Description                                | Category        | Likelihood | Impact | Risk   | Priority       |",
      "|-----------|--------------------------------------------|-----------------|------------|--------|--------|----------------|",
      ...rows,
      "",
      `**Highest risk:** ${sorted[0]?.description ?? "N/A"} (${sorted[0]?.riskScore ?? 0})`,
      `**Total failure modes:** ${sorted.length}`,
    ].join("\n");
  }
}

// ─── Pre-built templates ─────────────────────────────────────────────

/** Generate a default architecture for a typical AI system spanning all 5 modules */
export function createDefaultArchitecture(
  systemName: string,
  version: string,
): ArchitectureDocument {
  const builder = new ArchitectureDocumentBuilder(systemName, version);

  builder.setOverview(
    `A production AI system integrating LLM API orchestration, RAG pipelines, ` +
    `bounded agents, MCP tool servers, evaluation/CI, and production hardening ` +
    `guardrails. This system routes user queries through prompt guardrails, ` +
    `retrieves relevant context from a vector store, delegates to specialized agents, ` +
    `and monitors all interactions for safety, quality, and performance.`,
  );

  // Components (one per module + infrastructure)
  builder.addComponent({
    name: "llm-gateway",
    type: "llm_gateway",
    purpose: "Unified LLM API routing with fallback, retry, and rate limiting",
    inputs: "User prompt + system instructions",
    outputs: "Model response (text/JSON)",
    dependsOn: ["cache-layer", "guardrails"],
    isSPOF: true,
    scaling: "Horizontal with connection pooling; one per region",
  });

  builder.addComponent({
    name: "rag-pipeline",
    type: "rag_pipeline",
    purpose: "Ingest, chunk, embed, and retrieve documents for grounding",
    inputs: "User query, document corpus",
    outputs: "Relevant context chunks",
    dependsOn: ["cache-layer"],
    isSPOF: false,
    scaling: "Embedding batch processing; index sharded by namespace",
  });

  builder.addComponent({
    name: "agent-orchestrator",
    type: "agent_orchestrator",
    purpose: "Coordinate multi-step reasoning and tool calling across agents",
    inputs: "User intent + context",
    outputs: "Completed task or sub-task delegation",
    dependsOn: ["llm-gateway", "rag-pipeline", "mcp-server"],
    isSPOF: true,
    scaling: "Stateful per-session; sessions distributed by consistent hashing",
  });

  builder.addComponent({
    name: "mcp-server",
    type: "mcp_server",
    purpose: "Model Context Protocol server exposing external tools and APIs",
    inputs: "Tool call requests from agent",
    outputs: "Tool execution results",
    dependsOn: [],
    isSPOF: false,
    scaling: "Stateless; scale-to-zero with connection warmup",
  });

  builder.addComponent({
    name: "eval-harness",
    type: "eval_harness",
    purpose: "CI-integrated evaluation of accuracy, safety, and latency",
    inputs: "Test cases, model responses, reference answers",
    outputs: "Score reports, regression alerts",
    dependsOn: ["llm-gateway"],
    isSPOF: false,
    scaling: "Batch execution; no real-time constraint",
  });

  builder.addComponent({
    name: "guardrails",
    type: "guardrails",
    purpose: "Prompt injection detection, PII sanitization, content filtering",
    inputs: "User input and model output",
    outputs: "Sanitized/safe versions or block signals",
    dependsOn: [],
    isSPOF: false,
    scaling: "Hot-path; in-memory pattern matching — sub-millisecond",
  });

  builder.addComponent({
    name: "cache-layer",
    type: "cache_layer",
    purpose: "Semantic cache for LLM responses and embeddings",
    inputs: "Query embedding, response",
    outputs: "Cached result or miss signal",
    dependsOn: [],
    isSPOF: false,
    scaling: "Distributed cache (Redis/Memcached); TTL-based eviction",
  });

  // Failure modes
  builder.addFailureMode({
    id: "FM-001",
    description: "Prompt injection bypasses guardrails",
    category: "safety",
    likelihood: 0.6,
    impact: 0.9,
    userImpact: "Model executes harmful or unauthorized instructions",
    mitigation: "Layered guardrails with regex + classifier; output verification",
    affectedComponents: ["guardrails", "llm-gateway"],
  });

  builder.addFailureMode({
    id: "FM-002",
    description: "RAG returns irrelevant or harmful context",
    category: "accuracy",
    likelihood: 0.4,
    impact: 0.7,
    userImpact: "Answers use wrong or low-quality information",
    mitigation: "Chunk quality filtering; relevance threshold; multi-stage retrieval",
    affectedComponents: ["rag-pipeline"],
  });

  builder.addFailureMode({
    id: "FM-003",
    description: "Agent enters infinite loop or exceeds token budget",
    category: "reliability",
    likelihood: 0.5,
    impact: 0.6,
    userImpact: "Delayed responses or hard failures on long tasks",
    mitigation: "Max step limits, timeout enforcement, circuit breaker",
    affectedComponents: ["agent-orchestrator"],
  });

  builder.addFailureMode({
    id: "FM-004",
    description: "Model provider API outage or degradation",
    category: "latency",
    likelihood: 0.3,
    impact: 0.8,
    userImpact: "System unavailable or slow responses",
    mitigation: "Multi-provider fallback; local small-model backup; graceful degradation",
    affectedComponents: ["llm-gateway"],
  });

  builder.addFailureMode({
    id: "FM-005",
    description: "Breaking change in deployed model version",
    category: "reliability",
    likelihood: 0.25,
    impact: 0.7,
    userImpact: "Unexpected behavioral changes or output quality drop",
    mitigation: "Model pinning; CI evaluation gates; canary deployment",
    affectedComponents: ["llm-gateway", "eval-harness"],
  });

  builder.addFailureMode({
    id: "FM-006",
    description: "Cost explosion from runaway agent tokens",
    category: "cost",
    likelihood: 0.35,
    impact: 0.6,
    userImpact: "Direct financial impact; possible billing surprise",
    mitigation: "Per-session token budgets; usage alerts; spend caps",
    affectedComponents: ["agent-orchestrator", "llm-gateway"],
  });

  builder.addFailureMode({
    id: "FM-007",
    description: "Model response data leakage (PII, secrets)",
    category: "security",
    likelihood: 0.2,
    impact: 0.95,
    userImpact: "Sensitive information exposed in model outputs",
    mitigation: "Output sanitization; PII scanning; differential privacy for training",
    affectedComponents: ["guardrails", "llm-gateway"],
  });

  // Data flow
  builder.addDataFlowStep("User sends query → load balancer");
  builder.addDataFlowStep("Guardrails inspect input for injections, PII, jailbreaks");
  builder.addDataFlowStep("Cache layer checked for semantic match (embedding similarity)");
  builder.addDataFlowStep("RAG pipeline retrieves relevant context from vector store");
  builder.addDataFlowStep("Agent orchestrator builds plan: decompose, route, execute");
  builder.addDataFlowStep("LLM gateway calls selected provider with prompt + context");
  builder.addDataFlowStep("MCP servers execute any tool calls in the plan");
  builder.addDataFlowStep("Output guardrails check response for safety compliance");
  builder.addDataFlowStep("Response returned to user; eval harness logs interaction");

  builder.setTopology({
    environments: 3,
    environmentNames: ["development", "staging", "production"],
    strategy: "blue_green",
    usesFeatureFlags: true,
    usesModelPins: true,
    region: "us-east-1",
  });

  builder.addGuardrail("Input scanning: regex + classifier-based prompt injection detection");
  builder.addGuardrail("Output sanitization: scrub emails, API keys, SSNs before returning");
  builder.addGuardrail("Rate limiting: per-user, per-IP, per-endpoint token bucket");
  builder.addGuardrail("Response validation: schema check for structured outputs");
  builder.addGuardrail("Content filter: block profanity, hate speech, self-harm content");

  builder.addObservabilityItem("Request tracing with OpenTelemetry (trace IDs per user session)");
  builder.addObservabilityItem("LLM call metrics: latency, tokens, cost, error rate per provider");
  builder.addObservabilityItem("Eval dashboard: accuracy, safety, latency regression tracking");
  builder.addObservabilityItem("Alerting: PagerDuty for p90 latency > 5s or error rate > 1%");
  builder.addObservabilityItem("Audit log: full request/response pairs with redacted PII");

  builder.setRollbackStrategy(
    "Blue-green deployments with automated rollback on eval score drop > 5%. " +
    "Model pins prevent unintended model version drift. Config snapshots pruned to " +
    "50 entries; rollback restores config, model pins, and feature flags atomically.",
  );

  return builder.build();
}

// ─── Helpers ─────────────────────────────────────────────────────────

function computePriority(riskScore: number): MitigationPriority {
  if (riskScore >= 0.7) return "p0_critical";
  if (riskScore >= 0.4) return "p1_high";
  if (riskScore >= 0.2) return "p2_medium";
  return "p3_low";
}