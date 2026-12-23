import { createHash } from "node:crypto";
import os from "node:os";
import { performance } from "node:perf_hooks";

import { formatContent } from "../src/renderer.ts";

const paragraph = "Synthetic document text with numbers 12345 and a short list of ordinary words.";
const args = process.argv.slice(2);
let size = "small";
let iterations = 3;
for (let index = 0; index < args.length; index += 2) {
  const flag = args[index];
  const value = args[index + 1];
  if (flag === "--size" && (value === "small" || value === "large")) {
    size = value;
  } else if (flag === "--iterations" && value !== undefined && /^\d+$/.test(value)) {
    iterations = Number(value);
  } else {
    throw new Error(`Unknown or invalid option: ${flag ?? ""}`);
  }
}
if (!Number.isSafeInteger(iterations) || iterations < 1 || iterations > 20) {
  throw new Error("--iterations must be between 1 and 20");
}

const count = size === "small" ? 4 : 4096;
const text = "# Synthetic document\n\n" + Array.from(
  { length: count },
  (_, index) => `${paragraph} Paragraph ${String(index).padStart(4, "0")}.`,
).join("\n\n");
const input = Buffer.from(text, "utf8");
const samples: number[] = [];
for (let index = 0; index < iterations; index++) {
  const started = performance.now();
  await formatContent(input, ".txt", ".html");
  samples.push((performance.now() - started) / 1000);
}
const sorted = [...samples].sort((a, b) => a - b);
const middle = Math.floor(sorted.length / 2);
const median = iterations % 2 === 1
  ? sorted[middle]!
  : (sorted[middle - 1]! + sorted[middle]!) / 2;

console.log(JSON.stringify({
  case: "plain",
  size,
  iterations,
  input_bytes: input.length,
  input_sha256: createHash("sha256").update(input).digest("hex"),
  phases: { conversion: { samples_seconds: samples, median_seconds: median } },
  peak_process_rss_bytes: process.resourceUsage().maxRSS * 1024,
  environment: { node: process.version, platform: os.platform(), machine: os.arch() },
}));
