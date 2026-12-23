import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { constants } from "node:fs";
import { access, chmod, mkdir, readFile, readdir, stat, unlink, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { PassThrough } from "node:stream";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { VERSION } from "../src/index.ts";
import { PromptCancelledError, createPrompt, main } from "../src/main.ts";
import type { CliIo } from "../src/main.ts";
import { docx, makePdf, withTempDir } from "./helpers.ts";

const cliEntry = fileURLToPath(new URL("../src/cli.ts", import.meta.url));

function runCli(
  args: string[],
  options: { tty?: boolean; answer?: string; cancel?: boolean; input?: Uint8Array[] } = {},
) {
  const out: Uint8Array[] = [];
  const err: string[] = [];
  const prompts: string[] = [];
  const io: CliIo = {
    stdout: { write: (data) => out.push(typeof data === "string" ? Buffer.from(data) : data) },
    stderr: { write: (text) => err.push(text) },
    stdin: (async function* () { yield* options.input ?? []; })(),
    stdinIsTTY: options.tty ?? false,
    prompt: async (question) => {
      prompts.push(question);
      if (options.cancel) throw new PromptCancelledError("Cancelled.");
      return options.answer ?? "";
    },
  };
  return main(args, io).then((code) => {
    const stdoutBytes = Buffer.concat(out);
    return { code, stdout: stdoutBytes.toString("utf8"), stdoutBytes, stderr: err.join(""), prompts };
  });
}

test("CLI prints the package version", async () => {
  const result = await runCli(["--version"]);

  assert.equal(result.code, 0);
  assert.equal(result.stdout, `api-format-fix ${VERSION}\n`);
  assert.match(VERSION, /^\d+\.\d+\.\d+/);
});

test("CLI diagnostics cover every declared optional peer with and without resolution", async () => {
  const result = await runCli(["--diagnostics"]);
  const manifest = JSON.parse(await readFile(new URL("../package.json", import.meta.url), "utf8"));
  const peers = Object.keys(manifest.peerDependenciesMeta)
    .filter((name) => manifest.peerDependenciesMeta[name].optional);
  const diagnostics = JSON.parse(result.stdout);
  assert.equal(result.code, 0);
  assert.equal(diagnostics.version, VERSION);
  assert.ok(diagnostics.node);
  assert.ok(diagnostics.platform);
  assert.deepEqual(diagnostics.formats[".rtf"], { read: true, write: false });
  assert.deepEqual(diagnostics.formats[".pdf"], { read: true, write: true });
  assert.deepEqual(Object.keys(diagnostics.optional_dependencies), ["pdf"]);
  assert.deepEqual(diagnostics.optional_dependencies.pdf, Object.fromEntries(peers.map((name) => [name, true])));

  const blocked = spawnSync(process.execPath, [
    "--import", new URL("./support/block-pdf-packages.ts", import.meta.url).href,
    cliEntry, "--diagnostics",
  ], { encoding: "utf8" });
  assert.equal(blocked.status, 0, blocked.stderr);
  assert.deepEqual(
    JSON.parse(blocked.stdout).optional_dependencies.pdf,
    Object.fromEntries(peers.map((name) => [name, false])),
  );
});

test("CLI lists presets, color schemes, and fonts", async () => {
  const result = await runCli(["--list-presets"]);

  assert.equal(result.code, 0);
  assert.match(result.stdout, /^formal: Times New Roman, 11 pt, colors=navy\nfriendly: Arial, 11 pt, colors=teal\n/);
  assert.match(result.stdout, /Color schemes: navy, teal, spectrum-001/);
  assert.match(result.stdout, /Font families: Alegreya, Arial/);
});

test("CLI formats a file and reports the result", async () => {
  await withTempDir(async (directory) => {
    const source = join(directory, "input.md");
    const destination = join(directory, "output.html");
    await writeFile(source, "# Resume\n\n- Built tools", "utf8");

    const result = await runCli([source, destination, "--preset", "friendly", "--color-scheme", "navy"]);

    assert.equal(result.code, 0);
    assert.equal(result.stdout, `Formatted ${source} -> ${destination}\n`);
    const rendered = await readFile(destination, "utf8");
    assert.match(rendered, /font-family: Arial/);
    assert.match(rendered, /#17365d/);
  });
});

test("CLI reports usage and format errors concisely", async () => {
  const unsupported = await runCli(["input.md", "output.doc"]);
  assert.equal(unsupported.code, 2);
  assert.match(unsupported.stderr, /Unsupported output format '.doc'/);

  const unsupportedInput = await runCli(["input.xyz", "output.md"]);
  assert.equal(unsupportedInput.code, 2);
  assert.match(unsupportedInput.stderr, /Unsupported input format '.xyz'/);

  const inputWithoutExtension = await runCli(["input", "output.md"]);
  assert.equal(inputWithoutExtension.code, 2);
  assert.match(inputWithoutExtension.stderr, /Unsupported input format '\(no extension\)'/);

  const missingOutput = await runCli(["input.md"]);
  assert.equal(missingOutput.code, 2);
  assert.match(missingOutput.stderr, /input and output paths are required/);

  const unknownOption = await runCli(["--bogus"]);
  assert.equal(unknownOption.code, 2);
  assert.match(unknownOption.stderr, /api-format-fix: error: .*--bogus/);

  const extra = await runCli(["a.md", "b.md", "c.md"]);
  assert.equal(extra.code, 2);
  assert.match(extra.stderr, /unrecognized arguments: c.md/);
});

test("CLI validates choices and limits", async () => {
  const preset = await runCli(["a.md", "b.html", "--preset", "nope"]);
  assert.equal(preset.code, 2);
  assert.match(preset.stderr, /argument --preset: invalid choice: 'nope' \(choose from 'formal', 'friendly'\)/);

  assert.match((await runCli(["a.md", "b.html", "--font-family", "Comic"])).stderr, /--font-family: invalid choice/);
  for (const value of ["0", "-1", "1.5", "abc", ""]) {
    const result = await runCli(["a.md", "b.html", `--max-text-chars=${value}`]);
    assert.equal(result.code, 2, value);
    assert.match(result.stderr, /argument --max-text-chars: must be a positive integer/);
  }
  assert.equal((await runCli(["a.md", "b.html", "--max-text-chars", "-1"])).code, 2);
});

test("CLI prompts before removing hidden characters", async () => {
  await withTempDir(async (directory) => {
    const source = join(directory, "input.md");
    const destination = join(directory, "output.md");
    await writeFile(source, "Visible\u2066hidden\u2069", "utf8");

    const result = await runCli([source, destination], { tty: true, answer: "yes" });

    assert.equal(result.code, 0);
    assert.match(result.prompts[0] ?? "", /Found 2 suspicious invisible\/control character\(s\)/);
    assert.equal(await readFile(destination, "utf8"), "Visiblehidden\n");

    const declined = await runCli([source, destination], { tty: true, answer: "n" });
    assert.equal(declined.code, 0);
    assert.match(await readFile(destination, "utf8"), /\u2066/);

    const explicit = await runCli([source, destination, "--remove-hidden-characters"], { tty: true });
    assert.equal(explicit.prompts.length, 0);
    assert.equal(await readFile(destination, "utf8"), "Visiblehidden\n");

    const piped = await runCli([source, destination]);
    assert.equal(piped.prompts.length, 0);
    assert.match(await readFile(destination, "utf8"), /\u2066/);
  });
});

test("the prompt returns answers, treats end of input as no, and cancels on Ctrl+C", async () => {
  const ask = (terminal: boolean, feed: (input: PassThrough) => void): Promise<string> => {
    const input = new PassThrough();
    const output = new PassThrough();
    output.resume();
    const answer = createPrompt(input, output, terminal)("Remove? [y/N] ");
    feed(input);
    return answer;
  };

  assert.equal(await ask(false, (input) => input.write("yes\n")), "yes");
  assert.equal(await ask(false, (input) => input.end()), "");
  assert.equal(await ask(true, (input) => input.write("y\r")), "y");
  assert.equal(await ask(true, (input) => input.end()), "");
  await assert.rejects(ask(true, (input) => input.write("\x03")), PromptCancelledError);
});

test("CLI exits with 130 and writes nothing when the prompt is cancelled", async () => {
  await withTempDir(async (directory) => {
    const source = join(directory, "input.md");
    const destination = join(directory, "output.md");
    await writeFile(source, "Visible\u2066hidden\u2069", "utf8");

    const result = await runCli([source, destination], { tty: true, cancel: true });

    assert.equal(result.code, 130);
    assert.match(result.stderr, /Cancelled\./);
    const json = await runCli([source, destination, "--json-errors"], { tty: true, cancel: true });
    assert.equal(json.code, 130);
    assert.equal(json.stdout, "");
    assert.deepEqual(JSON.parse(json.stderr), {
      error: { kind: "cancelled", message: "Cancelled.", exitCode: 130 },
    });
    await assert.rejects(stat(destination), { code: "ENOENT" });
  });
});

test("CLI reports malformed documents concisely", async () => {
  await withTempDir(async (directory) => {
    for (const [name, contents, message] of [
      ["input.pdf", "not a PDF", /Could not read PDF document/],
      ["input.docx", "not a DOCX", /Could not read DOCX document/],
      ["input.odt", "not an ODT", /Could not read ODT document/],
    ] as const) {
      const source = join(directory, name);
      await writeFile(source, contents);

      const result = await runCli([source, join(directory, "output.md")]);

      assert.equal(result.code, 2, name);
      assert.match(result.stderr, message);
      assert.ok(result.stderr.includes(source));
      assert.doesNotMatch(result.stderr, /\n\s+at /);
    }
  });
});

test("CLI reports encrypted PDFs concisely", async () => {
  await withTempDir(async (directory) => {
    const source = join(directory, "encrypted.pdf");
    await writeFile(
      source,
      await makePdf((pdf) => pdf.text("secret"), { userPassword: "secret", ownerPassword: "secret" }),
    );

    const result = await runCli([source, join(directory, "output.md")]);

    assert.equal(result.code, 2);
    assert.match(result.stderr, /encrypted PDFs are not supported/);
    assert.ok(result.stderr.includes(source));
  });
});

test("CLI enforces explicit limits without writing output", async () => {
  await withTempDir(async (directory) => {
    const source = join(directory, "input.md");
    const destination = join(directory, "output.md");
    await writeFile(source, "Resume", "utf8");

    const result = await runCli(["--max-input-bytes", "4", source, destination]);

    assert.equal(result.code, 2);
    assert.match(result.stderr, /maxInputBytes/);
    await assert.rejects(stat(destination), { code: "ENOENT" });

    const archive = join(directory, "input.docx");
    await writeFile(archive, docx(`<w:p><w:r><w:t>${"x".repeat(4000)}</w:t></w:r></w:p>`));
    const bomb = await runCli(["--max-decompressed-bytes", "1000", archive, destination]);
    assert.equal(bomb.code, 2);
    assert.match(bomb.stderr, /maxDecompressedBytes/);

    const totalBomb = await runCli(
      ["--max-total-decompressed-bytes", "1", archive, destination],
    );
    assert.equal(totalBomb.code, 2);
    assert.match(totalBomb.stderr, /maxTotalDecompressedBytes/);
  });
});

test("CLI reports missing files and --debug shows a stack trace", async () => {
  await withTempDir(async (directory) => {
    const missing = await runCli([join(directory, "missing.md"), join(directory, "out.md")]);
    assert.equal(missing.code, 2);
    assert.match(missing.stderr, /ENOENT/);

    const source = join(directory, "input.docx");
    await writeFile(source, "not a DOCX");
    const debug = await runCli(["--debug", source, join(directory, "out.md")]);
    assert.equal(debug.code, 1);
    assert.match(debug.stderr, /DocumentParseError: Could not read DOCX document/);
    assert.match(debug.stderr, /\n\s+at /);
  });
});

test("JSON errors preserve usage, conversion, and debug exit statuses", async () => {
  const usage = await runCli(["--unknown", "--json-errors"]);
  assert.equal(usage.code, 2);
  assert.equal(usage.stdout, "");
  const { error } = JSON.parse(usage.stderr);
  assert.deepEqual(Object.keys(error).sort(), ["exitCode", "kind", "message"]);
  assert.equal(error.kind, "usage");
  assert.equal(error.exitCode, 2);
  assert.match(error.message, /--unknown/);

  await withTempDir(async (directory) => {
    const paths = [join(directory, "missing.md"), join(directory, "out.md")];
    const failure = await runCli(["--json-errors", ...paths]);
    assert.equal(failure.code, 2);
    assert.equal(JSON.parse(failure.stderr).error.kind, "conversion");
    const debug = await runCli(["--json-errors", "--debug", ...paths]);
    assert.equal(debug.code, 1);
    const detail = JSON.parse(debug.stderr).error;
    assert.equal(detail.exitCode, 1);
    assert.match(detail.stack, /ENOENT/);
  });
});

test("stdin and stdout carry only document bytes and honor the input limit", async () => {
  const args = ["--input-format", "MD", "--output-format", ".docx", "-", "-"];
  const input = [Buffer.from("# R\u00e9s"), Buffer.from("um\u00e9")];
  const result = await runCli(args, { tty: true, input });
  assert.equal(result.code, 0);
  assert.deepEqual(result.prompts, []);
  assert.equal(result.stdoutBytes.subarray(0, 2).toString(), "PK");

  const roundTrip = await runCli(
    ["--input-format=docx", "--output-format=md", "-", "-"], { input: [result.stdoutBytes] },
  );
  assert.equal(roundTrip.stdout, "# R\u00e9sum\u00e9\n");
  assert.equal(roundTrip.code, 0);

  const tooLarge = await runCli(["--max-input-bytes", "7", ...args], { input });
  assert.equal(tooLarge.code, 2);
  assert.match(tooLarge.stderr, /maxInputBytes/);
  assert.equal(tooLarge.stdout, "");
  assert.match((await runCli(["-", "output.md"])).stderr, /--input-format is required/);
  assert.match((await runCli(["input.md", "-"])).stderr, /--output-format is required/);
});

test("format overrides replace both path extensions", async () => {
  await withTempDir(async (directory) => {
    const folder = join(directory, "caf\u00e9 docs");
    await mkdir(folder);
    const input = join(folder, "entr\u00e9e.md");
    const output = join(folder, "r\u00e9sultat.txt");
    await writeFile(input, "<h1>Visible</h1>");
    const result = await runCli([input, "--input-format", "HTML", output, "--output-format", "md"]);
    assert.equal(result.code, 0);
    assert.equal(await readFile(output, "utf8"), "# Visible\n");
    assert.equal((await runCli([input, output, "--output-format", "txt"])).code, 2);
  });
});

test("batch preflights name collisions and existing destinations before writing", async () => {
  await withTempDir(async (directory) => {
    const first = join(directory, "first.md");
    const second = join(directory, "second.md");
    const collision = join(directory, "FIRST.txt");
    const firstOutput = join(directory, "first.html");
    const secondOutput = join(directory, "second.html");
    await writeFile(first, "# First");
    await writeFile(second, "# Second");
    await writeFile(collision, "# Collision");
    const args = ["--output-dir", directory, "--output-format", "html"];
    const conflict = await runCli([...args, first, collision]);
    assert.equal(conflict.code, 2);
    assert.match(conflict.stderr, /Batch output name collision/);
    await assert.rejects(stat(firstOutput), { code: "ENOENT" });
    await writeFile(secondOutput, "sentinel");
    const existing = await runCli([...args, first, second]);
    assert.equal(existing.code, 2);
    assert.match(existing.stderr, /Batch output already exists/);
    await assert.rejects(stat(firstOutput), { code: "ENOENT" });
    assert.equal(await readFile(secondOutput, "utf8"), "sentinel");
    await unlink(secondOutput);
    const result = await runCli([...args, first, second]);
    assert.equal(result.code, 0);
    assert.match(await readFile(firstOutput, "utf8"), /First/);
    assert.match(await readFile(secondOutput, "utf8"), /Second/);
  });
});

test("batch keeps completed output and stops before processing later inputs", async () => {
  await withTempDir(async (directory) => {
    const first = join(directory, "first.md");
    const missing = join(directory, "missing.md");
    const last = join(directory, "last.md");
    await writeFile(first, "# First");
    await writeFile(last, "# Last");
    const result = await runCli([
      "--output-dir", directory, "--output-format", "html", "--json-errors", first, missing, last,
    ]);
    assert.equal(result.code, 2);
    const { error } = JSON.parse(result.stderr);
    assert.equal(error.kind, "conversion");
    assert.equal(error.exitCode, 2);
    assert.match(error.message, /missing\.md/);
    assert.deepEqual((await readdir(directory)).filter((name) => name.endsWith(".html")), ["first.html"]);
    assert.match(await readFile(join(directory, "first.html"), "utf8"), /<h1>First<\/h1>/);
  });
});

test("batch reports a denied output directory", {
  skip: process.platform === "win32" && "chmod does not set Windows directory ACLs",
}, async (t) => {
  await withTempDir(async (directory) => {
    const input = join(directory, "input.md");
    const output = join(directory, "output");
    await writeFile(input, "# Input");
    await mkdir(output, { mode: 0o500 });
    try {
      const writable = await access(output, constants.W_OK).then(
        () => true,
        (error) => {
          assert.equal(error.code, "EACCES");
          return false;
        },
      );
      if (writable) {
        t.skip("Current user can write despite directory mode");
        return;
      }
      const result = await runCli(["--output-dir", output, "--output-format", "html", "--json-errors", input]);
      assert.equal(result.code, 2);
      assert.equal(result.stdout, "");
      const { error } = JSON.parse(result.stderr);
      assert.equal(error.kind, "conversion");
      assert.equal(error.exitCode, 2);
      assert.match(error.message, /EACCES/);
      assert.deepEqual(await readdir(output), []);
    } finally {
      await chmod(output, 0o700);
    }
  });
});

test("DOCX streams reject empty and truncated input and keep warnings off stdout", () => {
  const binary = spawnSync(process.execPath, [
    cliEntry, "-", "-", "--input-format", "md", "--output-format", "docx", "--remove-hidden-characters",
  ], { input: "Visible\u2066hidden\u2069", timeout: 20_000 });
  assert.ifError(binary.error);
  assert.equal(binary.status, 0, binary.stderr.toString());
  assert.deepEqual(binary.stdout.subarray(0, 4), Buffer.from([0x50, 0x4b, 3, 4]));
  assert.match(binary.stderr.toString(), /suspicious invisible\/control character/);

  const args = [cliEntry, "-", "-", "--input-format", "docx", "--output-format", "md", "--json-errors"];
  const roundTrip = spawnSync(process.execPath, args, { input: binary.stdout, timeout: 20_000 });
  assert.ifError(roundTrip.error);
  assert.equal(roundTrip.status, 0, roundTrip.stderr.toString());
  assert.equal(roundTrip.stdout.toString(), "Visiblehidden\n");
  for (const input of [Buffer.alloc(0), binary.stdout.subarray(0, binary.stdout.length / 2)]) {
    const invalid = spawnSync(process.execPath, args, { input, timeout: 20_000 });
    assert.ifError(invalid.error);
    assert.equal(invalid.status, 2);
    assert.equal(invalid.stdout.length, 0);
    const { error } = JSON.parse(invalid.stderr.toString());
    assert.equal(error.kind, "conversion");
    assert.equal(error.exitCode, 2);
    assert.match(error.message, /Could not read DOCX/);
  }
});

test("a closed stdout pipe exits nonzero", async () => {
  await withTempDir(async (directory) => {
    const input = join(directory, "input.md");
    await writeFile(input, "document text\n".repeat(8192));
    const child = spawn(process.execPath, [
      cliEntry, input, "-", "--output-format", "md", "--json-errors",
    ], { stdio: ["ignore", "pipe", "pipe"], timeout: 20_000 });
    let stderr = "";
    child.stderr.setEncoding("utf8").on("data", (chunk: string) => { stderr += chunk; });
    const closed = once(child, "close");
    child.stdout.destroy();
    const [code, signal] = await closed;
    assert.equal(signal, null);
    assert.ok(typeof code === "number" && code > 0, stderr);
    assert.match(stderr, /EPIPE|broken pipe/i);
  });
});

test("preview uses the same validated style configuration as conversion", async () => {
  await withTempDir(async (directory) => {
    const config = join(directory, "style.json");
    const input = join(directory, "input.md");
    const output = join(directory, "output.html");
    const style = {
      template: { fontFamily: "Arial", fontSizePt: 12, headingSizePt: 21 },
      colorScheme: { text: "#123456", heading: "#234567", accent: "#345678" },
    };
    await writeFile(config, JSON.stringify(style));
    await writeFile(input, "# Heading");
    const args = ["--config", config];
    const preview = await runCli([...args, "--preview", "-", "--output-format", "html"]);
    assert.equal(preview.code, 0);
    assert.match(preview.stdout, /Theme preview/);
    assert.match(preview.stdout, /#234567/);
    assert.match(preview.stdout, /^<!doctype html>/);
    assert.match(preview.stdout, /<\/html>\n$/);
    assert.equal((await runCli([...args, input, output])).code, 0);
    assert.match(await readFile(output, "utf8"), /#234567/);
    const file = await runCli([...args, "--preview", output, "--color-scheme", "navy"]);
    assert.equal(file.code, 0);
    assert.match(await readFile(output, "utf8"), /#17365d/);
  });
});

test("invalid style files fail before producing output", async () => {
  await withTempDir(async (directory) => {
    const config = join(directory, "style.json");
    const preview = join(directory, "preview.html");
    const args = ["--config", config, "--preview", preview];
    for (const [contents, message] of [
      ["{", /Invalid style configuration/],
      [Buffer.from([0xff]), /Invalid style configuration/],
      ["{}", /must define template or colorScheme/],
      ['{"unknown":true}', /Configuration must be an object/],
      ['{"template":{"fontFamily":"Arial","fontSizePt":true}}', /fontSizePt must be a number/],
      ['{"template":{"fontFamily":"","fontSizePt":11,"headingSizePt":16}}', /fontFamily must be a nonempty string/],
      ['{"colorScheme":{"text":"red","heading":"#234567","accent":"#345678"}}', /six-digit hexadecimal/],
    ] as const) {
      await writeFile(config, contents);
      const result = await runCli(args);
      assert.equal(result.code, 2);
      assert.match(result.stderr, message);
      assert.equal(result.stdout, "");
    }
    await assert.rejects(stat(preview), { code: "ENOENT" });
  });
});

test("file-to-stdout and stdin-to-file work independently", async () => {
  await withTempDir(async (directory) => {
    const input = join(directory, "input.md");
    const output = join(directory, "output.html");
    await writeFile(input, "# From disk");
    const fromFile = await runCli([input, "-", "--output-format", "md"]);
    assert.equal(fromFile.code, 0);
    assert.equal(fromFile.stdout, "# From disk\n");
    const fromStream = await runCli(["-", output, "--input-format", "md"], {
      input: [Buffer.from("# From stdin")],
    });
    assert.equal(fromStream.code, 0);
    assert.match(await readFile(output, "utf8"), /<h1>From stdin<\/h1>/);
  });
});
