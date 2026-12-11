import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import test from "node:test";

const benchmarkPath = fileURLToPath(new URL("../scripts/measure-pdf-resources.ts", import.meta.url));

function runBenchmark(...args: string[]): string {
  const result = spawnSync(
    process.execPath,
    ["--experimental-strip-types", benchmarkPath, ...args],
    { encoding: "utf8", timeout: 30_000 },
  );
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr);
  return result.stdout.trim();
}

test("Node PDF benchmark reports deterministic sample and process measurements", () => {
  const first = JSON.parse(runBenchmark("--pages", "2", "--chars-per-page", "32"));
  const second = JSON.parse(runBenchmark("--pages", "2", "--chars-per-page", "32"));

  assert.equal(first.pages, 2);
  assert.equal(first.input_bytes, second.input_bytes);
  assert.equal(first.input_sha256, second.input_sha256);
  assert.ok(first.extracted_characters > 0);
  assert.ok(first.elapsed_seconds >= 0);
  assert.ok(first.peak_process_rss_bytes > 0);
});

test("Node PDF benchmark rejects invalid sample sizes", () => {
  const result = spawnSync(
    process.execPath,
    ["--experimental-strip-types", benchmarkPath, "--pages", "0"],
    { encoding: "utf8", timeout: 30_000 },
  );

  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /--pages must be a positive safe integer/);
});
