import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { performance } from "node:perf_hooks";

import PDFDocument from "pdfkit";

import { formatContent } from "../src/renderer.ts";

const SCRIPT_PATH = fileURLToPath(import.meta.url);
const FIXED_DATE = new Date("2000-01-01T00:00:00.000Z");
const ALPHABET = "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789";

function positiveInteger(value: string | undefined, flag: string, defaultValue: number): number {
  if (value === undefined) return defaultValue;
  const parsed = Number(value);
  if (!Number.isSafeInteger(parsed) || parsed <= 0) {
    throw new Error(`${flag} must be a positive safe integer.`);
  }
  return parsed;
}

function options(args: string[]): { pages: number; charsPerPage: number } {
  let pages: number | undefined;
  let charsPerPage: number | undefined;
  for (let index = 0; index < args.length; index += 2) {
    const flag = args[index];
    const value = args[index + 1];
    if (flag === "--pages") {
      pages = positiveInteger(value, flag, 100);
    } else if (flag === "--chars-per-page") {
      charsPerPage = positiveInteger(value, flag, 2048);
    } else {
      throw new Error(`Unknown or incomplete option: ${flag ?? ""}`);
    }
  }
  return {
    pages: pages ?? 100,
    charsPerPage: charsPerPage ?? 2048,
  };
}

function makePdf(pageCount: number, charsPerPage: number): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const pdf = new PDFDocument({
      autoFirstPage: false,
      info: {
        Title: "Synthetic API Format Fix PDF benchmark",
        CreationDate: FIXED_DATE,
        ModDate: FIXED_DATE,
      },
    });
    const chunks: Buffer[] = [];
    pdf.on("data", (chunk: Buffer) => chunks.push(chunk));
    pdf.on("end", () => resolve(Buffer.concat(chunks)));
    pdf.on("error", reject);

    const text = Array.from({ length: charsPerPage }, (_, index) =>
      ALPHABET[index % ALPHABET.length],
    ).join("");
    for (let page = 0; page < pageCount; page++) {
      pdf.addPage();
      pdf.fontSize(6).text(text, 72, 72, { width: 468 });
    }
    pdf.end();
  });
}

async function measure(pageCount: number, charsPerPage: number): Promise<void> {
  const data = await makePdf(pageCount, charsPerPage);
  const started = performance.now();
  const extracted = await formatContent(data, ".pdf", ".md");
  const elapsed = performance.now() - started;
  const peakRssBytes = process.resourceUsage().maxRSS * 1024;
  console.log(JSON.stringify({
    pages: pageCount,
    chars_per_page: charsPerPage,
    input_bytes: data.length,
    input_sha256: createHash("sha256").update(data).digest("hex"),
    extracted_characters: Array.from(extracted).length,
    elapsed_seconds: Number((elapsed / 1000).toFixed(3)),
    peak_process_rss_bytes: peakRssBytes,
  }));
}

function runIsolated(pageCount: number, charsPerPage: number): void {
  const result = spawnSync(
    process.execPath,
    ["--experimental-strip-types", SCRIPT_PATH, "--worker", String(pageCount), String(charsPerPage)],
    { encoding: "utf8", timeout: 120_000, maxBuffer: 1024 * 1024 },
  );
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(
      `PDF benchmark worker failed (${result.status ?? result.signal}): ${result.stderr.trim()}`,
    );
  }
  process.stdout.write(result.stdout);
}

const args = process.argv.slice(2);
if (args[0] === "--worker") {
  const pageCount = positiveInteger(args[1], "--pages", 100);
  const charsPerPage = positiveInteger(args[2], "--chars-per-page", 2048);
  await measure(pageCount, charsPerPage);
} else {
  const { pages, charsPerPage } = options(args);
  runIsolated(pages, charsPerPage);
}
