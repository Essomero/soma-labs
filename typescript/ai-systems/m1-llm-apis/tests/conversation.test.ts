import { test } from "node:test";
import assert from "node:assert/strict";
import { ConversationState } from "../src/conversation.ts";

test("ConversationState: addTurn and toMessages", () => {
  const conv = new ConversationState();
  conv.addTurn("user", "Hello").addTurn("assistant", "Hi there!");

  const msgs = conv.toMessages();
  assert.equal(msgs.length, 2);
  assert.equal(msgs[0].role, "user");
  assert.equal(msgs[0].content, "Hello");
  assert.equal(msgs[1].role, "assistant");
  assert.equal(msgs[1].content, "Hi there!");
});

test("ConversationState: setSystem adds system message at front", () => {
  const conv = new ConversationState();
  conv.addTurn("user", "hello");
  conv.setSystem("You are a helpful assistant.");

  const msgs = conv.toMessages();
  assert.equal(msgs.length, 2);
  assert.equal(msgs[0].role, "system");
  assert.equal(msgs[0].content, "You are a helpful assistant.");
  assert.equal(msgs[1].role, "user");
});

test("ConversationState: setSystem replaces existing system messages", () => {
  const conv = new ConversationState();
  conv.setSystem("Old system prompt.");
  conv.setSystem("New system prompt.");

  const msgs = conv.toMessages();
  assert.equal(msgs.length, 1);
  assert.equal(msgs[0].content, "New system prompt.");
});

test("ConversationState: estimateTokens returns sensible values", () => {
  const conv = new ConversationState();
  // ~4 chars per token → "hello" ≈ 1-2 tokens
  const tokens = conv.estimateTokens("hello world foo bar baz qux");
  assert.ok(tokens >= 2 && tokens <= 12, `Expected ~6 tokens, got ${tokens}`);
});

test("ConversationState: estimateTokens empty string returns 0", () => {
  const conv = new ConversationState();
  assert.equal(conv.estimateTokens(""), 0);
});

test("ConversationState: estimateTotalTokens grows with messages", () => {
  const conv = new ConversationState();
  assert.equal(conv.estimateTotalTokens(), 0);

  conv.addTurn("user", "short");
  const t1 = conv.estimateTotalTokens();
  assert.ok(t1 > 0, `Expected positive tokens, got ${t1}`);

  conv.addTurn("assistant", "a much longer response that should increase the count");
  const t2 = conv.estimateTotalTokens();
  assert.ok(t2 > t1, `Expected ${t2} > ${t1}`);
});

test("ConversationState: compact removes oldest turns when over budget", () => {
  const conv = new ConversationState({ contextWindow: 200 });
  conv.setSystem("System prompt.");

  // Add enough turns to exceed the tiny budget
  for (let i = 0; i < 20; i++) {
    conv.addTurn("user", `Turn ${i} question?`);
    conv.addTurn("assistant", `Response for turn ${i}.`);
  }

  const before = conv.turnCount;
  const removed = conv.compact();
  const after = conv.turnCount;

  assert.ok(removed > 0, "Expected some turns to be removed");
  assert.ok(after < before, "Expected conversation to shrink");
  assert.ok(after >= 1, "Should keep at least system prompt");
});

test("ConversationState: compact keeps system message when preserveSystem=true", () => {
  const conv = new ConversationState({ contextWindow: 100, preserveSystem: true });
  conv.setSystem("Keep me.");
  for (let i = 0; i < 10; i++) {
    conv.addTurn("user", "q?");
    conv.addTurn("assistant", "a.");
  }

  conv.compact();
  const msgs = conv.toMessages();
  const systemMsgs = msgs.filter((m) => m.role === "system");
  assert.equal(systemMsgs.length, 1);
  assert.equal(systemMsgs[0].content, "Keep me.");
});

test("ConversationState: compact keeps most recent turns", () => {
  const conv = new ConversationState({ contextWindow: 150 });
  conv.setSystem("sys.");
  for (let i = 0; i < 5; i++) {
    conv.addTurn("user", `q${i}`);
    conv.addTurn("assistant", `a${i}`);
  }

  conv.compact();
  const msgs = conv.toMessages();
  const lastUser = msgs.filter((m) => m.role === "user").pop();
  assert.equal(lastUser?.content, "q4");
});

test("ConversationState: toMessages returns immutable snapshot", () => {
  const conv = new ConversationState();
  conv.addTurn("user", "hello");
  const msgs = [...conv.toMessages()];
  msgs.push({ role: "assistant", content: "hi" });
  assert.equal(conv.turnCount, 1, "Internal state should be unchanged after mutating copy");
  conv.addTurn("user", "second");
  assert.equal(conv.turnCount, 2, "Original should still be usable");
});

test("ConversationState: clear resets state", () => {
  const conv = new ConversationState();
  conv.addTurn("user", "hello");
  assert.equal(conv.turnCount, 1);
  conv.clear();
  assert.equal(conv.turnCount, 0);
});

test("ConversationState: costMultiplier grows polynomially", () => {
  const conv = new ConversationState();
  const c1 = conv.costMultiplier(5);
  const c2 = conv.costMultiplier(15);
  // 15 turns should cost more than 3x 5 turns (O(n²) growth)
  assert.ok(c2 > c1 * 3, `Expected super-linear growth: ${c2} vs ${c1 * 3}`);
});

test("ConversationState: estimateTokens CJK weighs more", () => {
  const conv = new ConversationState();
  const asciiTokens = conv.estimateTokens("hello");
  const cjkTokens = conv.estimateTokens("你好世界");
  // CJK has more characters but they're weighted differently
  assert.ok(cjkTokens > asciiTokens, "CJK text should estimate more tokens");
});

test("ConversationState: getOptions returns copy of options", () => {
  const conv = new ConversationState({ contextWindow: 999 });
  const opts = conv.getOptions();
  assert.equal(opts.contextWindow, 999);
  // Modify returned value should not affect original
  // @ts-expect-error - testing immutability
  opts.contextWindow = 0;
  assert.equal(conv.getOptions().contextWindow, 999);
});