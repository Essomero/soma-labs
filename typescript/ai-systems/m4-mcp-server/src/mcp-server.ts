/**
 * Simplified MCP (Model Context Protocol) server implementation.
 *
 * Implements JSON-RPC 2.0 message handling for tool discovery (`tools/list`)
 * and tool invocation (`tools/call`), with three layers of security:
 *
 * 1. Input validation — reject traversal, injection, malformed args
 * 2. Permission boundary — least-privilege allowlist for files & commands
 * 3. Output sanitization — neutralise prompt injection in tool results
 */

import { sanitizeOutput, OutputSanitizer } from "./sanitizer.ts";
import {
  validateCommand,
  validateIdentifier,
  validateInteger,
  validatePath,
  validateString,
  ValidationError,
} from "./validator.ts";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/** JSON-RPC 2.0 request from the client. */
export interface JSONRPCRequest {
  jsonrpc: "2.0";
  method: string;
  params?: Record<string, unknown>;
  id: string | number | null;
}

/** JSON-RPC 2.0 success response. */
export interface JSONRPCResponse {
  jsonrpc: "2.0";
  result?: unknown;
  error?: JSONRPCError;
  id: string | number | null;
}

/** JSON-RPC 2.0 error object. */
export interface JSONRPCError {
  code: number;
  message: string;
  data?: unknown;
}

/** A tool's JSON Schema input specification. */
export interface InputSchema {
  type: "object";
  properties: Record<string, unknown>;
  required?: string[];
  description?: string;
}

/** Specification for a tool the server exposes. */
export interface ToolSpec {
  name: string;
  description: string;
  inputSchema: InputSchema;
}

/** Handler function signature for a tool call. */
export type ToolHandler = (
  args: Record<string, unknown>,
  context: ToolContext,
) => string | Promise<string>;

/** Context passed to every tool handler for security checks. */
export interface ToolContext {
  /** Allowed directories for file access. */
  allowedDirs: string[];
  /** Allowed command names. */
  allowedCommands: Record<string, true>;
}

/** Error thrown by a tool handler for a user-visible error. */
export class ToolError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ToolError";
  }
}

// ---------------------------------------------------------------------------
// Standard JSON-RPC error codes
// ---------------------------------------------------------------------------

const PARSE_ERROR = -32700;
const INVALID_REQUEST = -32600;
const METHOD_NOT_FOUND = -32601;
const INVALID_PARAMS = -32602;
const INTERNAL_ERROR = -32603;
const TOOL_ERROR = -32000;

// ---------------------------------------------------------------------------
// Permission boundary
// ---------------------------------------------------------------------------

/**
 * Default allowed commands that pose minimal risk.
 * These are intentionally restricted to read-only, informational commands.
 */
const DEFAULT_ALLOWED_COMMANDS: Record<string, true> = {
  ls: true, cat: true, head: true, wc: true, echo: true,
};

/** Default allowed directory is the current working directory. */
const DEFAULT_ALLOWED_DIRS: string[] = [];

/**
 * File suffixes considered binary (not safe to read as text).
 */
const BINARY_SUFFIXES: Record<string, true> = {
  ".png": true, ".jpg": true, ".jpeg": true, ".gif": true,
  ".bmp": true, ".ico": true, ".webp": true,
  ".mp3": true, ".mp4": true, ".avi": true, ".mov": true,
  ".wav": true, ".flac": true, ".ogg": true,
  ".zip": true, ".tar": true, ".gz": true, ".bz2": true,
  ".xz": true, ".7z": true, ".rar": true,
  ".pdf": true, ".doc": true, ".docx": true, ".xls": true,
  ".xlsx": true, ".ppt": true, ".pptx": true,
  ".exe": true, ".bin": true, ".dll": true, ".so": true,
  ".dylib": true, ".wasm": true,
  ".ttf": true, ".otf": true, ".woff": true, ".woff2": true,
};


// ---------------------------------------------------------------------------
// MCP Server
// ---------------------------------------------------------------------------

export class MCPServer {
  private tools = new Map<string, { spec: ToolSpec; handler: ToolHandler }>();
  private sanitizer: OutputSanitizer;
  private cwd: string;
  private allowedDirs: string[];
  private allowedCommands: Record<string, true>;

  constructor(options?: {
    cwd?: string;
    allowedDirs?: string[];
    allowedCommands?: Record<string, true>;
    sanitizer?: OutputSanitizer;
  }) {
    this.cwd = options?.cwd ?? Deno.cwd();
    this.allowedDirs = options?.allowedDirs ?? DEFAULT_ALLOWED_DIRS;
    this.allowedCommands = options?.allowedCommands ?? { ...DEFAULT_ALLOWED_COMMANDS };
    this.sanitizer = options?.sanitizer ?? new OutputSanitizer();
    this.registerDefaultTools();
  }

  // -----------------------------------------------------------------------
  // Tool registration
  // -----------------------------------------------------------------------

  /**
   * Register a tool with the server.
   * Throws if a tool with the same name already exists.
   */
  registerTool(
    spec: ToolSpec,
    handler: ToolHandler,
  ): void {
    if (this.tools.has(spec.name)) {
      throw new ToolError(`Tool already registered: ${spec.name}`);
    }
    validateIdentifier(spec.name);
    this.tools.set(spec.name, { spec, handler });
  }

  /** Return the list of registered tool specifications. */
  getToolList(): ToolSpec[] {
    return [...this.tools.values()].map((t) => t.spec);
  }

  // -----------------------------------------------------------------------
  // JSON-RPC 2.0 handler
  // -----------------------------------------------------------------------

  /**
   * Handle an incoming JSON-RPC 2.0 message.
   * Returns the response (or an error response for malformed requests).
   */
  async handleMessage(message: JSONRPCRequest): Promise<JSONRPCResponse> {
    // Validate JSON-RPC envelope
    if (message.jsonrpc !== "2.0") {
      return this.errorResponse(
        INVALID_REQUEST,
        "jsonrpc field must be '2.0'",
        message.id ?? null,
      );
    }

    if (typeof message.method !== "string" || message.method.length === 0) {
      return this.errorResponse(
        INVALID_REQUEST,
        "method must be a non-empty string",
        message.id ?? null,
      );
    }

    const id = message.id ?? null;

    try {
      switch (message.method) {
        case "tools/list":
          return this.successResponse(
            { tools: this.getToolList() },
            id,
          );

        case "tools/call": {
          const name = message.params?.["name"] as string | undefined;
          const args = message.params?.["arguments"] as
            | Record<string, unknown>
            | undefined;

          if (typeof name !== "string" || !name) {
            return this.errorResponse(
              INVALID_PARAMS,
              "tool name is required",
              id,
            );
          }

          const tool = this.tools.get(name);
          if (!tool) {
            return this.errorResponse(
              METHOD_NOT_FOUND,
              `Tool not found: ${name}`,
              id,
            );
          }

          const result = await this.callTool(
            tool.handler,
            tool.spec,
            args ?? {},
          );

          // Wrap the result in the MCP content format.
          return this.successResponse(
            {
              content: [
                {
                  type: "text",
                  text: result,
                },
              ],
            },
            id,
          );
        }

        default:
          return this.errorResponse(
            METHOD_NOT_FOUND,
            `Unknown method: ${message.method}`,
            id,
          );
      }
    } catch (err) {
      if (err instanceof ToolError) {
        return this.errorResponse(TOOL_ERROR, err.message, id);
      }
      if (err instanceof ValidationError) {
        return this.errorResponse(INVALID_PARAMS, err.message, id);
      }
      // Unexpected error — log and return a generic message.
      console.error("Internal error:", err);
      return this.errorResponse(
        INTERNAL_ERROR,
        "Internal server error",
        id,
      );
    }
  }

  /**
   * Parse a JSON string as a JSON-RPC request and handle it.
   * Returns the response as a JSON string.
   */
  async handleJSON(json: string): Promise<string> {
    let request: JSONRPCRequest;
    try {
      request = JSON.parse(json);
    } catch {
      return JSON.stringify({
        jsonrpc: "2.0",
        error: { code: PARSE_ERROR, message: "Parse error" },
        id: null,
      });
    }
    const response = await this.handleMessage(request);
    return JSON.stringify(response);
  }

  // -----------------------------------------------------------------------
  // Default tools
  // -----------------------------------------------------------------------

  private registerDefaultTools(): void {
    this.registerTool(
      {
        name: "read_file",
        description:
          "Read the contents of a text file. Returns the file content as a string.",
        inputSchema: {
          type: "object",
          description: "Parameters for reading a file",
          properties: {
            path: {
              type: "string",
              description:
                "Relative path to the file within the workspace",
            },
          },
          required: ["path"],
        },
      },
      this.handleReadFile.bind(this),
    );

    this.registerTool(
      {
        name: "search_notes",
        description:
          "Search across all text files in the workspace for lines matching a query.",
        inputSchema: {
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
        },
      },
      this.handleSearchNotes.bind(this),
    );

    this.registerTool(
      {
        name: "run_command",
        description:
          "Execute a whitelisted system command (ls, cat, head, wc, echo).",
        inputSchema: {
          type: "object",
          description: "Parameters for running an allowed command",
          properties: {
            command: {
              type: "string",
              description: "Command name from the allowlist: ls, cat, head, wc, echo",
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
      this.handleRunCommand.bind(this),
    );
  }

  // -----------------------------------------------------------------------
  // Tool handlers
  // -----------------------------------------------------------------------

  private async handleReadFile(
    args: Record<string, unknown>,
    context: ToolContext,
  ): Promise<string> {
    const rawPath = args["path"];
    const path = validatePath(rawPath);

    // Resolve against the cwd.
    let resolved: string;
    try {
      resolved = Deno.realPathSync(this.cwd + "/" + path);
    } catch {
      throw new ToolError(`File not found: ${path}`);
    }

    // Check permission boundary.
    this.checkFileAccess(resolved, context);

    // Stat the file.
    let stat: Deno.FileInfo;
    try {
      stat = Deno.statSync(resolved);
    } catch {
      throw new ToolError(`File not found: ${path}`);
    }

  if (!stat.isFile) {
    throw new ToolError(`Not a file: ${path}`);
  }

  const suffix = path.slice(path.lastIndexOf(".")).toLowerCase();
  if (suffix in BINARY_SUFFIXES) {
    throw new ToolError(`Cannot read binary file: ${path}`);
  }

    const content = Deno.readTextFileSync(resolved);
    return sanitizeOutput(content);
  }

  private async handleSearchNotes(
    args: Record<string, unknown>,
    context: ToolContext,
  ): Promise<string> {
    const query = args["query"] as string | undefined;
    const rawMax = args["max_results"];

    const validatedQuery = validateString(query, {
      field: "query",
      maxLength: 500,
    });
    const maxResults = rawMax !== undefined
      ? validateInteger(rawMax, {
        field: "max_results",
        minValue: 1,
        maxValue: 100,
      })
      : 20;

    const results: string[] = [];
    const queryLower = validatedQuery.toLowerCase();

    // Search all files in allowed directories.
    const dirs = context.allowedDirs.length > 0
      ? context.allowedDirs
      : [this.cwd];

    for (const dir of dirs) {
      try {
        this.walkDir(dir, (filePath, content) => {
          if (results.length >= maxResults) return;
          const lines = content.split("\n");
          for (let i = 0; i < lines.length; i++) {
            if (results.length >= maxResults) break;
            if (lines[i].toLowerCase().includes(queryLower)) {
              results.push(
                `${filePath}:${i + 1}: ${lines[i].trim()}`,
              );
            }
          }
        });
      } catch {
        // Skip directories we cannot read.
      }
    }

    const output = results.length > 0
      ? results.join("\n")
      : `No matches found for "${validatedQuery}".`;

    return sanitizeOutput(output);
  }

  private async handleRunCommand(
    args: Record<string, unknown>,
    context: ToolContext,
  ): Promise<string> {
    const rawCommand = args["command"];
    const rawArgs = args["args"] as string | undefined;

    const command = validateCommand(rawCommand);

    // Check permission boundary.
    if (!(command in context.allowedCommands)) {
      throw new ToolError(
        `Command not allowed: "${command}". ` +
          `Allowed: ${Object.keys(context.allowedCommands).join(", ")}`,
      );
    }

    const validatedArgs = rawArgs !== undefined
      ? validateString(rawArgs, { field: "args", maxLength: 500, allowEmpty: true })
      : "";

    // Build the command. We validate args by splitting on spaces only —
    // shell metacharacters are already rejected by validateCommand.
    const cmd = validatedArgs
      ? [command, ...validatedArgs.split(/\s+/)]
      : [command];

    try {
      const proc = new Deno.Command(cmd[0], {
        args: cmd.slice(1),
        cwd: this.cwd,
        stdout: "piped",
        stderr: "piped",
      });
      const output = await proc.output();

      const stdout = new TextDecoder().decode(output.stdout);
      const stderr = new TextDecoder().decode(output.stderr);

      let result = "";
      if (stdout) result += stdout;
      if (stderr) {
        if (result) result += "\n";
        result += `[stderr]\n${stderr}`;
      }

      return sanitizeOutput(result || "(no output)");
    } catch (err) {
      throw new ToolError(`Command failed: ${(err as Error).message}`);
    }
  }

  // -----------------------------------------------------------------------
  // Permission boundary enforcement
  // -----------------------------------------------------------------------

  private checkFileAccess(resolvedPath: string, context: ToolContext): void {
    const dirs = context.allowedDirs.length > 0
      ? context.allowedDirs
      : [this.cwd];

    const allowed = dirs.some((dir) => {
      try {
        const resolvedDir = Deno.realPathSync(dir);
        return resolvedPath.startsWith(resolvedDir + "/") ||
          resolvedPath === resolvedDir;
      } catch {
        return false;
      }
    });

    if (!allowed) {
      throw new ToolError("Access denied: file is outside allowed directories");
    }
  }

  // -----------------------------------------------------------------------
  // Convenience
  // -----------------------------------------------------------------------

  /**
   * Build the ToolContext for the current server configuration.
   */
  getContext(): ToolContext {
    return {
      allowedDirs: this.allowedDirs,
      allowedCommands: this.allowedCommands,
    };
  }

  private async callTool(
    handler: ToolHandler,
    spec: ToolSpec,
    args: Record<string, unknown>,
  ): Promise<string> {
    // Validate that required args are present.
    const required = spec.inputSchema.required ?? [];
    for (const key of required) {
      if (
        args[key] === undefined || args[key] === null ||
        (typeof args[key] === "string" && args[key].trim() === "")
      ) {
        throw new ValidationError(
          key,
          `required parameter "${key}" is missing or empty`,
        );
      }
    }

    const context = this.getContext();
    return await handler(args, context);
  }

  // -----------------------------------------------------------------------
  // Internal helpers
  // -----------------------------------------------------------------------

  private successResponse(
    result: unknown,
    id: string | number | null,
  ): JSONRPCResponse {
    return { jsonrpc: "2.0", result, id };
  }

  private errorResponse(
    code: number,
    message: string,
    id: string | number | null,
  ): JSONRPCResponse {
    return { jsonrpc: "2.0", error: { code, message }, id };
  }

  /**
   * Walk a directory recursively, calling `visit` for each text file found.
   */
  private walkDir(
    dir: string,
    visit: (path: string, content: string) => void,
  ): void {
    for (const entry of Deno.readDirSync(dir)) {
      const fullPath = dir + "/" + entry.name;
      if (entry.isDirectory) {
        this.walkDir(fullPath, visit);
      } else if (entry.isFile) {
        const idx = entry.name.lastIndexOf(".");
        if (idx === -1) continue;
        const suffix = entry.name.slice(idx).toLowerCase();
        if (suffix in BINARY_SUFFIXES) continue;
        try {
          const content = Deno.readTextFileSync(fullPath);
          visit(fullPath, content);
        } catch {
          // Skip files we cannot read.
        }
      }
    }
  }
}

// ---------------------------------------------------------------------------
// Entry point: parse JSON from stdin and respond on stdout
// ---------------------------------------------------------------------------

if (import.meta.main) {
  const server = new MCPServer();

  for await (const line of Deno.stdin.readable.pipeThrough(
    new TextDecoderStream(),
  )) {
    for (const json of line.split("\n").filter((l) => l.trim())) {
      const response = await server.handleJSON(json);
      console.log(response);
    }
  }
}