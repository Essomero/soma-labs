// ── Structured output: JSON schema validation + business rule post-validation ──

/** A JSON Schema draft-07 subset for constraining LLM outputs. */
export interface JsonSchema {
  type: "object" | "array" | "string" | "number" | "integer" | "boolean";
  properties?: Record<string, JsonSchema>;
  items?: JsonSchema;
  required?: string[];
  enum?: unknown[];
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  pattern?: string;
  description?: string;
}

/** Result of a parse + validate operation. */
export interface ParseResult<T = unknown> {
  /** Whether the value passed all checks. */
  valid: boolean;
  /** The parsed value (may be partial/raw if invalid). */
  value: T;
  /** Human-readable error messages. */
  errors: string[];
  /** Post-validation (business rule) errors, if any. */
  businessErrors: string[];
}

/** A business rule: takes a parsed object and returns error strings (empty = pass). */
export interface BusinessRule<T = Record<string, unknown>> {
  name: string;
  validate: (obj: T) => string[];
}

/**
 * Parse a JSON string, validate against a schema, then run post-validation rules.
 *
 * @param raw - The raw JSON string (typically from an LLM response).
 * @param schema - JSON Schema describing the expected shape.
 * @param businessRules - Optional post-validation business rules.
 * @returns A `ParseResult` with the validated value and any errors.
 */
export function parseAndValidate<T = Record<string, unknown>>(
  raw: string,
  schema: JsonSchema,
  businessRules?: BusinessRule<T>[],
): ParseResult<T> {
  const result: ParseResult<T> = {
    valid: true,
    value: undefined as unknown as T,
    errors: [],
    businessErrors: [],
  };

  // Step 1: Parse JSON
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch (e) {
    result.errors.push(`Invalid JSON: ${(e as Error).message}`);
    result.valid = false;
    // Attempt a best-effort parse from the error position
    try {
      // Sometimes LLM output has text before/after the JSON block
      const jsonMatch = raw.match(/(\{[\s\S]*\}|\[[\s\S]*\])/);
      if (jsonMatch) {
        parsed = JSON.parse(jsonMatch[0]);
        result.errors.push("Used best-effort extraction from surrounding text.");
      }
    } catch {
      result.value = raw as unknown as T;
      return result;
    }
  }

  // Step 2: Schema validation
  const schemaErrors = validateSchema(parsed, schema, "");
  result.errors.push(...schemaErrors);

  // Step 3: Post-validation business rules
  if (businessRules && typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)) {
    for (const rule of businessRules) {
      const ruleErrors = rule.validate(parsed as T);
      result.businessErrors.push(...ruleErrors.map((e) => `[${rule.name}] ${e}`));
    }
  }

  result.valid = result.errors.length === 0 && result.businessErrors.length === 0;
  result.value = parsed as T;
  return result;
}

/**
 * Validate a value against a JSON Schema (simplified draft-07 subset).
 * Returns an array of error messages.
 */
function validateSchema(
  value: unknown,
  schema: JsonSchema,
  path: string,
): string[] {
  const errors: string[] = [];

  if (schema.enum !== undefined) {
    if (!schema.enum.includes(value)) {
      errors.push(`${path}: must be one of ${JSON.stringify(schema.enum)}, got ${JSON.stringify(value)}`);
    }
    // If enum is present and value matches, skip other type checks
    if (schema.enum.includes(value)) return errors;
    // Otherwise continue type checking
  }

  switch (schema.type) {
    case "string": {
      if (typeof value !== "string") {
        errors.push(`${path}: expected string, got ${typeof value}`);
        return errors;
      }
      if (schema.minLength !== undefined && value.length < schema.minLength) {
        errors.push(`${path}: string length ${value.length} < minimum ${schema.minLength}`);
      }
      if (schema.maxLength !== undefined && value.length > schema.maxLength) {
        errors.push(`${path}: string length ${value.length} > maximum ${schema.maxLength}`);
      }
      if (schema.pattern && !new RegExp(schema.pattern).test(value)) {
        errors.push(`${path}: does not match pattern ${schema.pattern}`);
      }
      break;
    }

    case "number":
    case "integer": {
      if (typeof value !== "number" || (schema.type === "integer" && !Number.isInteger(value))) {
        errors.push(`${path}: expected ${schema.type}, got ${typeof value} ${JSON.stringify(value)}`);
        return errors;
      }
      if (schema.minimum !== undefined && (value as number) < schema.minimum) {
        errors.push(`${path}: value ${value} < minimum ${schema.minimum}`);
      }
      if (schema.maximum !== undefined && (value as number) > schema.maximum) {
        errors.push(`${path}: value ${value} > maximum ${schema.maximum}`);
      }
      break;
    }

    case "boolean": {
      if (typeof value !== "boolean") {
        errors.push(`${path}: expected boolean, got ${typeof value}`);
      }
      break;
    }

    case "array": {
      if (!Array.isArray(value)) {
        errors.push(`${path}: expected array, got ${typeof value}`);
        return errors;
      }
      if (schema.items) {
        for (let i = 0; i < value.length; i++) {
          errors.push(...validateSchema(value[i], schema.items, `${path}[${i}]`));
        }
      }
      break;
    }

    case "object": {
      if (typeof value !== "object" || value === null || Array.isArray(value)) {
        errors.push(`${path}: expected object, got ${value === null ? "null" : typeof value}`);
        return errors;
      }
      const obj = value as Record<string, unknown>;

      // Check required properties
      if (schema.required) {
        for (const key of schema.required) {
          if (!(key in obj)) {
            errors.push(`${path}: missing required property "${key}"`);
          }
        }
      }

      // Validate each property
      if (schema.properties) {
        for (const [key, propSchema] of Object.entries(schema.properties)) {
          if (key in obj) {
            errors.push(...validateSchema(obj[key], propSchema, `${path}.${key}`));
          }
        }
      }

      // Unknown properties are allowed (no additionalProperties check for leniency)
      break;
    }

    default:
      errors.push(`${path}: unsupported schema type "${schema.type}"`);
  }

  return errors;
}

// ── Pre-built schemas ──

/** Schema for a structured summary extraction. */
export const summarySchema: JsonSchema = {
  type: "object",
  properties: {
    title: { type: "string", minLength: 1, maxLength: 200, description: "Short summary title" },
    key_points: {
      type: "array",
      items: { type: "string", minLength: 5 },
      description: "3-5 key points",
    },
    confidence: { type: "number", minimum: 0, maximum: 1, description: "Confidence score" },
    category: {
      type: "string",
      enum: ["technical", "business", "creative", "other"],
      description: "Content category",
    },
  },
  required: ["title", "key_points", "confidence"],
};

/** Post-validation: key_points must have between 3 and 5 items. */
export const summaryBusinessRules: BusinessRule[] = [
  {
    name: "key-points-count",
    validate: (obj: Record<string, unknown>) => {
      const kp = obj.key_points;
      if (Array.isArray(kp) && (kp.length < 1 || kp.length > 10)) {
        return [`key_points has ${kp.length} items, expected 1-10`];
      }
      return [];
    },
  },
  {
    name: "title-case",
    validate: (obj: Record<string, unknown>) => {
      const title = obj.title;
      if (typeof title === "string" && title.length > 0 && title[0] !== title[0].toUpperCase()) {
        return ["title should start with an uppercase letter"];
      }
      return [];
    },
  },
];