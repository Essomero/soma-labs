/**
 * Tool design patterns for the MCP server.
 *
 * This module demonstrates before/after tool schemas, naming conventions,
 * and grouping strategies that make tools easier for LLMs to discover
 * and use correctly.
 *
 * Key insight: tool names are a stronger signal than parameter descriptions.
 * A clear, consistent naming convention dramatically reduces the chance
 * that the model calls the wrong tool or passes arguments in the wrong order.
 */

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/**
 * JSON Schema for a single tool parameter.
 */
export interface ParameterSchema {
  type: "string" | "integer" | "boolean" | "number" | "array" | "object";
  description: string;
  default?: unknown;
  enum?: string[];
  minimum?: number;
  maximum?: number;
  items?: ParameterSchema;
}

/**
 * JSON Schema definition for a tool's input parameters.
 */
export interface InputSchema {
  type: "object";
  properties: Record<string, ParameterSchema>;
  required?: string[];
  description?: string;
}

/**
 * Full specification for a tool the server exposes.
 */
export interface ToolSpec {
  name: string;
  description: string;
  inputSchema: InputSchema;
}

// ---------------------------------------------------------------------------
// Naming conventions
// ---------------------------------------------------------------------------

/**
 * Guidelines for naming MCP tools:
 *
 * 1. **Verb-noun order.** Start with the action, then the subject.
 *    ✅ `read_file`   ✅ `search_notes`
 *    ❌ `file_read`   ❌ `notes_search`
 *
 * 2. **Use snake_case.** LLM tokenisers handle underscores more reliably
 *    than camelCase or kebab-case in tool names.
 *    ✅ `count_lines`   ❌ `countLines`   ❌ `count-lines`
 *
 * 3. **Be specific.** A tool named `process` is ambiguous;
 *    `summarize_document` tells the model exactly when to use it.
 *
 * 4. **Avoid negatives.** Instead of `disable_notifications`, prefer
 *    `set_notification_preference` with an `enabled: boolean` parameter.
 *    Models handle positive actions more reliably.
 *
 * 5. **Group related tools with a prefix.** All file operations start
 *    with `file_` or `read_`/`write_`.
 *
 * 6. **Limit to ~48 characters.** Long names waste tokens and may be
 *    truncated by the model.
 */

// ---------------------------------------------------------------------------
// Before / After examples
// ---------------------------------------------------------------------------

/**
 * ❌ BEFORE — vague names, inconsistent style, poor descriptions
 */
export const badToolSchemas: ToolSpec[] = [
  {
    name: "fileop",
    description: "does stuff with files",
    inputSchema: {
      type: "object",
      properties: {
        op: {
          type: "string",
          description: "what to do (read/write)",
        },
        p: {
          type: "string",
          description: "the path",
        },
      },
      required: ["op", "p"],
    },
  },
  {
    name: "searchStuff",
    description: "search",
    inputSchema: {
      type: "object",
      properties: {
        q: {
          type: "string",
          description: "query",
        },
      },
      required: ["q"],
    },
  },
  {
    name: "do-not-run",
    description: "runs a command",
    inputSchema: {
      type: "object",
      properties: {
        c: {
          type: "string",
          description: "the command",
        },
      },
      required: ["c"],
    },
  },
];

/**
 * ✅ AFTER — clear names, full descriptions, explicit parameter docs
 */
export const goodToolSchemas: ToolSpec[] = [
  {
    name: "read_file",
    description:
      "Read the contents of a text file. Returns the file content as a string. Use this to inspect source code, notes, or configuration files.",
    inputSchema: {
      type: "object",
      description: "Parameters for reading a file",
      properties: {
        path: {
          type: "string",
          description:
            "Relative path to the file within the workspace (e.g. 'src/main.ts')",
        },
      },
      required: ["path"],
    },
  },
  {
    name: "search_notes",
    description:
      "Search across all text files in the workspace for lines matching a query. Returns matching file paths and line numbers. Use for finding relevant content before reading specific files.",
    inputSchema: {
      type: "object",
      description: "Parameters for searching file contents",
      properties: {
        query: {
          type: "string",
          description: "Case-insensitive search term to match against file contents",
        },
        max_results: {
          type: "integer",
          description: "Maximum number of matching lines to return (1-100)",
          default: 20,
          minimum: 1,
          maximum: 100,
        },
      },
      required: ["query"],
    },
  },
  {
    name: "run_command",
    description:
      "Execute a whitelisted system command (ls, cat, head, wc, echo). Returns stdout and stderr. Use for inspecting workspace structure or file metadata.",
    inputSchema: {
      type: "object",
      description: "Parameters for running a command",
      properties: {
        command: {
          type: "string",
          description:
            "Command name from the allowlist: ls, cat, head, wc, echo",
        },
        args: {
          type: "string",
          description: "Space-separated arguments for the command",
          default: "",
        },
      },
      required: ["command"],
    },
  },
];

// ---------------------------------------------------------------------------
// Tool grouping examples
// ---------------------------------------------------------------------------

/**
 * Example: grouped tool sets for different domains.
 *
 * Instead of a flat list of 50+ tools, group them by prefix. The model
 * can then search by prefix when deciding which tool to call.
 */
export const TOOL_GROUPS: Record<string, string> = {
  file_: "File operations (read, write, list, search)",
  git_: "Git operations (status, log, diff)",
  code_: "Code analysis (lint, format, type-check)",
  note_: "Note-taking (create, update, archive)",
  system_: "System commands (run, info, env)",
  search_: "Search operations (text, grep, find)",
};

// ---------------------------------------------------------------------------
// Schemas for the tools implemented in the MCP server
// ---------------------------------------------------------------------------

export const READ_FILE_SCHEMA: InputSchema = {
  type: "object",
  description: "Parameters for reading a file",
  properties: {
    path: {
      type: "string",
      description: "Relative path to the file within the workspace",
    },
  },
  required: ["path"],
};

export const SEARCH_NOTES_SCHEMA: InputSchema = {
  type: "object",
  description: "Parameters for searching file contents",
  properties: {
    query: {
      type: "string",
      description: "Case-insensitive search term",
    },
    max_results: {
      type: "integer",
      description: "Maximum number of matching lines (1-100)",
      default: 20,
      minimum: 1,
      maximum: 100,
    },
  },
  required: ["query"],
};

export const RUN_COMMAND_SCHEMA: InputSchema = {
  type: "object",
  description: "Parameters for running an allowed command",
  properties: {
    command: {
      type: "string",
      description: "Command name from the allowlist",
    },
    args: {
      type: "string",
      description: "Space-separated arguments",
      default: "",
    },
  },
  required: ["command"],
};

export const COUNT_LINES_SCHEMA: InputSchema = {
  type: "object",
  description: "Parameters for counting lines in a file",
  properties: {
    path: {
      type: "string",
      description: "Relative path to the file within the workspace",
    },
  },
  required: ["path"],
};