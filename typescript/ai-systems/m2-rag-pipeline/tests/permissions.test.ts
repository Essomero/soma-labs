import { test } from "node:test";
import assert from "node:assert/strict";
import {
  PermissionFilter,
  Permissions,
  user,
  type Permission,
  type UserPermissions,
  type ChunkPermissions,
} from "../src/permissions.ts";
import { semanticChunk, type Chunk } from "../src/chunking.ts";
import type { ScoredChunk } from "../src/search.ts";

function makeChunk(text: string, index: number): Chunk {
  return {
    id: `perm-chunk-${String(index).padStart(4, "0")}`,
    text,
    heading: null,
    depth: 0,
    index,
    tokens: Math.ceil(text.length / 4),
  };
}

test("PermissionFilter allows access when no permissions required", () => {
  const filter = new PermissionFilter();
  const alice = user("alice");
  const chunk = makeChunk("public info", 0);
  assert.equal(filter.canAccess(chunk.id, alice), true);
});

test("PermissionFilter requires matching permission", () => {
  const filter = new PermissionFilter();
  const chunk = makeChunk("salary info", 0);
  filter.set(chunk.id, { required: [Permissions.HR_VIEW_SALARY], requireAll: false });

  const hr = user("hr-manager", Permissions.HR_VIEW_SALARY);
  const engineer = user("engineer", Permissions.FINANCIAL_READ);

  assert.equal(filter.canAccess(chunk.id, hr), true);
  assert.equal(filter.canAccess(chunk.id, engineer), false);
});

test("PermissionFilter requireAll enforces every permission", () => {
  const filter = new PermissionFilter();
  const chunk = makeChunk("sensitive data", 0);
  filter.set(chunk.id, {
    required: [Permissions.ADMIN, Permissions.HR_VIEW_SALARY],
    requireAll: true,
  });

  const fullAdmin = user("super", Permissions.ADMIN, Permissions.HR_VIEW_SALARY);
  const partial = user("partial", Permissions.ADMIN);

  assert.equal(filter.canAccess(chunk.id, fullAdmin), true);
  assert.equal(filter.canAccess(chunk.id, partial), false);
});

test("PermissionFilter requireAny (default) needs just one", () => {
  const filter = new PermissionFilter();
  const chunk = makeChunk("doc", 0);
  filter.set(chunk.id, {
    required: [Permissions.FINANCIAL_READ, Permissions.FINANCIAL_WRITE],
    requireAll: false,
  });

  const reader = user("reader", Permissions.FINANCIAL_READ);
  const writer = user("writer", Permissions.FINANCIAL_WRITE);
  const nobody = user("nobody", Permissions.PUBLIC);

  assert.equal(filter.canAccess(chunk.id, reader), true);
  assert.equal(filter.canAccess(chunk.id, writer), true);
  assert.equal(filter.canAccess(chunk.id, nobody), false);
});

test("PermissionFilter.filterScored removes unauthorised chunks", () => {
  const filter = new PermissionFilter();
  const publicChunk = makeChunk("public", 0);
  const privateChunk = makeChunk("private", 1);
  filter.set(privateChunk.id, { required: [Permissions.ADMIN], requireAll: false });

  const scored: ScoredChunk[] = [
    { chunk: publicChunk, score: 0.9 },
    { chunk: privateChunk, score: 0.8 },
  ];

  const user = new (class implements UserPermissions {
    userId = "alice";
    permissions = new Set<Permission>([Permissions.PUBLIC]);
  })();

  const filtered = filter.filterScored(scored, user);
  assert.equal(filtered.length, 1);
  assert.equal(filtered[0].chunk.id, publicChunk.id);
});

test("PermissionFilter.clear removes a permission entry", () => {
  const filter = new PermissionFilter();
  const chunk = makeChunk("secret", 0);
  filter.set(chunk.id, { required: [Permissions.ADMIN], requireAll: false });
  assert.equal(filter.size, 1);

  filter.clear(chunk.id);
  const alice = user("alice");
  assert.equal(filter.canAccess(chunk.id, alice), true);
  assert.equal(filter.size, 0);
});