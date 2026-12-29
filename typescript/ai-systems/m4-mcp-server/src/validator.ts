/**
 * Input validation — defense against prompt injection, path traversal,
 * and malformed arguments in MCP tool calls.
 *
 * Every argument arriving from the LLM is an untrusted string. These
 * validators reject dangerous patterns *before* a tool handler sees them.
 */

// ---------------------------------------------------------------------------
// Error type
// ---------------------------------------------------------------------------

export class ValidationError extends Error {
  field: string;

  constructor(field: string, reason: string) {
    super(`${field}: ${reason}`);
    this.name = "ValidationError";
    this.field = field;
  }
}

// ---------------------------------------------------------------------------
// Patterns
// ---------------------------------------------------------------------------

/** Path components and characters that indicate traversal attacks. */
const TRAVERSAL_PATTERNS = [
  /\.\./,
  /~/, // home-directory expansion
  /[\x00-\x1f]/, // control characters including null byte
  /^\/|^[A-Za-z]:\\/i, // absolute Unix or Windows path at start
  /\\\.\./, // Windows-style backslash traversal
  /:\/\//, // URI scheme
];

/** Shell metacharacters that should never appear in tool string arguments. */
const SHELL_META = /[;&|`$(){}<>#!*?\[\]~'"]/;

/** Maximum safe path length in bytes. */
const MAX_PATH_LENGTH = 4_096;

/** Maximum command length in bytes. */
const MAX_COMMAND_LENGTH = 2_048;

/** Maximum generic string length in bytes. */
const MAX_STRING_LENGTH = 10_000;

/** Allowed characters for a simple identifier (tool name, etc.). */
const IDENTIFIER_RE = /^[a-zA-Z_][a-zA-Z0-9_]{0,63}$/;

// ---------------------------------------------------------------------------
// Validators
// ---------------------------------------------------------------------------

/**
 * Validate that `value` is a safe filesystem path.
 *
 * Rejects traversal sequences (`..`), absolute paths (unless
 * `allowAbsolute` is true), null bytes, control characters, and
 * overly long paths.
 */
export function validatePath(
  value: unknown,
  allowAbsolute = false,
): string {
  const s = requireString("path", value);
  if (s.length === 0) {
    throw new ValidationError("path", "must not be empty");
  }
  if (new TextEncoder().encode(s).length > MAX_PATH_LENGTH) {
    throw new ValidationError("path", "exceeds maximum length");
  }

  for (const pattern of TRAVERSAL_PATTERNS) {
    if (pattern.test(s)) {
      // The first pattern (\.\.) covers both Unix and Windows traversal.
      // Allow absolute paths only if explicitly permitted.
      if (pattern === TRAVERSAL_PATTERNS[4] && allowAbsolute) continue;
      throw new ValidationError("path", `rejected by pattern ${pattern}`);
    }
  }

  // Windows drive letter at start is always rejected (not a valid
  // path on the server's filesystem).
  if (/^[A-Za-z]:[\\/]/i.test(s)) {
    throw new ValidationError("path", "Windows absolute path not allowed");
  }

  return s;
}

/**
 * Validate a shell command string.
 *
 * Rejects shell metacharacters and overly long commands.
 */
export function validateCommand(value: unknown): string {
  const s = requireString("command", value);
  const trimmed = s.trim();
  if (trimmed.length === 0) {
    throw new ValidationError("command", "must not be empty");
  }
  if (new TextEncoder().encode(trimmed).length > MAX_COMMAND_LENGTH) {
    throw new ValidationError("command", "exceeds maximum length");
  }
  if (SHELL_META.test(trimmed)) {
    throw new ValidationError(
      "command",
      "contains shell metacharacters",
    );
  }
  return trimmed;
}

/**
 * Validate a generic string argument.
 *
 * Rejects empty strings (unless `allowEmpty` is true), oversized
 * strings, and non-string values.
 */
export function validateString(
  value: unknown,
  options?: { field?: string; maxLength?: number; allowEmpty?: boolean },
): string {
  const field = options?.field ?? "value";
  const maxLength = options?.maxLength ?? MAX_STRING_LENGTH;
  const s = requireString(field, value);
  if (!options?.allowEmpty && s.length === 0) {
    throw new ValidationError(field, "must not be empty");
  }
  if (new TextEncoder().encode(s).length > maxLength) {
    throw new ValidationError(field, "exceeds maximum length");
  }
  return s;
}

/**
 * Validate an integer argument with optional bounds.
 */
export function validateInteger(
  value: unknown,
  options?: { field?: string; minValue?: number; maxValue?: number },
): number {
  const field = options?.field ?? "value";
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new ValidationError(field, "must be an integer");
  }
  if (options?.minValue !== undefined && value < options.minValue) {
    throw new ValidationError(field, `must be >= ${options.minValue}`);
  }
  if (options?.maxValue !== undefined && value > options.maxValue) {
    throw new ValidationError(field, `must be <= ${options.maxValue}`);
  }
  return value;
}

/**
 * Validate a simple identifier (tool name, etc.).
 */
export function validateIdentifier(value: unknown): string {
  const s = requireString("identifier", value);
  if (s.length === 0) {
    throw new ValidationError("identifier", "must not be empty");
  }
  if (!IDENTIFIER_RE.test(s)) {
    throw new ValidationError(
      "identifier",
      "must be 1-64 alphanumeric characters starting with a letter or underscore",
    );
  }
  return s;
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

function requireString(field: string, value: unknown): string {
  if (typeof value !== "string") {
    throw new ValidationError(field, `expected string, got ${typeof value}`);
  }
  return value;
}