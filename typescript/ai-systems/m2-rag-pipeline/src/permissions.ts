/**
 * Permissions module for RAG pipeline.
 *
 * Models per-chunk access control: each chunk can be tagged
 * with required permissions, and a user carries a set of
 * granted permissions.  The PermissionFilter removes chunks
 * the user is not authorised to see.
 */

import type { Chunk } from "./chunking.ts";
import type { ScoredChunk } from "./search.ts";
import type { RerankerResult } from "./reranker.ts";

/**
 * Scoped permission strings.
 * Convention: `<resource>:<action>`, e.g. "financial:read", "hr:view-salary".
 */
export type Permission = string;

/* ── Data types ───────────────────────────────────────── */

export interface ChunkPermissions {
  /** Permission required to view this chunk. */
  required: Permission[];
  /** If true, the user needs ALL required permissions.  If false, ANY one. */
  requireAll: boolean;
}

export interface UserPermissions {
  userId: string;
  permissions: Set<Permission>;
}

/* ── PermissionFilter ─────────────────────────────────── */

export class PermissionFilter {
  private chunkPerms = new Map<string, ChunkPermissions>();

  /**
   * Register the permissions required for a chunk.
   */
  set(chunkId: string, perms: ChunkPermissions): void {
    this.chunkPerms.set(chunkId, perms);
  }

  /**
   * Check whether a user has access to a chunk.
   */
  canAccess(chunkId: string, user: UserPermissions): boolean {
    const perms = this.chunkPerms.get(chunkId);
    if (!perms || perms.required.length === 0) return true;

    if (perms.requireAll) {
      return perms.required.every((p) => user.permissions.has(p));
    }
    return perms.required.some((p) => user.permissions.has(p));
  }

  /**
   * Filter scored chunks (from search/rerank), keeping only
   * those the user can access.
   */
  filterScored(chunks: ScoredChunk[], user: UserPermissions): ScoredChunk[] {
    return chunks.filter((c) => this.canAccess(c.chunk.id, user));
  }

  /**
   * Filter reranker results by permission.
   */
  filterReranked(results: RerankerResult[], user: UserPermissions): RerankerResult[] {
    return results.filter((r) => this.canAccess(r.chunk.id, user));
  }

  /**
   * Remove the filter for a chunk.
   */
  clear(chunkId: string): void {
    this.chunkPerms.delete(chunkId);
  }

  /** Number of registered permission entries. */
  get size(): number {
    return this.chunkPerms.size;
  }
}

/* ── Commons ──────────────────────────────────────────── */

/** Well-known permission strings used in tests and labs. */
export const Permissions = {
  PUBLIC: "public:read" as Permission,
  FINANCIAL_READ: "financial:read" as Permission,
  FINANCIAL_WRITE: "financial:write" as Permission,
  HR_VIEW_SALARY: "hr:view-salary" as Permission,
  HR_VIEW_PERSONAL: "hr:view-personal" as Permission,
  ADMIN: "admin:access" as Permission,
} as const;

/** Build a UserPermissions for tests or probe input. */
export function user(
  id: string,
  ...perms: Permission[]
): UserPermissions {
  return { userId: id, permissions: new Set(perms) };
}