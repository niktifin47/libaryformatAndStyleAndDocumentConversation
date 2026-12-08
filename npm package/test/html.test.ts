import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { formatContent } from "../src/index.ts";

const fixtures = new URL("../../test-fixtures/", import.meta.url);

test("HTML output matches the shared escaping snapshot", async () => {
  const source = (
    await readFile(fileURLToPath(new URL("html-escaping.md", fixtures)), "utf8")
  ).trim();
  const expected = (await readFile(
    fileURLToPath(new URL("html-escaping.golden.html", fixtures)),
    "utf8",
  )).replace(/\r\n/g, "\n");

  assert.equal(await formatContent(source, ".md", ".html"), expected);
});
