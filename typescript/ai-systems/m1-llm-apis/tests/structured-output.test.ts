import { test } from "node:test";
import assert from "node:assert/strict";
import {
  parseAndValidate,
  summarySchema,
  summaryBusinessRules,
  type JsonSchema,
} from "../src/structured-output.ts";

test("parseAndValidate: valid JSON matching schema passes", () => {
  const input = JSON.stringify({
    title: "AI Systems",
    key_points: ["LLMs need structured output", "Validation prevents garbage"],
    confidence: 0.85,
    category: "technical",
  });

  const result = parseAndValidate(input, summarySchema, summaryBusinessRules);
  assert.equal(result.valid, true);
  assert.equal(result.errors.length, 0);
  assert.equal(result.businessErrors.length, 0);
});

test("parseAndValidate: invalid JSON returns errors", () => {
  const result = parseAndValidate("not json at all", summarySchema);
  assert.equal(result.valid, false);
  assert.ok(result.errors[0].startsWith("Invalid JSON"));
});

test("parseAndValidate: best-effort extraction from surrounding text", () => {
  const input = 'Here is the result:\n{"title": "Extracted", "key_points": ["Works"], "confidence": 0.5}\n\nHope that helps.';
  const result = parseAndValidate(input, summarySchema);
  assert.equal(result.value.title, "Extracted");
});

test("parseAndValidate: missing required property", () => {
  const input = JSON.stringify({
    title: "No keys",
    confidence: 0.9,
  });

  const result = parseAndValidate(input, summarySchema);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some((e) => e.includes("key_points")));
});

test("parseAndValidate: type mismatch", () => {
  const input = JSON.stringify({
    title: "Bad type",
    key_points: "should be an array",
    confidence: 0.5,
  });

  const result = parseAndValidate(input, summarySchema);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some((e) => e.includes("expected array")));
});

test("parseAndValidate: enum validation", () => {
  const input = JSON.stringify({
    title: "Bad category",
    key_points: ["Point one"],
    confidence: 0.5,
    category: "scientific",
  });

  const result = parseAndValidate(input, summarySchema);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some((e) => e.includes("must be one of")));
});

test("parseAndValidate: numeric bounds", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      score: { type: "number", minimum: 0, maximum: 100 },
    },
    required: ["score"],
  };

  const tooHigh = parseAndValidate('{"score": 150}', schema);
  assert.equal(tooHigh.valid, false);
  assert.ok(tooHigh.errors.some((e) => e.includes("maximum")));

  const justRight = parseAndValidate('{"score": 50}', schema);
  assert.equal(justRight.valid, true);
});

test("parseAndValidate: string length constraints", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      name: { type: "string", minLength: 2, maxLength: 10 },
    },
    required: ["name"],
  };

  const tooShort = parseAndValidate('{"name": "A"}', schema);
  assert.equal(tooShort.valid, false);

  const tooLong = parseAndValidate('{"name": "ABCDEFGHIJKLMNOP"}', schema);
  assert.equal(tooLong.valid, false);

  const ok = parseAndValidate('{"name": "Alice"}', schema);
  assert.equal(ok.valid, true);
});

test("parseAndValidate: string pattern", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      email: { type: "string", pattern: "^[\\w.-]+@[\\w.-]+\\.\\w+$" },
    },
    required: ["email"],
  };

  const bad = parseAndValidate('{"email": "not-an-email"}', schema);
  assert.equal(bad.valid, false);

  const good = parseAndValidate('{"email": "user@example.com"}', schema);
  assert.equal(good.valid, true);
});

test("parseAndValidate: integer type check", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      count: { type: "integer" },
    },
    required: ["count"],
  };

  const float = parseAndValidate('{"count": 3.5}', schema);
  assert.equal(float.valid, false);

  const integer = parseAndValidate('{"count": 3}', schema);
  assert.equal(integer.valid, true);
});

test("parseAndValidate: array with item schema", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      items: {
        type: "array",
        items: { type: "string", minLength: 1 },
      },
    },
    required: ["items"],
  };

  const bad = parseAndValidate('{"items": [1, 2, 3]}', schema);
  assert.equal(bad.valid, false);

  const good = parseAndValidate('{"items": ["a", "b"]}', schema);
  assert.equal(good.valid, true);
});

test("parseAndValidate: business rules fire", () => {
  const input = JSON.stringify({
    title: "lowercase title",
    key_points: ["Valid point"],
    confidence: 0.5,
  });

  const result = parseAndValidate(input, summarySchema, summaryBusinessRules);
  // Title case rule should fire
  assert.ok(result.businessErrors.length > 0);
  assert.ok(result.businessErrors.some((e) => e.includes("title-case")));
  // Category is optional so no error for missing it
});

test("parseAndValidate: enum on strings works", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      color: { type: "string", enum: ["red", "green", "blue"] },
    },
    required: ["color"],
  };

  const bad = parseAndValidate('{"color": "yellow"}', schema);
  assert.equal(bad.valid, false);

  const good = parseAndValidate('{"color": "blue"}', schema);
  assert.equal(good.valid, true);
});

test("parseAndValidate: null value handling", () => {
  const schema: JsonSchema = {
    type: "object",
    properties: {
      name: { type: "string" },
    },
    required: ["name"],
  };

  const result = parseAndValidate('{"name": null}', schema);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some((e) => e.includes("expected string")));
});