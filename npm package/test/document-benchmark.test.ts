import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import test from "node:test";

const script = fileURLToPath(new URL("../scripts/measure-document-resources.ts", import.meta.url));

function run(...args: string[]) {
  return spawnSync(process.execPath, ["--experimental-strip-types", script, ...args], {
    encoding: "utf8",
    timeout: 30_000,
  });
}

test("plain text benchmark reports deterministic inputs and process measurements", () => {
  const first = run("--size", "small", "--iterations", "2");
  const second = run("--size", "small", "--iterations", "2");
  assert.ifError(first.error);
  assert.ifError(second.error);
  assert.equal(first.status, 0, first.stderr);
  assert.equal(second.status, 0, second.stderr);
  const measurement = JSON.parse(first.stdout);
  assert.equal(measurement.input_sha256, JSON.parse(second.stdout).input_sha256);
  assert.ok(measurement.input_bytes > 0);
  assert.ok(measurement.peak_process_rss_bytes > 0);
  assert.equal(measurement.phases.conversion.samples_seconds.length, 2);
});

test("plain text benchmark rejects invalid iteration counts", () => {
  for (const count of ["0", "21"]) {
    const result = run("--iterations", count);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /--iterations must be between 1 and 20/);
  }
});
