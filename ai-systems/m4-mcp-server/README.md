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
├── pyproject.toml
├── src/
│   ├── __init__.py
│   ├── mcp_server.py       # MCP server + tool handlers
│   ├── sanitizer.py        # Output sanitization (anti-prompt-injection)
│   ├── validator.py        # Input validation (anti-injection)
│   └── auth_boundary.py    # Permission boundary (least privilege)
└── tests/
    ├── __init__.py
    ├── test_tools.py        # Happy-path tests for every tool
    └── test_security.py     # Adversarial tests
```

## The Three Security Layers

### 1. Input Validation (`src/validator.py`)

Every argument arriving from the LLM is an untrusted string. The validator rejects:

- **Path traversal**: `../etc/passwd`, `..\\windows\\system32`, embedded null bytes.
- **Shell injection**: `;`, `|`, `` ` ``, `$()`, `{}`, `<>`, `#`, `*`, `?`, `[]`, `~`, `'`, `"`.
- **Oversized inputs**: paths > 4 KiB, commands > 2 KiB, generic strings > 10 000 chars.
- **Malformed types**: non-string where string expected, integers out of range.

### 2. Permission Boundary (`src/auth_boundary.py`)

A policy object defines the allowed surface. Every tool call is checked:

- **File access**: only directories in `allowed_dirs` can be read.
- **Commands**: only executables in `allowed_commands` (e.g. `ls`, `cat`, `head`, `wc`, `echo`) can run.
- **URI schemes**: only `file:` and `note:` schemes are recognised.
- **Output size**: results over `max_file_size` (1 MiB default) are rejected.

This is **least privilege**: the server starts with zero access and grants only what each tool needs.

### 3. Output Sanitization (`src/sanitizer.py`)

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
| `run_command` | Execute whitelisted command | `command` (string) | Shell-injection validation, boundary allowlist, sanitisation |

## Exercises

### Exercise 1: Add a Tool

Add a new tool `count_lines` that counts lines in a file. It should:
1. Accept a `path` argument.
2. Validate the path against traversal attacks.
3. Check the file is inside an allowed directory.
4. Return only the line count (not the file content).
5. Sanitize the output.

Write tests in `tests/test_tools.py` and `tests/test_security.py`.

### Exercise 2: Tighten the Sanitizer

The current sanitizer replaces injection patterns with `[redacted]`. Change it to **log a warning** every time it sanitizes output, including the original text snippet (truncated to 200 chars). This gives operators visibility into what the model is being exposed to.

### Exercise 3: Rate Limiting

Add a rate limiter that prevents any single tool from being called more than 10 times in 60 seconds. If the limit is exceeded, return a JSON-RPC error with code `-32050`. Where does this check belong? Should it be per-tool or global? Document your reasoning.

### Exercise 4: Write an Adversarial Test

Find a prompt injection payload that the current sanitizer does **not** catch. Write a test for it, then extend the sanitizer to neutralise it. Submit both the test and the fix.

## Running Tests

```bash
cd m4-mcp-server
uv sync --group dev
uv run pytest -v
```

## Reference

- [Model Context Protocol Specification](https://spec.modelcontextprotocol.io)
- [JSON-RPC 2.0 Specification](https://www.jsonrpc.org/specification)
- [OWASP — Prompt Injection](https://owasp.org/www-community/attacks/Prompt_Injection)
- [Least Privilege (NIST)](https://csrc.nist.gov/glossary/term/least_privilege)