/**
 * approval.ts — Human-in-the-Loop Approval Gates
 *
 * Approval gates sit between an agent's *proposal* and its *execution*.
 * They answer the question: "Should we let the agent do this thing?"
 *
 * Three implementations:
 *   - PolicyGate       – automatic approve/reject based on rules
 *   - ConsoleApprovalGate – interactive human approval via stdin
 *   - ThresholdGate    – approve if a confidence/risk score is below a threshold
 */

import readline from "node:readline";

// ─── Approval Gate Interface ────────────────────────────────────────────────

/** The subject of an approval decision — typically a tool proposal or action */
export type ApprovalSubject = unknown;

/** Result of an approval decision */
export interface ApprovalResult {
  approved: boolean;
  reason?: string;
  reviewer?: string;
}

/**
 * An ApprovalGate decides whether a proposed action should proceed.
 *
 * The gate can be automatic (policy-based), interactive (human), or
 * a hybrid that delegates to different strategies based on the proposal.
 */
export interface ApprovalGate {
  /** Human-readable name of this gate */
  name: string;
  /**
   * Whether this particular proposal requires approval.
   * Gates that auto-approve low-risk actions can return false for them.
   */
  requiresApproval(subject: ApprovalSubject): boolean;
  /** Make the approval decision for this proposal */
  approve(subject: ApprovalSubject): Promise<boolean>;
  /** Reset any transient state (e.g. interactive session) */
  reset(): void;
}

// ─── Approval Policy ─────────────────────────────────────────────────────────

/** A single policy rule */
export interface ApprovalRule {
  /** Tool name pattern (simple glob-style: "*" matches all) */
  toolPattern: string;
  /** Action to take */
  action: "approve" | "reject" | "escalate";
  /** Reason documented for this rule */
  reason: string;
}

/**
 * PolicyGate — automatic approval/rejection based on a set of rules.
 *
 * Rules are evaluated in order; the first match wins.
 * If no rule matches, the gate uses its default action.
 */
export class PolicyGate implements ApprovalGate {
  name = "policy-gate";
  private rules: ApprovalRule[];
  private defaultAction: "approve" | "reject";

  constructor(rules: ApprovalRule[] = [], defaultAction: "approve" | "reject" = "approve") {
    this.rules = rules;
    this.defaultAction = defaultAction;
  }

  requiresApproval(subject: ApprovalSubject): boolean {
    // If a rule matches, the gate has a decision to make.
    // "approve" rules auto-approve; "reject" and "escalate" need the
    // approve() method to be called so the action is blocked.
    const rule = this.matchRule(subject);
    if (!rule) return this.defaultAction !== "approve";
    return rule.action !== "approve";
  }

  async approve(subject: ApprovalSubject): Promise<boolean> {
    const rule = this.matchRule(subject);
    if (!rule) return this.defaultAction === "approve";

    switch (rule.action) {
      case "approve":
        return true;
      case "reject":
        return false;
      case "escalate":
        // Escalate means "I cannot decide" — the caller should chain
        // to a human gate. Return false so execution is blocked.
        return false;
    }
  }

  reset(): void {
    // PolicyGate has no transient state
  }

  /** Add a rule to the policy (appended to the list) */
  addRule(rule: ApprovalRule): void {
    this.rules.push(rule);
  }

  private matchRule(subject: ApprovalSubject): ApprovalRule | null {
    const toolName = this.extractToolName(subject);
    if (!toolName) return null;

    for (const rule of this.rules) {
      if (this.matchPattern(rule.toolPattern, toolName)) {
        return rule;
      }
    }
    return null;
  }

  private extractToolName(subject: ApprovalSubject): string | null {
    if (typeof subject === "string") return subject;
    if (subject && typeof subject === "object") {
      const s = subject as Record<string, unknown>;
      if (typeof s.tool === "string") return s.tool;
      if (typeof s.toolName === "string") return s.toolName;
      if (typeof s.name === "string") return s.name;
    }
    return null;
  }

  /** Simple glob match: supports "*" and "?" wildcards */
  private matchPattern(pattern: string, value: string): boolean {
    if (pattern === "*") return true;
    if (pattern === value) return true;

    // Convert simple glob to regex
    const regexStr = pattern
      .replace(/[.+^${}()|[\]\\]/g, "\\$&")
      .replace(/\*/g, ".*")
      .replace(/\?/g, ".");
    return new RegExp(`^${regexStr}$`).test(value);
  }
}

// ─── Console Approval Gate ───────────────────────────────────────────────────

/**
 * ConsoleApprovalGate — interactive human approval via terminal.
 *
 * When the agent proposes an action, this gate prints the proposal
 * to stdout and waits for the user to type "y" (approve) or "n" (reject).
 *
 * Designed for the lab REPL and for real systems where a human
 * supervises the agent.
 */
export class ConsoleApprovalGate implements ApprovalGate {
  name = "console-approval";
  private approveAll = false;

  requiresApproval(_subject: ApprovalSubject): boolean {
    return true;
  }

  async approve(subject: ApprovalSubject): Promise<boolean> {
    if (this.approveAll) return true;

    const proposalStr =
      typeof subject === "string"
        ? subject
        : JSON.stringify(subject, null, 2);

    const rl = readline.createInterface({
      input: process.stdin,
      output: process.stdout,
    });

    const { promise, resolve } = Promise.withResolvers<boolean>();
    const prompt = [
      "",
      "─── Approval Required ──────────────────────────────",
      proposalStr,
      "────────────────────────────────────────────────────",
      "Approve? (y)es / (n)o / (a)lways approve this session: ",
    ].join("\n");

    rl.question(prompt, (answer: string) => {
      rl.close();
      const trimmed = answer.trim().toLowerCase();
      if (trimmed === "a") {
        this.approveAll = true;
        resolve(true);
      } else if (trimmed === "y" || trimmed === "yes") {
        resolve(true);
      } else {
        resolve(false);
      }
    });

    return promise;
  }

  reset(): void {
    this.approveAll = false;
  }
}

// ─── ThresholdGate ───────────────────────────────────────────────────────────

/**
 * ThresholdGate — approve if a risk or confidence score is acceptable.
 *
 * Useful when proposals include a numeric risk estimate:
 * if risk <= threshold, auto-approve; otherwise reject or escalate.
 */
export class ThresholdGate implements ApprovalGate {
  name = "threshold-gate";
  private threshold: number;
  private scoreField: string;
  private escalateAbove: number | null;

  constructor(
    threshold: number,
    options: { scoreField?: string; escalateAbove?: number } = {},
  ) {
    this.threshold = threshold;
    this.scoreField = options.scoreField ?? "risk";
    this.escalateAbove = options.escalateAbove ?? null;
  }

  requiresApproval(subject: ApprovalSubject): boolean {
    const score = this.extractScore(subject);
    if (score === null) return true; // no score → require approval
    return score > this.threshold;
  }

  async approve(subject: ApprovalSubject): Promise<boolean> {
    const score = this.extractScore(subject);
    if (score === null) return false;

    if (this.escalateAbove !== null && score > this.escalateAbove) {
      return false; // too risky → block
    }
    return score <= this.threshold;
  }

  reset(): void {
    // No transient state
  }

  private extractScore(subject: ApprovalSubject): number | null {
    if (subject && typeof subject === "object") {
      const s = subject as Record<string, unknown>;
      const val = s[this.scoreField];
      if (typeof val === "number") return val;
    }
    return null;
  }
}