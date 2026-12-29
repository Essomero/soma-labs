/**
 * executor.ts — Proposal vs Execution Separation
 *
 * The ToolExecutor enforces a three-stage pipeline that cleanly separates
 * what an agent *wants* to do (propose) from what it actually *may* do
 * (execute).  Each stage can reject or fail independently:
 *
 *   validate  →  approve  →  execute
 *
 * This separation is what makes agentic loops auditable, safe, and
 * human-supervisable.  Without it, an agent that proposes "delete /etc"
 * would reach the filesystem before anyone could stop it.
 */

import { ApprovalGate } from "./approval.ts";
import { ToolError } from "./errors.ts";

// ─── Tool Proposal ───────────────────────────────────────────────────────────

/** A proposed tool invocation */
export interface ToolProposal {
  /** Tool identifier, e.g. "read_file", "search_db", "send_email" */
  tool: string;
  /** Arguments for the tool */
  args: Record<string, unknown>;
  /** Human-readable justification from the agent */
  justification: string;
}

/** The result of a tool execution */
export interface ToolResult {
  success: boolean;
  data: unknown;
  meta?: {
    durationMs?: number;
    tool?: string;
  };
}

/** Validation outcome */
export interface ValidationResult {
  valid: boolean;
  reason?: string;
}

/** The three stages of tool execution */
export enum ExecutorStage {
  Validate = "validate",
  Approve = "approve",
  Execute = "execute",
}

// ─── Validator ───────────────────────────────────────────────────────────────

/** A validator checks a proposal for correctness and safety */
export interface ToolValidator {
  name: string;
  validate(proposal: ToolProposal): ValidationResult;
}

/**
 * A built-in validator that enforces a blocklist of dangerous tool names.
 */
export class SafetyValidator implements ToolValidator {
  name = "safety-validator";
  private blocklist: Set<string>;

  constructor(blocklist: string[] = ["delete_file", "rm_rf", "exec_shell", "drop_database"]) {
    this.blocklist = new Set(blocklist);
  }

  validate(proposal: ToolProposal): ValidationResult {
    if (this.blocklist.has(proposal.tool)) {
      return {
        valid: false,
        reason: `Tool "${proposal.tool}" is blocklisted by safety validator`,
      };
    }
    return { valid: true };
  }
}

/**
 * A built-in validator that checks argument types against a schema.
 */
export class SchemaValidator implements ToolValidator {
  name = "schema-validator";
  private schemas: Map<string, Record<string, string>>;

  constructor(schemas: Record<string, Record<string, string>> = {}) {
    this.schemas = new Map(Object.entries(schemas));
  }

  validate(proposal: ToolProposal): ValidationResult {
    const schema = this.schemas.get(proposal.tool);
    if (!schema) return { valid: true }; // no schema = unconstrained

    for (const [key, expectedType] of Object.entries(schema)) {
      const value = proposal.args[key];
      if (value === undefined) {
        return {
          valid: false,
          reason: `Missing required argument "${key}" (expected ${expectedType})`,
        };
      }
      const actualType = typeof value;
      if (actualType !== expectedType) {
        return {
          valid: false,
          reason: `Argument "${key}" expected ${expectedType}, got ${actualType}`,
        };
      }
    }
    return { valid: true };
  }
}

// ─── Tool Executor ───────────────────────────────────────────────────────────

/**
 * A three-stage tool executor that separates proposal from execution.
 *
 * Pipeline:
 *   1. validate — runs every registered validator against the proposal
 *   2. approve  — asks the approval gate for permission to execute
 *   3. execute  — actually runs the tool
 */
export class ToolExecutor {
  private validators: ToolValidator[] = [];
  private approvalGate: ApprovalGate;

  constructor(approvalGate?: ApprovalGate) {
    this.approvalGate = approvalGate ?? {
      name: "auto-approve",
      requiresApproval: () => false,
      approve: async () => true,
      reset: () => {},
    };
  }

  /** Register a validator that runs before approval */
  addValidator(validator: ToolValidator): void {
    this.validators.push(validator);
  }

  /** Run the full validate → approve → execute pipeline */
  async execute(proposal: ToolProposal): Promise<ToolResult> {
    // Stage 1: Validate
    const validation = this.runValidation(proposal);
    if (!validation.valid) {
      throw new ToolError({
        code: "VALIDATION_FAILED",
        message: validation.reason!,
        severity: "error",
        recoverable: false,
      });
    }

    // Stage 2: Approve
    if (this.approvalGate.requiresApproval(proposal)) {
      const approved = await this.approvalGate.approve(proposal);
      if (!approved) {
        throw new ToolError({
          code: "APPROVAL_DENIED",
          message: `Proposal for tool "${proposal.tool}" was denied by approval gate`,
          severity: "error",
          recoverable: false,
        });
      }
    }

    // Stage 3: Execute
    return this.runTool(proposal);
  }

  /**
   * Run only the validation stage (for pre-flight checking).
   * Returns a flat array of results, one per validator.
   */
  validate(proposal: ToolProposal): ValidationResult[] {
    return this.validators.map((v) => v.validate(proposal));
  }

  /**
   * Validate AND approve without executing (for dry-run / preview).
   */
  async preflight(proposal: ToolProposal): Promise<{
    validation: ValidationResult[];
    approved: boolean;
  }> {
    const validation = this.validate(proposal);
    const allValid = validation.every((v) => v.valid);

    if (!allValid) {
      return { validation, approved: false };
    }

    if (this.approvalGate.requiresApproval(proposal)) {
      const approved = await this.approvalGate.approve(proposal);
      return { validation, approved };
    }

    return { validation, approved: true };
  }

  // ── Internal ─────────────────────────────────────────────────────────────

  private runValidation(proposal: ToolProposal): ValidationResult {
    for (const validator of this.validators) {
      const result = validator.validate(proposal);
      if (!result.valid) return result;
    }
    return { valid: true };
  }

  private async runTool(proposal: ToolProposal): Promise<ToolResult> {
    const start = performance.now();
    try {
      // In production this would dispatch to a real tool.
      // Here we simulate with a placeholder.
      const data = `[${proposal.tool}] executed with: ${JSON.stringify(proposal.args)}`;
      const durationMs = Math.round(performance.now() - start);
      return {
        success: true,
        data,
        meta: { durationMs, tool: proposal.tool },
      };
    } catch (err) {
      const durationMs = Math.round(performance.now() - start);
      throw new ToolError({
        code: "EXECUTION_FAILED",
        message: err instanceof Error ? err.message : String(err),
        severity: "error",
        recoverable: false,
        meta: { durationMs, tool: proposal.tool },
      });
    }
  }
}