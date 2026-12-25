import { createReadStream } from "node:fs";
import { lstat, stat, writeFile } from "node:fs/promises";
import { basename, extname, join } from "node:path";
import { createInterface } from "node:readline";
import { parseArgs } from "node:util";

import { loadStyle, PREVIEW } from "./cli-style.ts";
import { ApiFormatFixError } from "./errors.ts";
import { COLOR_SCHEMES, FONT_FAMILIES, PRESETS } from "./models.ts";
import type { ResourceLimits } from "./models.ts";
import {
  SUPPORTED_INPUT_FORMATS,
  SUPPORTED_OUTPUT_FORMATS,
  formatContent,
  formatFile,
  getFormatCapabilities,
  inspectFile,
  normalizeSuffix,
} from "./renderer.ts";
import type { FormatOptions } from "./renderer.ts";
import { VERSION } from "./version.ts";

export interface CliIo {
  readonly stdout: { write(data: string | Uint8Array): unknown };
  readonly stderr: { write(text: string): unknown };
  readonly stdin: AsyncIterable<Uint8Array>;
  readonly stdinIsTTY: boolean;
  /** Resolves to the typed answer, `""` at end of input; rejects with {@link PromptCancelledError} on Ctrl+C. */
  prompt(question: string): Promise<string>;
}

export class PromptCancelledError extends Error {}

export function createPrompt(
  input: NodeJS.ReadableStream,
  output: NodeJS.WritableStream,
  terminal?: boolean,
): (question: string) => Promise<string> {
  return (question) =>
    new Promise<string>((resolve, reject) => {
      const readline = createInterface({ input, output, terminal });
      readline.once("SIGINT", () => {
        reject(new PromptCancelledError("Cancelled."));
        readline.close();
      });
      readline.once("close", () => resolve(""));
      readline.question(question, (answer) => {
        resolve(answer);
        readline.close();
      });
    });
}

export function processIo(): CliIo {
  return {
    stdout: process.stdout,
    stderr: process.stderr,
    stdin: process.stdin,
    stdinIsTTY: Boolean(process.stdin.isTTY),
    prompt: createPrompt(process.stdin, process.stdout),
  };
}

const USAGE = "Usage: api-format-fix [options] <input> <output>";

const HELP = `${USAGE}

Apply a reusable style to supported text-based document formats.
Use '-' for stdin or stdout; specify its format explicitly.
In batch mode use --output-dir <directory> --output-format <format> <input...>.

Options:
  -h, --help                      Show this help
  --version                       Print the package version
  --diagnostics                   Print runtime, format, and optional-dependency information as JSON
  --preset <name>                 Style preset (default: formal)
  --color-scheme <name>           Color scheme (see --list-presets)
  --font-family <name>            Font family (see --list-presets)
  --max-input-bytes <n>           Reject input larger than this many bytes
  --max-pdf-pages <n>             Reject PDFs containing more than this many pages
  --max-text-chars <n>            Reject documents extracting more than this many text characters
  --max-decompressed-bytes <n>    Reject DOCX/ODT XML parts larger than this many bytes once decompressed
  --max-total-decompressed-bytes <n>  Reject DOCX/ODT archives exceeding this many decompressed bytes in total
  --remove-hidden-characters      Remove suspicious invisible/control characters found in extracted text
  --list-presets                  List built-in presets, color schemes, and font families
  --debug                         Show a stack trace if formatting fails
  --json-errors                   Write CLI errors as JSON to stderr
  --input-format <format>         Override the input file extension
  --output-format <format>        Override the output file extension
  --output-dir <directory>        Batch mode: write to this existing directory
  --config <file>                 Load a JSON style configuration
  --preview <output>              Render the sample theme to output
`;

const OPTIONAL_PACKAGES: Readonly<Record<string, readonly string[]>> = { pdf: ["pdfjs-dist", "pdfkit"] };

function isResolvable(packageName: string): boolean {
  try {
    import.meta.resolve(packageName);
    return true;
  } catch {
    return false;
  }
}

function diagnostics(): Record<string, unknown> {
  return {
    version: VERSION,
    node: process.versions.node,
    platform: `${process.platform}-${process.arch}`,
    formats: Object.fromEntries(
      Object.entries(getFormatCapabilities())
        .sort(([left], [right]) => left.localeCompare(right))
        .map(([extension, capability]) => [
          extension,
          { read: capability.canRead, write: capability.canWrite },
        ]),
    ),
    optional_dependencies: Object.fromEntries(
      Object.entries(OPTIONAL_PACKAGES).map(([group, packages]) => [
        group,
        Object.fromEntries(packages.map((name) => [name, isResolvable(name)])),
      ]),
    ),
  };
}

function isOperationalError(error: unknown): error is Error {
  if (error instanceof ApiFormatFixError || error instanceof UsageError) return true;
  const code = (error as NodeJS.ErrnoException | undefined)?.code;
  return error instanceof Error && typeof code === "string" && /^E[A-Z0-9]+$/.test(code);
}

class UsageError extends Error {}

function positiveInteger(name: string, value: string | undefined): number | undefined {
  if (value === undefined) return undefined;
  const parsed = /^[0-9]+$/.test(value) ? Number(value) : Number.NaN;
  if (!Number.isSafeInteger(parsed) || parsed <= 0) {
    throw new UsageError(`argument --${name}: must be a positive integer`);
  }
  return parsed;
}

function choice(name: string, value: string | undefined, choices: readonly string[]): string | undefined {
  if (value === undefined || choices.includes(value)) return value;
  throw new UsageError(
    `argument --${name}: invalid choice: '${value}' (choose from ${choices.map((item) => `'${item}'`).join(", ")})`,
  );
}

type Job = readonly [input: string | undefined, output: string];

async function batchJobs(inputs: string[], directory: string, extension: string): Promise<Job[]> {
  if (!(await stat(directory)).isDirectory()) {
    throw new UsageError("--output-dir must be an existing directory.");
  }
  const jobs: Job[] = [];
  const names = new Set<string>();
  for (const input of inputs) {
    const name = `${basename(input, extname(input))}${extension}`;
    const key = name.toLowerCase();
    if (names.has(key)) throw new UsageError(`Batch output name collision: ${name}`);
    names.add(key);
    const output = join(directory, name);
    try {
      await lstat(output);
    } catch (error) {
      if ((error as NodeJS.ErrnoException | undefined)?.code !== "ENOENT") throw error;
      jobs.push([input, output]);
      continue;
    }
    throw new UsageError(`Batch output already exists: ${output}`);
  }
  return jobs;
}

async function readBytes(stream: AsyncIterable<Uint8Array>, limit?: number): Promise<Buffer> {
  const chunks: Uint8Array[] = [];
  let length = 0;
  for await (const chunk of stream) {
    const keep = limit === undefined ? chunk : chunk.subarray(0, limit + 1 - length);
    chunks.push(keep);
    length += keep.byteLength;
    if (limit !== undefined && length > limit) break;
  }
  return Buffer.concat(chunks, length);
}

/** Run the command line interface and return the process exit code. */
export async function main(argv: readonly string[], io: CliIo = processIo()): Promise<number> {
  const optionEnd = argv.indexOf("--");
  const jsonErrors = (optionEnd === -1 ? argv : argv.slice(0, optionEnd)).includes("--json-errors");
  const fail = (message: string, exitCode = 2, kind = "usage", stack?: string): number => {
    if (jsonErrors) {
      io.stderr.write(`${JSON.stringify({ error: { kind, message, exitCode, stack } })}\n`);
    } else if (stack !== undefined) {
      io.stderr.write(`${stack}\n`);
    } else if (exitCode === 130) {
      io.stderr.write(`\n${message}\n`);
    } else {
      io.stderr.write(`${USAGE}\napi-format-fix: error: ${message}\n`);
    }
    return exitCode;
  };

  let parsed: ReturnType<typeof parseArguments>;
  try {
    parsed = parseArguments(argv);
  } catch (error) {
    if (error instanceof UsageError || error instanceof TypeError) return fail(error.message);
    throw error;
  }
  const { values, positionals } = parsed;

  if (values.help) {
    io.stdout.write(HELP);
    return 0;
  }
  if (values.version) {
    io.stdout.write(`api-format-fix ${VERSION}\n`);
    return 0;
  }
  if (values.diagnostics) {
    io.stdout.write(`${JSON.stringify(diagnostics(), null, 2)}\n`);
    return 0;
  }
  if (values["list-presets"]) {
    for (const [name, template] of Object.entries(PRESETS)) {
      io.stdout.write(
        `${name}: ${template.fontFamily}, ${template.fontSizePt} pt, colors=${template.colorScheme}\n`,
      );
    }
    io.stdout.write(`Color schemes: ${Object.keys(COLOR_SCHEMES).join(", ")}\n`);
    io.stdout.write(`Font families: ${FONT_FAMILIES.join(", ")}\n`);
    return 0;
  }

  const [input, output, ...extra] = positionals;
  const dir = values["output-dir"];
  const preview = values.preview;
  const inputFormat = values["input-format"] === undefined
    ? undefined
    : normalizeSuffix(values["input-format"]);
  const outputFormat = values["output-format"];
  if (preview !== undefined && (positionals.length || dir !== undefined || inputFormat !== undefined)) {
    return fail("--preview cannot be combined with input paths, --output-dir, or --input-format.");
  }
  if (dir === "") return fail("--output-dir must be an existing directory.");
  if (dir !== undefined && (!positionals.length || positionals.some((path) => !path || path === "-"))) {
    return fail("--output-dir requires one or more file inputs.");
  }
  let jobs: Job[] = [];
  if (preview !== undefined) {
    jobs = [[undefined, preview]];
  } else if (dir === undefined) {
    if (extra.length > 0) return fail(`unrecognized arguments: ${extra.join(" ")}`);
    if (!input || !output) return fail("input and output paths are required unless --list-presets is used");
    jobs = [[input, output]];
  }
  if (outputFormat === undefined && (jobs[0]?.[1] === "-" || dir !== undefined)) {
    return fail("--output-format is required for stdout or batch conversion.");
  }
  const outputSuffix = normalizeSuffix(outputFormat ?? extname(jobs[0]?.[1] ?? ""));
  if (!SUPPORTED_OUTPUT_FORMATS.has(outputSuffix)) {
    return fail(`Unsupported output format '${outputSuffix || "(no extension)"}'.`);
  }
  if (jobs[0]?.[0] === "-" && inputFormat === undefined) return fail("--input-format is required for stdin.");
  if (inputFormat !== undefined && !SUPPORTED_INPUT_FORMATS.has(inputFormat)) {
    return fail(`Unsupported input format '${inputFormat || "(no extension)"}'.`);
  }

  let limits: ResourceLimits;
  let preset: string | undefined;
  let colorScheme: string | undefined;
  let fontFamily: string | undefined;
  try {
    preset = choice("preset", values.preset, Object.keys(PRESETS));
    colorScheme = choice("color-scheme", values["color-scheme"], Object.keys(COLOR_SCHEMES));
    fontFamily = choice("font-family", values["font-family"], FONT_FAMILIES);
    limits = {
      maxInputBytes: positiveInteger("max-input-bytes", values["max-input-bytes"]),
      maxPdfPages: positiveInteger("max-pdf-pages", values["max-pdf-pages"]),
      maxTextChars: positiveInteger("max-text-chars", values["max-text-chars"]),
      maxDecompressedBytes: positiveInteger("max-decompressed-bytes", values["max-decompressed-bytes"]),
      maxTotalDecompressedBytes: positiveInteger(
        "max-total-decompressed-bytes",
        values["max-total-decompressed-bytes"],
      ),
    };
  } catch (error) {
    if (error instanceof UsageError) return fail(error.message);
    throw error;
  }

  try {
    const style = values.config === undefined ? undefined : await loadStyle(values.config);
    if (dir !== undefined) jobs = await batchJobs(positionals, dir, outputSuffix);
    for (const [source, destination] of jobs) {
      let removeHiddenCharacters = Boolean(values["remove-hidden-characters"]);
      const inMemory = source === undefined || source === "-" || destination === "-";
      if (!inMemory && !removeHiddenCharacters) {
        const findings = await inspectFile(source, limits, inputFormat);
        if (findings.length > 0 && io.stdinIsTTY) {
          const answer = await io.prompt(
            `Found ${findings.length} suspicious invisible/control character(s). ` +
              "Remove them before formatting? [y/N] ",
          );
          removeHiddenCharacters = ["y", "yes"].includes(answer.trim().toLowerCase());
        }
      }
      const options: FormatOptions = {
        preset: preset ?? style?.preset,
        colorScheme: colorScheme ?? style?.colorScheme,
        fontFamily,
        removeHiddenCharacters,
        resourceLimits: limits,
      };
      if (inMemory) {
        const from = source === undefined ? ".md" : inputFormat ?? normalizeSuffix(extname(source));
        if (!SUPPORTED_INPUT_FORMATS.has(from)) {
          throw new UsageError(`Unsupported input format '${from || "(no extension)"}'.`);
        }
        const data = source === undefined
          ? PREVIEW
          : await readBytes(source === "-" ? io.stdin : createReadStream(source), limits.maxInputBytes ?? undefined);
        const rendered = await formatContent(data, from, outputSuffix, options);
        if (destination === "-") io.stdout.write(rendered);
        else await writeFile(destination, rendered);
      } else {
        await formatFile(source, destination, { ...options, inputFormat, outputFormat: outputSuffix });
      }
      if (destination !== "-") io.stdout.write(`Formatted ${source ?? "theme preview"} -> ${destination}\n`);
    }
  } catch (error) {
    if (error instanceof PromptCancelledError) return fail("Cancelled.", 130, "cancelled");
    if (values.debug) {
      const message = error instanceof Error ? error.message : String(error);
      return fail(message, 1, "conversion", error instanceof Error ? (error.stack ?? message) : message);
    }
    if (isOperationalError(error)) return fail(error.message, 2, "conversion");
    throw error;
  }
  return 0;
}

/** Parse the public CLI surface before dispatching informational or conversion modes. */
function parseArguments(argv: readonly string[]) {
  return parseArgs({
    args: [...argv],
    allowPositionals: true,
    options: {
      help: { type: "boolean", short: "h" },
      version: { type: "boolean" },
      diagnostics: { type: "boolean" },
      preset: { type: "string" },
      "color-scheme": { type: "string" },
      "font-family": { type: "string" },
      "max-input-bytes": { type: "string" },
      "max-pdf-pages": { type: "string" },
      "max-text-chars": { type: "string" },
      "max-decompressed-bytes": { type: "string" },
      "max-total-decompressed-bytes": { type: "string" },
      "remove-hidden-characters": { type: "boolean" },
      "list-presets": { type: "boolean" },
      debug: { type: "boolean" },
      "json-errors": { type: "boolean" },
      "input-format": { type: "string" },
      "output-format": { type: "string" },
      "output-dir": { type: "string" },
      config: { type: "string" },
      preview: { type: "string" },
    },
  });
}
