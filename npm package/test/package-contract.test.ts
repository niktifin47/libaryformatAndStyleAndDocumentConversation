import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const packageRoot = fileURLToPath(new URL("../", import.meta.url));
const npmCli = process.env.npm_execpath;

test("the packed package exposes the supported consumer API and CLI", async () => {
  assert.ok(npmCli, "npm_execpath must identify the npm CLI during npm test");
  const temporary = await mkdtemp(join(tmpdir(), "api-format-fix-package-"));
  try {
    const { version } = JSON.parse(
      await readFile(join(packageRoot, "package.json"), "utf8"),
    ) as { version: string };
    const packed = spawnSync(
      process.execPath,
      [npmCli, "pack", "--json", "--pack-destination", temporary],
      { cwd: packageRoot, encoding: "utf8" },
    );
    assert.equal(packed.status, 0, packed.stderr);
    const metadata = JSON.parse(packed.stdout) as Array<{ filename: string }>;
    assert.equal(metadata.length, 1);
    const filename = metadata[0]?.filename;
    assert.ok(filename);

    await writeFile(join(temporary, "package.json"), '{"private":true}\n');
    const install = spawnSync(
      process.execPath,
      [
        npmCli,
        "install",
        "--no-audit",
        "--no-fund",
        "--ignore-scripts",
        "--no-save",
        join(temporary, filename),
      ],
      { cwd: temporary, encoding: "utf8" },
    );
    assert.equal(install.status, 0, install.stderr);

    const contract = spawnSync(
      process.execPath,
      [
        "--input-type=module",
        "-e",
        'const api = await import("@niktifin42/api-format-fix");' +
          `const expected = ${JSON.stringify([
            "ApiFormatFixError",
            "COLOR_SCHEMES",
            "DocumentParseError",
            "FONT_FAMILIES",
            "InvalidOptionError",
            "MissingDependencyError",
            "OklchColor",
            "OklchPalette",
            "PRESETS",
            "ResourceLimitError",
            "SUPPORTED_INPUT_FORMATS",
            "SUPPORTED_OUTPUT_FORMATS",
            "UnsupportedFormatError",
            "VERSION",
            "formatContent",
            "formatFile",
            "getFormatCapabilities",
            "inspectDocument",
            "inspectFile",
            "parseHtml",
            "parseMarkdown",
            "parseRst",
            "parseTex",
            "removeSuspiciousCharacters",
            "renderDocument",
          ].sort())};` +
          "if (JSON.stringify(Object.keys(api).sort()) !== JSON.stringify(expected)) process.exit(2);" +
          "const html = await api.formatContent('# Consumer', 'md', 'html');" +
          "if (!html.includes('<h1>Consumer</h1>')) process.exit(3);",
      ],
      { cwd: temporary, encoding: "utf8" },
    );
    assert.equal(contract.status, 0, contract.stderr);

    const cli = spawnSync(
      process.execPath,
      [npmCli, "exec", "--", "api-format-fix", "--version"],
      {
        cwd: temporary,
        encoding: "utf8",
      },
    );
    assert.equal(cli.status, 0, cli.stderr);
    assert.equal(cli.stdout.trim(), `api-format-fix ${version}`);
  } finally {
    await rm(temporary, { recursive: true, force: true });
  }
});
