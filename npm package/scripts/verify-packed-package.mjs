import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const packageRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const packageJson = JSON.parse(await readFile(join(packageRoot, "package.json"), "utf8"));
const npmCli = process.env.npm_execpath;

if (!npmCli) {
  throw new Error("Run the packed-package verifier with `npm run test:packed`.");
}

const mainEntry = resolve(packageRoot, packageJson.main);
const typeEntry = packageJson.exports?.["."]?.types;
if (!existsSync(mainEntry) || !typeEntry || !existsSync(resolve(packageRoot, typeEntry))) {
  throw new Error("Build the package before running the packed-package verifier.");
}

function cleanEnvironment() {
  const environment = { ...process.env };
  delete environment.NODE_PATH;
  delete environment.NODE_OPTIONS;
  return environment;
}

function runNode(args, cwd, label) {
  const result = spawnSync(process.execPath, args, {
    cwd,
    encoding: "utf8",
    env: cleanEnvironment(),
    timeout: 120_000,
  });
  if (result.error) {
    throw new Error(`${label} could not run: ${result.error.message}`, { cause: result.error });
  }
  if (result.status !== 0) {
    throw new Error(`${label} failed (${result.status}).\n${result.stdout}\n${result.stderr}`);
  }
  return result;
}

function runNpm(args, cwd, label) {
  return runNode([npmCli, ...args], cwd, label);
}

const workspace = await mkdtemp(join(tmpdir(), "api-format-fix-packed-"));
try {
  const packDirectory = join(workspace, "pack");
  const consumerDirectory = join(workspace, "consumer");
  await mkdir(packDirectory);
  await mkdir(consumerDirectory);
  await writeFile(
    join(consumerDirectory, "package.json"),
    JSON.stringify({ private: true, type: "module" }),
  );

  const packed = JSON.parse(
    runNpm(
      ["pack", "--ignore-scripts", "--json", "--pack-destination", packDirectory],
      packageRoot,
      "npm pack",
    ).stdout,
  );
  assert.equal(packed.length, 1, "npm pack should produce exactly one tarball");
  assert.equal(packed[0].name, packageJson.name);
  assert.equal(packed[0].version, packageJson.version);

  const packedFiles = new Set(packed[0].files.map(({ path }) => path));
  for (const path of [
    "package.json",
    "README.md",
    "LICENSE",
    packageJson.main.replace(/^\.\//, ""),
    typeEntry.replace(/^\.\//, ""),
  ]) {
    assert.ok(packedFiles.has(path), `Packed tarball is missing ${path}`);
  }

  const tarball = join(packDirectory, packed[0].filename);
  assert.ok(existsSync(tarball), "npm pack did not create its reported tarball");
  runNpm(
    ["install", "--ignore-scripts", "--no-audit", "--no-fund", "--no-save", tarball],
    consumerDirectory,
    "install packed tarball",
  );

  const consumerScript = `
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { formatContent, getFormatCapabilities } from ${JSON.stringify(packageJson.name)};

const packageJsonSpecifier = ${JSON.stringify(`${packageJson.name}/package.json`)};
const packageJsonUrl = import.meta.resolve(packageJsonSpecifier);
const installedPackageJsonPath = fileURLToPath(packageJsonUrl);
const installedRoot = dirname(installedPackageJsonPath);
const expectedRoot = resolve("node_modules", ...${JSON.stringify(packageJson.name)}.split("/"));
assert.equal(installedRoot, expectedRoot, "Import resolved outside the temporary consumer");

const installedPackage = JSON.parse(await readFile(installedPackageJsonPath, "utf8"));
assert.equal(installedPackage.version, ${JSON.stringify(packageJson.version)});
assert.equal(
  resolve(fileURLToPath(import.meta.resolve(${JSON.stringify(packageJson.name)}))),
  resolve(installedRoot, installedPackage.exports["."].default),
);
assert.ok(existsSync(resolve(installedRoot, installedPackage.exports["."].types)));
assert.equal(getFormatCapabilities()[".html"].canWrite, true);

const html = await formatContent("# Packed consumer", "md", "html");
assert.ok(html.includes("<h1>Packed consumer</h1>"), html);

const cliPath = resolve(installedRoot, installedPackage.bin["api-format-fix"]);
const cli = spawnSync(process.execPath, [cliPath, "--version"], {
  cwd: process.cwd(),
  encoding: "utf8",
});
assert.ifError(cli.error);
assert.equal(cli.status, 0, cli.stderr);
assert.equal(cli.stdout.trim(), "api-format-fix ${packageJson.version}");
console.log("Packed package imports, types, conversion, and CLI passed.");
`;
  const smokePath = join(consumerDirectory, "verify-package.mjs");
  await writeFile(smokePath, consumerScript);
  runNode([smokePath], consumerDirectory, "packed consumer smoke test");
  console.log(`Verified packed ${packageJson.name}@${packageJson.version}.`);
} finally {
  await rm(workspace, { recursive: true, force: true });
}
