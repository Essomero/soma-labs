#!/usr/bin/env node

/**
 * AI Systems track runner — runs every module lab and reports combined summary.
 * One failing module never hides the rest.
 */

import { execSync } from "child_process";
import { readdirSync, existsSync } from "fs";
import { join } from "path";

const aiDir = new URL("ai-systems", import.meta.url).pathname;

const modules = readdirSync(aiDir).filter((d) =>
  d.startsWith("m") && existsSync(join(aiDir, d, "pyproject.toml"))
).sort();

console.log("\n========================================================");
console.log("  AI Systems Engineering: Lab Runner");
console.log("========================================================\n");

const results = [];
for (const mod of modules) {
  const modPath = join(aiDir, mod);
  process.stdout.write(`  ${mod} ... `);
  try {
    execSync("uv run pytest -v tests/", {
      cwd: modPath,
      stdio: "pipe",
      timeout: 120_000,
      env: { ...process.env, UV_PROJECT_ENVIRONMENT: ".venv" },
    });
    console.log("PASS");
    results.push({ name: mod, ok: true });
  } catch (e) {
    console.log("FAIL");
    console.error(`    ${e.stderr?.toString().split("\n").slice(-3).join("\n    ")}`);
    results.push({ name: mod, ok: false });
  }
}

console.log("\n--------------------------------------------------------");
console.log("  Summary");
console.log("--------------------------------------------------------");
let failed = 0;
for (const r of results) {
  console.log(`  [${r.ok ? "PASS" : "FAIL"}] ${r.name}`);
  if (!r.ok) failed++;
}
console.log("--------------------------------------------------------\n");

process.exit(failed ? 1 : 0);