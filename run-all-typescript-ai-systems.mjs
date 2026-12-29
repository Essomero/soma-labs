#!/usr/bin/env node

/**
 * TypeScript AI Systems track runner — runs every module lab and reports
 * combined summary. One failing module never hides the rest.
 */

import { execSync } from "child_process";
import { readdirSync, existsSync } from "fs";
import { join } from "path";

const tsDir = join(new URL(".", import.meta.url).pathname, "typescript", "ai-systems");

const modules = readdirSync(tsDir)
  .filter((d) => d.startsWith("m") && existsSync(join(tsDir, d, "package.json")))
  .sort();

console.log("\n========================================================");
console.log("  TypeScript AI Systems Engineering: Lab Runner");
console.log("========================================================\n");

const results = [];
for (const mod of modules) {
  const modPath = join(tsDir, mod);
  process.stdout.write(`  ${mod} ... `);
  try {
    execSync("deno task test:lesson", {
      cwd: modPath,
      stdio: "pipe",
      timeout: 120_000,
    });
    console.log("PASS");
    results.push({ name: mod, ok: true });
  } catch (e) {
    console.log("FAIL");
    const stderr = e.stderr?.toString() || "";
    const lines = stderr.split("\n").filter((l) => l.trim());
    console.error(`    ${lines.slice(-3).join("\n    ")}`);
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