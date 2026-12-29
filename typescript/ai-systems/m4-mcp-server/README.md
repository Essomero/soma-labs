# Module 4: Building a Secure MCP Server

In this lab you build a **Model Context Protocol (MCP) server** — the mechanism that lets an LLM call tools in a controlled, auditable way. You will implement tool registration, JSON-RPC dispatch, and three layers of security that every production MCP server needs.

## Learning Objectives

- Implement a JSON-RPC 2.0 message handler for tool invocation.
- Register and dispatch tools with typed schemas.
- Validate inputs to prevent path traversal, shell injection, and malformed arguments.
- Sanitise tool outputs to defend against prompt injection.
- Enforce permission boundaries with least-privilege checks.

## Background

MCP is an open protocol that standardises how applications provide context and tools to LLMs. A server exposes **tools** — functions the LLM can invoke — and the client (or the LLM host) calls them on the model's behalf.

The critical insight of this module: **an LLM that can call tools is executing code on your machine.** Every tool invocation must be validated, bounded, and sanitised. An attacker who poisons a file the LLM reads can inject instructions that trick the model into calling dangerous tools. This is the **prompt injection** threat, and it is the central security problem in agentic systems.

## Lab Structure

```
m4-mcp-server/
├── README.md
├── package.json
├── lab.ts                   # Interactive runner with probes
├── src/
│   ├── mcp-server.ts        # MCP server + JSON-RPC dispatch
│   ├── tool-design.ts       # Tool schemas, naming conventions, examples
│   ├── sanitizer.ts         # Output sanitization (anti-prompt-injection)
│   └── validator.ts         # Input validation (anti-injection)
└── tests/
    └── test.ts              # All tests (happy-path + adversarial)
```

## Getting Started

```bash
cd m4-mcp-server

# Run the interactive lab (explores all three probes)
deno run --allow-read --allow-write --allow-env lab.ts

# Run all tests
deno test --allow-read --allow-write --allow-env tests/test.ts

# Run with verbose output
deno test --allow-read --allow-write --allow-env --reporter=dot tests/test.ts
```

## The Three Security Layers

### 1. Input Validation (`src/validator.ts`)

Every argument arriving from the LLM is an untrusted string. The validator rejects:

- **Path traversal**: `../etc/passwd`, `..\\windows\\system32`, embedded null bytes.
- **Shell injection**: `;`, `|`, `` ` ``, `$()`, `{}`, `<>`, `#`, `*`, `?`, `[]`, `~`, `'`, `"`.
- **Oversized inputs**: paths > 4 KiB, commands > 2 KiB, generic strings > 10 000 chars.
- **Malformed types**: non-string where string expected, integers out of range.

### 2. Permission Boundary (in `src/mcp-server.ts`)

The server enforces an allowlist-based permission model:

- **File access**: only files inside the configured `allowedDirs` can be read.
- **Commands**: only executables in `allowedCommands` (e.g. `ls`, `cat`, `head`, `wc`, `echo`) can run.
- **Binary files**: known binary suffixes (`.png`, `.pdf`, `.zip`, etc.) are rejected.

This is **least privilege**: the server starts with zero access and grants only what each tool needs.

### 3. Output Sanitization (`src/sanitizer.ts`)

Tool output may contain prompt injection payloads — text that tells the LLM to ignore its system prompt or assume a new role. The sanitizer neutralises:

- **Role override phrases**: `"system message:"`, `"user prompt:"`.
- **Instruction override**: `"ignore previous instructions"`, `"you are now"`.
- **Chat-template tokens**: `<|im_start|>`, `[INST]`, `<<SYS>>`.
- **JSON role markers**: `{"role": "system"}`.
- **Code fences**: triple backticks that could reset the model's context.

## The Tools

| Tool | Description | Arguments | Security Controls |
|------|-------------|-----------|-------------------|
| `read_file` | Read a text file | `path` (string) | Path validation, boundary check, output sanitisation |
| `search_notes` | Search across files | `query` (string), `max_results` (int) | String validation, boundary check, sanitisation |
| `run_command` | Execute whitelisted command | `command` (string), `args` (string) | Shell-injection validation, allowlist, sanitisation |

## Tool Design Principles (see `src/tool-design.ts`)

Good tool names follow a **verb-noun order** in **snake_case** with explicit parameter docs:

```
✅ read_file(path)          ❌ fileop(op, p)
✅ search_notes(query)      ❌ searchStuff(q)
✅ run_command(command)     ❌ do-not-run(c)
```

Group related tools with a prefix: `file_*`, `search_*`, `note_*`, `system_*`, `git_*`.

## Exercises

### Exercise 1: Add a Line-Counting Tool

Add a new tool `count_lines` that counts lines in a file. It should:
1. Register the tool with a proper schema (use `COUNT_LINES_SCHEMA`).
2. Validate the path against traversal attacks.
3. Check the file is inside an allowed directory.
4. Return only the line count (not file content).
5. Sanitise the output.

Write tests in `tests/test.ts`.

### Exercise 2: Tighten the Validator

The current `validatePath` allows a specific set of characters. Add a new validator `validateFileName` that rejects any path containing characters outside `[A-Za-z0-9._-/]`. Where should this be used?

### Exercise 3: Add Permission Granularity

The current permission boundary checks directories globally. Refactor it so each tool can declare its own permission policy:
- `read_file` → `{ read: ["notes/*", "src/*.ts"] }`.
- `run_command` → `{ exec: ["echo"] }`.

### Exercise 4: Write an Adversarial Test

Find a prompt injection payload that the current sanitizer does **not** catch. Write a test for it, then extend the sanitizer to neutralise it. Submit both the test and the fix.

## Running Tests

```bash
deno test --allow-read --allow-write --allow-env tests/test.ts
```

## Reference

- [Model Context Protocol Specification](https://spec.modelcontextprotocol.io)
- [JSON-RPC 2.0 Specification](https://www.jsonrpc.org/specification)
- [OWASP — Prompt Injection](https://owasp.org/www-community/attacks/Prompt_Injection)
- [Least Privilege (NIST)](https://csrc.nist.gov/glossary/term/least_privilege)