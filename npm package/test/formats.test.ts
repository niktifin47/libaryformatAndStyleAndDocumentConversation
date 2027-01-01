import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { unzipSync, strFromU8, zipSync } from "fflate";
import type { Zippable } from "fflate";
import { getDocument } from "pdfjs-dist/legacy/build/pdf.mjs";
import { SaxesParser } from "saxes";

import {
  DocumentParseError,
  InvalidOptionError,
  MissingDependencyError,
  ResourceLimitError,
  getFormatCapabilities,
  formatContent,
  formatFile,
  inspectDocument,
  parseMarkdown,
} from "../src/index.ts";
import { normalizePdfDataUrl } from "../src/readers/pdf.ts";
import {
  blockPackages,
  docx,
  makePdf,
  odt,
  standardFontDataUrl,
  withTempDir,
  zip,
} from "./helpers.ts";

const encode = (text: string): Uint8Array => new TextEncoder().encode(text);
const support = (name: string): string => new URL(`./support/${name}`, import.meta.url).href;
const WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const run = (text: string, extra = ""): string => `<w:r>${extra}<w:t xml:space="preserve">${text}</w:t></w:r>`;
const paragraph = (inner: string, properties = ""): string =>
  `<w:p>${properties && `<w:pPr>${properties}</w:pPr>`}${inner}</w:p>`;

interface HostileInputs {
  readonly maxZipCompressionRatio: number;
  readonly compressionPayloadRepeat: number;
  readonly zipRatioBoundaryPayloadSize: number;
  readonly zipRatioBoundaryCompressedBytes: number;
  readonly maxXmlNestingDepth: number;
  readonly xmlNestingDepth: number;
  readonly maxHtmlNestingDepth: number;
  readonly htmlNestingDepth: number;
  readonly maxRtfGroupDepth: number;
  readonly rtfGroupDepth: number;
  readonly maxRtfControlWordLength: number;
  readonly overlongRtfControlWord: string;
  readonly pdfStressPageCount: number;
  readonly pdfStressTextCharsPerPage: number;
}

interface CrossPlatformContract {
  readonly conversions: readonly {
    readonly name: string;
    readonly inputFormat: string;
    readonly outputFormat: string;
    readonly input: string;
    readonly expected: string;
  }[];
  readonly malformedInputs: readonly {
    readonly name: string;
    readonly inputFormat: string;
    readonly bytes: readonly number[];
    readonly diagnosticPrefix: string;
  }[];
  readonly docxWhitespace: { readonly xml: string; readonly expected: string };
  readonly hiddenCharacters: {
    readonly input: string;
    readonly findings: readonly {
      readonly blockIndex: number;
      readonly offset: number;
      readonly codepoint: string;
    }[];
    readonly cleaned: string;
  };
  readonly sharedCapabilities: readonly {
    readonly extension: string;
    readonly canRead: boolean;
    readonly canWrite: boolean;
  }[];
  readonly resourceLimits: readonly {
    readonly pythonName: string;
    readonly nodeName:
      | "maxInputBytes"
      | "maxPdfPages"
      | "maxTextChars"
      | "maxDecompressedBytes"
      | "maxTotalDecompressedBytes";
    readonly unit: string;
  }[];
  readonly rtfCases: readonly {
    readonly name: string;
    readonly input: string;
    readonly expected: string;
  }[];
  readonly androidExcludedInputs: readonly string[];
}

async function hostileInputs(): Promise<HostileInputs> {
  const contents = await readFile(
    fileURLToPath(new URL("../../test-fixtures/hostile-inputs.json", import.meta.url)),
    "utf8",
  );
  return JSON.parse(contents) as HostileInputs;
}

async function crossPlatformContract(): Promise<CrossPlatformContract> {
  const contents = await readFile(
    fileURLToPath(new URL("../../test-fixtures/cross-platform-contract.json", import.meta.url)),
    "utf8",
  );
  return JSON.parse(contents) as CrossPlatformContract;
}

async function elapsed(operation: () => Promise<unknown>): Promise<number> {
  const started = performance.now();
  await operation().catch(() => undefined);
  return performance.now() - started;
}

test("shared conversion fixtures match expected Markdown", async () => {
  const contract = await crossPlatformContract();

  for (const fixture of contract.conversions) {
    for (const input of [fixture.input, encode(fixture.input)]) {
      assert.equal(
        await formatContent(input, fixture.inputFormat, fixture.outputFormat),
        fixture.expected,
        fixture.name,
      );
    }
  }
});

test("shared malformed inputs report parse errors", async () => {
  const { malformedInputs } = await crossPlatformContract();
  for (const fixture of malformedInputs) {
    await assert.rejects(
      formatContent(Uint8Array.from(fixture.bytes), fixture.inputFormat, ".md"),
      (error) => error instanceof DocumentParseError && error.message.startsWith(fixture.diagnosticPrefix),
      fixture.name,
    );
  }
});

test("shared hidden characters are reported and only removed on request", async () => {
  const { hiddenCharacters: fixture } = await crossPlatformContract();
  assert.deepEqual(
    inspectDocument(parseMarkdown(fixture.input)).map(({ blockIndex, offset, codepoint }) =>
      ({ blockIndex, offset, codepoint }),
    ),
    fixture.findings,
  );
  assert.equal(await formatContent(fixture.input, ".md", ".md"), fixture.input + "\n");
  assert.equal(
    await formatContent(fixture.input, ".md", ".md", { removeHiddenCharacters: true }),
    fixture.cleaned,
  );
});

test("shared format capabilities match the cross-platform contract", async () => {
  const contract = await crossPlatformContract();
  const capabilities = getFormatCapabilities();

  for (const expected of contract.sharedCapabilities) {
    const actual = capabilities[expected.extension];
    assert.ok(actual, `Missing capability for ${expected.extension}`);
    assert.equal(actual.canRead, expected.canRead, expected.extension);
    assert.equal(actual.canWrite, expected.canWrite, expected.extension);
  }
});

test("resource-limit fields reject invalid values with aligned messages", async () => {
  const contract = await crossPlatformContract();

  for (const field of contract.resourceLimits) {
    await assert.rejects(
      formatContent("text", ".md", ".md", {
        resourceLimits: { [field.nodeName]: 0 },
      }),
      (error) =>
        error instanceof InvalidOptionError &&
        error.message === `${field.nodeName} must be a positive integer when set.`,
    );
  }
});

test("RTF paragraph and unknown-codepage behavior matches Python", async () => {
  const contract = await crossPlatformContract();

  for (const fixture of contract.rtfCases) {
    assert.equal(
      await formatContent(encode(fixture.input), ".rtf", ".md"),
      fixture.expected,
      fixture.name,
    );
  }
});

interface ExtractionFidelity {
  readonly docxEntries: Record<string, string | readonly string[]>;
  readonly docxMarkdown: { readonly npmAndAndroid: string };
  readonly odtEntries: Record<string, string>;
  readonly odtMarkdown: string;
  readonly rtfInput: string;
  readonly rtfMarkdown: string;
  readonly pdfLines: readonly string[];
  readonly pdfWords: readonly string[];
}

test("shared extraction fidelity fixtures", async (t) => {
  const fixture = JSON.parse(await readFile(
    new URL("../../test-fixtures/extraction-fidelity.json", import.meta.url), "utf8",
  )) as ExtractionFidelity;

  await t.test("DOCX lists, table order, body scope, revisions, and links", async () => {
    const source = zip(Object.fromEntries(
      Object.entries(fixture.docxEntries).map(([name, text]) => [
        name, typeof text === "string" ? text : text.join("\n"),
      ]),
    ));
    assert.equal(await formatContent(source, ".docx", ".md"), fixture.docxMarkdown.npmAndAndroid);
    const html = await formatContent(source, ".docx", ".html");
    assert.match(html, /<p>Visible link label<\/p>/);
    assert.doesNotMatch(html, /\bhref\s*=/i);
  });
  await t.test("ODT whitespace and paragraph order", async () => {
    assert.equal(await formatContent(zip(fixture.odtEntries), ".odt", ".md"), fixture.odtMarkdown);
  });
  await t.test("RTF Unicode and group-scoped fallback lengths", async () => {
    assert.equal(
      await formatContent(encode(fixture.rtfInput), ".rtf", ".md"), fixture.rtfMarkdown,
    );
  });
  await t.test("PDF column text follows stream order in the sample", async () => {
    const markdown = await formatContent(encode(fixture.pdfLines.join("\n")), ".pdf", ".md");
    assert.deepEqual(markdown.trim().split(/\s+/), fixture.pdfWords);
  });
});

// --- DOCX ---

test("shared DOCX fixture preserves text tabs and breaks only", async () => {
  const { docxWhitespace: fixture } = await crossPlatformContract();
  const xml = await readFile(new URL(`../../test-fixtures/${fixture.xml}`, import.meta.url), "utf8");
  assert.equal(await formatContent(zip({ "word/document.xml": xml }), ".docx", ".md"), fixture.expected);
});

test("DOCX output round-trips headings, lists, and styles", async () => {
  const source = "# Summary\n\nBody text.\n\n- First item\n\n1. One\n2. Two";

  const bytes = await formatContent(source, ".md", ".docx", { preset: "friendly" });

  assert.ok(bytes instanceof Uint8Array);
  assert.deepEqual([...bytes.subarray(0, 2)], [0x50, 0x4b]);
  assert.equal(
    await formatContent(bytes, ".docx", ".md"),
    "# Summary\n\nBody text\\.\n\n- First item\n\n1. One\n2. Two\n",
  );
  const html = await formatContent(bytes, ".docx", ".html");
  assert.match(html, /<h1>Summary<\/h1>/);
  assert.match(html, /<li>First item<\/li>/);
});

test("DOCX headings and lists round-trip through DOCX and HTML", async () => {
  const source = (
    await readFile(
      fileURLToPath(new URL("../../test-fixtures/docx-roundtrip.md", import.meta.url)),
      "utf8",
    )
  ).replace(/\r\n/g, "\n");
  const first = await formatContent(source, ".md", ".docx");
  const second = await formatContent(first, ".docx", ".docx");

  assert.equal(await formatContent(second, ".docx", ".md"), source.replace(/\r\n/g, "\n"));
  const html = await formatContent(second, ".docx", ".html");
  assert.match(html, /<h1>Summary<\/h1>/);
  assert.match(html, /<ul>\s*<li>Bullet item<\/li>\s*<\/ul>/);
  assert.match(html, /<ol>\s*<li>First item<\/li>\s*<li>Second item<\/li>\s*<\/ol>/);
});

test("DOCX input extracts simple table cells in row order as paragraphs", async () => {
  const source = docx(
    `<w:tbl><w:tr><w:tc>${paragraph(run("Name"))}</w:tc><w:tc>${paragraph(run("Role"))}</w:tc></w:tr>` +
      `<w:tr><w:tc>${paragraph(run("Ada"))}</w:tc><w:tc>${paragraph(run("Engineer"))}</w:tc></w:tr></w:tbl>`,
  );

  assert.equal(await formatContent(source, ".docx", ".md"), "Name\n\nRole\n\nAda\n\nEngineer\n");
});

test("DOCX input omits image alt text while preserving surrounding paragraphs", async () => {
  const image =
    '<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">' +
    '<wp:docPr id="1" name="image" descr="Hidden alt text"/></wp:inline></w:drawing></w:r></w:p>';
  const source = docx(`${paragraph(run("Before"))}${image}${paragraph(run("After"))}`);

  assert.equal(await formatContent(source, ".docx", ".md"), "Before\n\nAfter\n");
});

test("Non-Markdown input escapes markup punctuation in Markdown output", async () => {
  const sourceText = (
    await readFile(
      fileURLToPath(new URL("../../test-fixtures/markdown-escaping.txt", import.meta.url)),
      "utf8",
    )
  ).trim();
  const xmlText = sourceText.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const source = docx(paragraph(run(xmlText)));
  const expected = "\\*literal\\* \\<tag\\> \\& value\n";

  assert.equal(await formatContent(source, ".docx", ".md"), expected);
  assert.equal(await formatContent("*intentional*", ".md", ".md"), "*intentional*\n");

  await withTempDir(async (directory) => {
    const inputPath = join(directory, "source.docx");
    const outputPath = join(directory, "source.md");
    await writeFile(inputPath, source);
    await formatFile(inputPath, outputPath);
    assert.equal(await readFile(outputPath, "utf8"), expected);

    const uploadPath = join(directory, "upload.md");
    await writeFile(uploadPath, source);
    await formatFile(uploadPath, outputPath, { inputFormat: ".docx" });
    assert.equal(await readFile(outputPath, "utf8"), expected);
  });
});

test("international text survives text, HTML, and DOCX in logical order", async () => {
  const contents = await readFile(
    fileURLToPath(new URL("../../test-fixtures/unicode-sequences.json", import.meta.url)),
    "utf8",
  );
  const cases: Record<string, string> = JSON.parse(contents);

  for (const [label, text] of Object.entries(cases)) {
    const source = Buffer.from(text, "utf8");
    assert.equal(await formatContent(source, ".txt", ".md"), `${text}\n`, label);
    assert.ok((await formatContent(source, ".txt", ".html")).includes(`<p>${text}</p>`), label);
    const docx = await formatContent(source, ".txt", ".docx");
    assert.equal(await formatContent(docx, ".docx", ".md"), `${text}\n`, label);
  }
});

test("DOCX output is well-formed, styled, and restarts each ordered list", async () => {
  const bytes = await formatContent("1. A\n2. B\n\nBreak\n\n1. C", ".md", ".docx", {
    preset: "friendly",
    colorScheme: "navy",
    fontFamily: "Inter",
  });

  const parts = unzipSync(bytes);
  assert.deepEqual(Object.keys(parts), [
    "[Content_Types].xml",
    "_rels/.rels",
    "word/document.xml",
    "word/styles.xml",
    "word/numbering.xml",
    "word/_rels/document.xml.rels",
  ]);
  for (const [name, content] of Object.entries(parts)) {
    assert.doesNotThrow(() => new SaxesParser({ xmlns: true }).write(strFromU8(content)).close(), name);
  }
  const body = strFromU8(parts["word/document.xml"] as Uint8Array);
  assert.deepEqual([...body.matchAll(/<w:numId w:val="(\d+)"\/>/g)].map((match) => match[1]), ["2", "2", "3"]);
  const styles = strFromU8(parts["word/styles.xml"] as Uint8Array);
  assert.match(styles, /w:ascii="Inter"/);
  assert.match(styles, /w:color w:val="17365D"/);
});

test("DOCX output preserves custom font family, size, and text colors", async () => {
  const bytes = await formatContent("# Heading\n\n**Strong**", ".md", ".docx", {
    preset: {
      name: "custom",
      fontFamily: "Inter",
      fontSizePt: 12.5,
      headingSizePt: 18,
      colorScheme: "custom",
    },
    colorScheme: {
      name: "custom",
      text: "#112233",
      heading: "#445566",
      accent: "#778899",
    },
  });
  const parts = unzipSync(bytes);
  const styles = strFromU8(parts["word/styles.xml"] as Uint8Array);
  const body = strFromU8(parts["word/document.xml"] as Uint8Array);

  assert.match(styles, /w:ascii="Inter"/);
  assert.match(styles, /<w:color w:val="112233"\/><w:sz w:val="25"/);
  assert.match(styles, /<w:color w:val="445566"\/><w:sz w:val="36"/);
  assert.match(body, /<w:b\/><w:color w:val="778899"\/>/);
});

test("DOCX output is reproducible and replaces characters XML cannot hold", async () => {
  const first = await formatContent("A\u0001B\ud800C & <script>alert(1)</script>\ttab", ".md", ".docx");
  const second = await formatContent("A\u0001B\ud800C & <script>alert(1)</script>\ttab", ".md", ".docx");

  assert.deepEqual(first, second);
  const body = strFromU8(unzipSync(first)["word/document.xml"] as Uint8Array);
  assert.match(body, /A\ufffdB\ufffdC &amp; &lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(body, /<script\b/i);
  assert.match(body, /<w:tab\/>/);
  assert.equal(
    await formatContent(first, ".docx", ".md"),
    "A\ufffdB\ufffdC \\& \\<script\\>alert\\(1\\)\\<\\/script\\>\ttab\n",
  );
});

test("DOCX output bytes do not depend on the time zone", () => {
  const hashes = ["UTC", "America/New_York", "Asia/Tokyo", "Pacific/Kiritimati", "Etc/GMT+12"].map((zone) => {
    const result = spawnSync(process.execPath, [fileURLToPath(support("docx-hash.ts"))], {
      env: { ...process.env, TZ: zone },
      encoding: "utf8",
    });
    assert.equal(result.status, 0, result.stderr);
    return result.stdout.trim();
  });

  assert.equal(new Set(hashes).size, 1, `hashes differ: ${hashes.join(", ")}`);
});

test("DOCX split runs preserve Unicode and HTML is escaped", async () => {
  const bytes = docx(paragraph(run("caf\u00e9 ") + run("&lt;script&gt;alert(1)&lt;/script&gt;")));

  const rendered = await formatContent(bytes, ".docx", ".html");

  assert.match(rendered, /<p>café &lt;script&gt;alert\(1\)&lt;\/script&gt;<\/p>/);
  assert.doesNotMatch(rendered, /<script\b/i);
});

test("DOCX styles map to headings and lists", async () => {
  const styles =
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>' +
    '<w:style w:type="paragraph" w:styleId="H2"><w:name w:val="heading 2"/></w:style>' +
    '<w:style w:type="paragraph" w:styleId="Bullets"><w:name w:val="List Bullet"/></w:style>' +
    '<w:style w:type="character" w:styleId="Strong"><w:name w:val="heading 9"/></w:style>';
  const bytes = docx(
    paragraph(run("Section"), '<w:pStyle w:val="H2"/>') +
      paragraph(run("Item"), '<w:pStyle w:val="Bullets"/>') +
      paragraph(run("Numbered"), '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="4"/></w:numPr>') +
      paragraph(run("Heading10"), '<w:pStyle w:val="Heading10"/>') +
      paragraph(run("Plain")) +
      paragraph(run("   ")),
    styles,
  );

  assert.equal(
    await formatContent(bytes, ".docx", ".md"),
    "## Section\n\n- Item\n- Numbered\n\n###### Heading10\n\nPlain\n",
  );
});

test("DOCX numbering preserves ordered, bulleted, and restarted lists", async () => {
  const numbering =
    `<w:numbering xmlns:w="${WORD_NS}">` +
    '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>' +
    '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>' +
    '<w:num w:numId="7"><w:abstractNumId w:val="0"/></w:num>' +
    '<w:num w:numId="8"><w:abstractNumId w:val="1"/></w:num>' +
    '<w:num w:numId="9"><w:abstractNumId w:val="0"/></w:num>' +
    '<w:num w:numId="10"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="4"/>' +
    '<w:lvl w:ilvl="0"><w:start w:val="2"/><w:numFmt w:val="decimal"/></w:lvl></w:lvlOverride></w:num>' +
    '<w:num w:numId="11"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="1">' +
    '<w:lvl w:ilvl="1"><w:start w:val="7"/><w:numFmt w:val="decimal"/></w:lvl></w:lvlOverride></w:num>' +
    "</w:numbering>";
  const numberedItem = (text: string, numberId: number, level = 0): string =>
    paragraph(
      run(text),
      `<w:numPr><w:ilvl w:val="${level}"/><w:numId w:val="${numberId}"/></w:numPr>`,
    );
  const bytes = docx(
    numberedItem("First", 7) +
      numberedItem("Second", 7) +
      numberedItem("Bullet", 8) +
      numberedItem("Restarted", 9) +
      numberedItem("Started at four", 10) +
      numberedItem("Nested level starts at seven", 11, 1),
    undefined,
    numbering,
  );
  const markdown = await formatContent(bytes, ".docx", ".md");
  assert.equal(
    markdown,
    "1. First\n2. Second\n\n- Bullet\n\n1. Restarted\n\n4. Started at four\n\n7. Nested level starts at seven\n",
  );
  assert.equal(await formatContent(bytes, ".docx", ".md", { removeHiddenCharacters: true }), markdown);
  const html = await formatContent(bytes, ".docx", ".html");
  assert.match(html, /<ol>\s*<li>First<\/li>\s*<li>Second<\/li>\s*<\/ol>/);
  assert.match(html, /<ul>\s*<li>Bullet<\/li>\s*<\/ul>/);
  assert.match(html, /<ol>\s*<li>Restarted<\/li>\s*<\/ol>/);
  assert.match(html, /<ol start="4">\s*<li>Started at four<\/li>\s*<\/ol>/);

  const renderedDocx = await formatContent(bytes, ".docx", ".docx");
  assert.equal(await formatContent(renderedDocx, ".docx", ".md"), markdown);
  const pdf = await formatContent(bytes, ".docx", ".pdf");
  const loading = getDocument({ data: new Uint8Array(pdf), standardFontDataUrl });
  const pdfDocument = await loading.promise;
  try {
    const pdfText = (await pdfDocument.getPage(1)).getTextContent();
    const content = (await pdfText).items.map((item) => "str" in item ? item.str : "").join("");
    assert.match(content, /1\. Restarted/);
    assert.match(content, /4\. Started at four/);
  } finally {
    await loading.destroy();
  }
});

test("DOCX text keeps tabs and breaks but not tab stops, text boxes, or deleted text", async () => {
  const bytes = docx(
    paragraph(
      run("A") + "<w:r><w:tab/><w:t>B</w:t><w:br/><w:t>C</w:t><w:br w:type=\"page\"/><w:noBreakHyphen/><w:cr/><w:t>D</w:t></w:r>",
      '<w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs>',
    ) +
      paragraph(
        run("Anchor") +
          "<w:r><w:pict><w:txbxContent><w:p><w:r><w:t>BoxText</w:t></w:r></w:p></w:txbxContent></w:pict></w:r>" +
          "<w:del><w:r><w:delText>Removed</w:delText></w:r></w:del>",
      ) +
      "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>",
  );

  const { readDocx } = await import("../src/readers/docx.ts");

  assert.deepEqual(
    readDocx(bytes).blocks.map((block) => block.text),
    ["A\tB\nC-\nD", "Anchor", "Cell"],
  );
});

test("malformed DOCX files have concise format errors", async () => {
  await assert.rejects(
    formatContent(encode("not a DOCX"), ".docx", ".md"),
    (error) => error instanceof DocumentParseError && /^Could not read DOCX document/.test(error.message),
  );
  await assert.rejects(
    formatContent(docx(paragraph(run("Document text"))).slice(0, -22), ".docx", ".md"),
    (error) => error instanceof DocumentParseError && /^Could not read DOCX document/.test(error.message),
  );
  await assert.rejects(
    formatContent(docx("<w:p>"), ".docx", ".md"),
    /Could not read DOCX document/,
  );
  await assert.rejects(
    formatContent(
      zip({
        "word/document.xml":
          `<?xml version="1.0"?><!DOCTYPE w:document [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>` +
          `<w:document xmlns:w="${WORD_NS}"><w:body><w:p><w:r><w:t>&b;</w:t></w:r></w:p></w:body></w:document>`,
      }),
      ".docx",
      ".md",
    ),
    (error) => error instanceof DocumentParseError && /^Could not read DOCX document/.test(error.message),
  );
  await assert.rejects(
    formatContent(zip({ "other.xml": "<a/>" }), ".docx", ".md"),
    /missing word\/document\.xml/,
  );
});

test("malformed and truncated package XML reports format errors", async () => {
  const document = strFromU8(unzipSync(docx(paragraph(run("text"))))["word/document.xml"]!);
  for (const broken of ["<broken", "<root><child>"]) {
    for (const part of ["word/document.xml", "word/styles.xml", "word/numbering.xml"]) {
      const entries: Record<string, string> = { "word/document.xml": document, [part]: broken };
      await assert.rejects(
        formatContent(zip(entries), ".docx", ".md"),
        (error) => error instanceof DocumentParseError && /Could not read DOCX document/.test(error.message),
      );
    }
    await assert.rejects(
      formatContent(zip({ "content.xml": broken }), ".odt", ".md"),
      (error) => error instanceof DocumentParseError && /Could not read ODT document/.test(error.message),
    );
  }
});

test("truncated compressed document entries report format errors", async () => {
  for (const [suffix, part, source] of [
    [".docx", "word/document.xml", docx(paragraph(run("text")))],
    [".odt", "content.xml", odt("<text:p>text</text:p>")],
  ] as const) {
    assert.equal(await formatContent(source, suffix, ".md"), "text\n");
    const original = new DataView(source.buffer, source.byteOffset, source.byteLength);
    const end = source.length - 22;
    const directory = original.getUint32(end + 16, true);
    let cursor = directory;
    let removed = -1;
    while (cursor < end) {
      assert.equal(original.getUint32(cursor, true), 0x02014b50);
      const nameLength = original.getUint16(cursor + 28, true);
      const extraLength = original.getUint16(cursor + 30, true);
      const commentLength = original.getUint16(cursor + 32, true);
      const name = new TextDecoder().decode(source.subarray(cursor + 46, cursor + 46 + nameLength));
      if (name === part) {
        const local = original.getUint32(cursor + 42, true);
        const start = local + 30 + original.getUint16(local + 26, true) + original.getUint16(local + 28, true);
        removed = start + original.getUint32(cursor + 20, true) - 1;
      }
      cursor += 46 + nameLength + extraLength + commentLength;
    }
    assert.ok(removed >= 0);
    const truncated = new Uint8Array(source.length - 1);
    truncated.set(source.subarray(0, removed));
    truncated.set(source.subarray(removed + 1), removed);
    const modified = new DataView(truncated.buffer);
    cursor = directory - 1;
    while (cursor < end - 1) {
      const local = modified.getUint32(cursor + 42, true);
      if (local > removed) modified.setUint32(cursor + 42, local - 1, true);
      cursor += 46 + modified.getUint16(cursor + 28, true) +
        modified.getUint16(cursor + 30, true) + modified.getUint16(cursor + 32, true);
    }
    assert.equal(cursor, end - 1);
    modified.setUint32(end - 1 + 16, directory - 1, true);
    await assert.rejects(formatContent(truncated, suffix, ".md"), DocumentParseError);
  }
});

test("duplicate document entries currently use the last entry", async () => {
  for (const [suffix, part, firstPackage, secondPackage] of [
    [".docx", "word/document.xml", docx(paragraph(run("first"))), docx(paragraph(run("second")))],
    [".odt", "content.xml", odt("<text:p>first</text:p>"), odt("<text:p>second</text:p>")],
  ] as const) {
    const first = strFromU8(unzipSync(firstPackage)[part]!);
    const second = strFromU8(unzipSync(secondPackage)[part]!);
    const aliasName = part.slice(0, -1) + "2";
    const bytes = zip({ [aliasName]: first, [part]: second });
    const alias = encode(aliasName);
    const name = encode(part);
    let replacements = 0;
    for (let offset = 0; offset <= bytes.length - alias.length; offset++) {
      if (alias.every((value, index) => bytes[offset + index] === value)) {
        bytes.set(name, offset);
        replacements++;
      }
    }
    assert.equal(replacements, 2);
    assert.equal(await formatContent(bytes, suffix, ".md"), "second\n");
  }
});

test("deeply nested XML is rejected quickly instead of parsing in quadratic time", async () => {
  const corpus = await hostileInputs();
  const depth = corpus.xmlNestingDepth;
  const nestedDocx = docx("<w:p>".repeat(depth) + "</w:p>".repeat(depth));
  const nestedOdt = odt("<text:span>".repeat(depth) + "</text:span>".repeat(depth));

  for (const [bytes, format] of [[nestedDocx, ".docx"], [nestedOdt, ".odt"]] as const) {
    const time = await elapsed(() =>
      assert.rejects(
        formatContent(bytes, format, ".md"),
        (error) =>
          error instanceof DocumentParseError &&
          error.message.includes(`nesting is deeper than ${corpus.maxXmlNestingDepth} levels`),
      ),
    );
    assert.ok(time < 1000, `${format} took ${time} ms`);
  }
  const allowed = docx("<w:p>".repeat(200) + run("deep") + "</w:p>".repeat(200));
  assert.equal(await formatContent(allowed, ".docx", ".md"), "deep\n");
});

test("package XML parts honor exact nesting boundaries", async () => {
  const limit = (await hostileInputs()).maxXmlNestingDepth;
  const body = paragraph(run("text"));
  const document = strFromU8(unzipSync(docx(body))["word/document.xml"]!);
  for (const [suffix, packageWithDepth] of [
    [".docx document", (depth: number) =>
      docx(paragraph("<w:customXml>".repeat(depth - 5) + run("text") + "</w:customXml>".repeat(depth - 5)))],
    [".docx styles", (depth: number) => zip({
      "word/document.xml": document,
      "word/styles.xml": `<w:styles xmlns:w="${WORD_NS}">` +
        "<w:x>".repeat(depth - 1) + "</w:x>".repeat(depth - 1) + "</w:styles>",
    })],
    [".docx numbering", (depth: number) => zip({
      "word/document.xml": document,
      "word/numbering.xml": `<w:numbering xmlns:w="${WORD_NS}">` +
        "<w:x>".repeat(depth - 1) + "</w:x>".repeat(depth - 1) + "</w:numbering>",
    })],
    [".odt content", (depth: number) =>
      odt("<text:p>" + "<text:span>".repeat(depth - 4) + "text" +
        "</text:span>".repeat(depth - 4) + "</text:p>")],
  ] as const) {
    const format = suffix.startsWith(".docx") ? ".docx" : ".odt";
    for (const depth of [limit - 1, limit]) {
      assert.equal(await formatContent(packageWithDepth(depth), format, ".md"), "text\n", suffix);
    }
    await assert.rejects(
      formatContent(packageWithDepth(limit + 1), format, ".md"),
      (error) => error instanceof DocumentParseError && error.message.includes(`deeper than ${limit} levels`),
      suffix,
    );
  }
});

test("ZIP compression ratios are bounded using the shared hostile-input corpus", async () => {
  const corpus = await hostileInputs();
  const entries = Object.fromEntries(
    Object.entries(unzipSync(docx(paragraph(run("safe"))))).map(([name, bytes]) => [
      name,
      strFromU8(bytes),
    ]),
  );
  entries["custom/payload.bin"] = "A".repeat(corpus.compressionPayloadRepeat);
  const bytes = zip(entries);

  const time = await elapsed(() =>
    assert.rejects(
      formatContent(bytes, ".docx", ".md"),
      (error) =>
        error instanceof ResourceLimitError &&
        error.message.includes(`maximum ZIP compression ratio (${corpus.maxZipCompressionRatio}:1)`),
    ),
  );
  assert.ok(time < 1000, `ZIP ratio check took ${time} ms`);
});

test("ZIP compression ratio accepts below and at the limit and rejects one byte above", async () => {
  const corpus = await hostileInputs();
  const size = corpus.zipRatioBoundaryPayloadSize;
  assert.equal(size, corpus.maxZipCompressionRatio * corpus.zipRatioBoundaryCompressedBytes);
  for (const [suffix, base] of [
    [".docx", docx(paragraph(run("text")))],
    [".odt", odt("<text:p>text</text:p>")],
  ] as const) {
    for (const payloadSize of [size - 1, size, size + 1]) {
      const bytes = zipSync({
        "custom/payload.bin": encode("A".repeat(payloadSize)),
        ...unzipSync(base),
      }, { level: 9 });
      assert.equal(new DataView(bytes.buffer).getUint32(18, true), corpus.zipRatioBoundaryCompressedBytes);
      if (payloadSize <= size) {
        assert.equal(await formatContent(bytes, suffix, ".md"), "text\n");
      } else {
        await assert.rejects(formatContent(bytes, suffix, ".md"), ResourceLimitError);
      }
    }
  }
});

test("HTML nesting is capped and valid boundary-depth input remains accepted", async () => {
  const corpus = await hostileInputs();
  const allowedDepth = corpus.maxHtmlNestingDepth;
  const rejectedDepth = corpus.htmlNestingDepth;
  for (const depth of [allowedDepth - 1, allowedDepth]) {
    assert.equal(
      await formatContent("<x>".repeat(depth) + "ok" + "</x>".repeat(depth), ".html", ".md"),
      "ok\n",
    );
  }
  const time = await elapsed(() =>
    assert.rejects(
      formatContent(
        "<x>".repeat(rejectedDepth) + "deep" + "</x>".repeat(rejectedDepth),
        ".html",
        ".md",
      ),
      (error) =>
        error instanceof DocumentParseError &&
        error.message.includes(`deeper than ${allowedDepth} levels`),
    ),
  );
  assert.ok(time < 1000, `HTML depth check took ${time} ms`);
});

test("malformed HTML nesting preserves current extraction", async () => {
  for (const [source, expected] of [
    ["<div><span>one</div>tail", "one tail\n"],
    ["<p>one<b>two</p>three</b>", "onetwo three\n"],
    ["<div><script>hidden</div>tail", ""],
  ] as const) {
    assert.equal(await formatContent(source, ".html", ".md"), expected);
  }
});

test("HTML and RTF readers handle deterministic fuzz inputs", async () => {
  const alphabet = "abc XYZ 012<> &";
  const tags = ["div", "span", "p", "strong", "script"];
  let state = 1305;
  const next = (maximum: number): number => {
    state = (state * 48271) % 0x7fffffff;
    return state % maximum;
  };
  for (let iteration = 0; iteration < 100; iteration++) {
    const text = Array.from({ length: 1 + next(80) }, () => alphabet[next(alphabet.length)]).join("");
    const tag = tags[next(tags.length)];
    assert.equal(typeof (await formatContent(`<${tag}>${text}</${tag}>`, ".html", ".md")), "string");
    const rtf = encode(`{\\rtf1 {\\b ${text}}\\par}`);
    assert.equal(typeof (await formatContent(rtf, ".rtf", ".md")), "string");
  }
});

test("extracted text and decompressed size limits apply to DOCX", async () => {
  const bytes = await formatContent("# Summary", ".md", ".docx");

  await assert.rejects(
    formatContent(bytes, ".docx", ".md", { resourceLimits: { maxTextChars: 3 } }),
    /maxTextChars/,
  );
  await assert.rejects(
    formatContent(docx(paragraph(run("x".repeat(5000)))), ".docx", ".md", {
      resourceLimits: { maxDecompressedBytes: 1000 },
    }),
    (error) => error instanceof ResourceLimitError && /maxDecompressedBytes \(1000\)/.test(error.message),
  );
});

test("decompressed size limits apply per XML part read from archives", async () => {
  const limit = 256;
  const numberingXml =
    `<w:numbering xmlns:w="${WORD_NS}"><!--${"n".repeat(100)}--></w:numbering>`;
  const bytes = docx(paragraph(run("x")), `<!--${"s".repeat(100)}-->`, numberingXml);
  const entries = unzipSync(bytes);
  const partNames = ["word/document.xml", "word/styles.xml", "word/numbering.xml"];
  const partSizes = partNames.map((name) => entries[name]?.length ?? 0);

  assert.ok(partSizes.every((size) => size <= limit));
  assert.ok(partSizes.reduce((total, size) => total + size, 0) > limit);
  assert.equal(
    await formatContent(bytes, ".docx", ".md", {
      resourceLimits: { maxDecompressedBytes: limit },
    }),
    "x\n",
  );

  const oversizedStyles = docx(paragraph(run("x")), `<!--${"s".repeat(300)}-->`);
  await assert.rejects(
    formatContent(oversizedStyles, ".docx", ".md", {
      resourceLimits: { maxDecompressedBytes: limit },
    }),
    (error) =>
      error instanceof ResourceLimitError &&
      /word\/styles\.xml exceeds configured maxDecompressedBytes \(256\)/.test(error.message),
  );
});

test("DOCX styles and numbering independently honor the per-part byte boundary", async () => {
  const document = paragraph(run("text"));
  const parts = [
    {
      name: "word/styles.xml",
      bytes: docx(document, `<!--${"s".repeat(300)}-->`),
    },
    {
      name: "word/numbering.xml",
      bytes: docx(document, undefined, `<w:numbering xmlns:w="${WORD_NS}"><!--${"n".repeat(300)}--></w:numbering>`),
    },
  ];

  for (const { name, bytes } of parts) {
    const entries = unzipSync(bytes);
    const size = entries[name]!.length;
    assert.ok(entries["word/document.xml"]!.length < size);
    for (const limit of [size + 1, size]) {
      assert.equal(await formatContent(bytes, ".docx", ".md", {
        resourceLimits: { maxDecompressedBytes: limit },
      }), "text\n");
    }
    await assert.rejects(
      formatContent(bytes, ".docx", ".md", {
        resourceLimits: { maxDecompressedBytes: size - 1 },
      }),
      (error) =>
        error instanceof ResourceLimitError &&
        error.message.includes(name) &&
        error.message.includes("maxDecompressedBytes"),
    );
  }
});

test("total decompressed size limit includes every DOCX and ODT archive entry", async () => {
  const withAttachment = (bytes: Uint8Array): Uint8Array => {
    const entries: Record<string, string> = {};
    for (const [name, content] of Object.entries(unzipSync(bytes))) {
      entries[name] = strFromU8(content);
    }
    entries["custom/attachment.bin"] = "a".repeat(1024);
    return zip(entries);
  };
  const packages = [
    {
      suffix: ".docx",
      bytes: withAttachment(docx(paragraph(run("text")))),
      expected: "text\n",
    },
    {
      suffix: ".odt",
      bytes: withAttachment(odt("<text:p>text</text:p>")),
      expected: "text\n",
    },
  ] as const;

  for (const { suffix, bytes, expected } of packages) {
    const totalSize = Object.values(unzipSync(bytes)).reduce(
      (total, entry) => total + entry.length,
      0,
    );
    for (const limit of [totalSize + 1, totalSize]) {
      assert.equal(
        await formatContent(bytes, suffix, ".md", {
          resourceLimits: { maxTotalDecompressedBytes: limit },
        }),
        expected,
      );
    }
    await assert.rejects(
      formatContent(bytes, suffix, ".md", {
        resourceLimits: { maxTotalDecompressedBytes: totalSize - 1 },
      }),
      (error) =>
        error instanceof ResourceLimitError &&
        /maxTotalDecompressedBytes/.test(error.message),
    );
  }
});

test("ZIP entry count and central-directory limits apply to DOCX and ODT", async () => {
  for (const { suffix, bytes } of [
    { suffix: ".docx", bytes: docx(paragraph(run("bounded"))) },
    { suffix: ".odt", bytes: odt("<text:p>bounded</text:p>") },
  ] as const) {
    const archiveWithEntryCount = (entryCount: number): Uint8Array => {
      const entries: Record<string, string> = {};
      for (const [name, content] of Object.entries(unzipSync(bytes))) {
        entries[name] = strFromU8(content);
      }
      const extraEntries = entryCount - Object.keys(entries).length;
      for (let index = 0; index < extraEntries; index++) {
        entries[`custom/${index}.bin`] = "";
      }
      return zip(entries);
    };

    for (const count of [9_999, 10_000]) {
      assert.equal(
        await formatContent(archiveWithEntryCount(count), suffix, ".md"),
        "bounded\n",
      );
    }
    const oversizedCount = archiveWithEntryCount(10_001);
    await assert.rejects(
      formatContent(oversizedCount, suffix, ".md"),
      (error) => error instanceof ResourceLimitError && /maximum entry count/.test(error.message),
    );
    oversizedCount.set([1, 0, 1, 0], oversizedCount.length - 14);
    await assert.rejects(
      formatContent(oversizedCount, suffix, ".md"),
      (error) => error instanceof ResourceLimitError && /maximum entry count/.test(error.message),
    );

    const oversizedDirectory = bytes.slice();
    const endRecord = oversizedDirectory.length - 22;
    new DataView(
      oversizedDirectory.buffer,
      oversizedDirectory.byteOffset,
      oversizedDirectory.byteLength,
    ).setUint32(endRecord + 12, 16 * 1024 * 1024 + 1, true);
    await assert.rejects(
      formatContent(oversizedDirectory, suffix, ".md"),
      (error) =>
        error instanceof ResourceLimitError &&
        /central directory exceeds maximum size/.test(error.message),
    );
  }
});

test("ZIP central-directory size accepts below and at the limit and rejects one byte above", async () => {
  const limit = 16 * 1024 * 1024;
  const document = unzipSync(docx(paragraph(run("bounded"))))["word/document.xml"]!;
  for (const size of [limit - 1, limit, limit + 1]) {
    const entries: Zippable = { "word/document.xml": document };
    let remaining = size - 46 - "word/document.xml".length;
    for (let index = 0; remaining > 0; index++) {
      const name = `custom/${index.toString().padStart(4, "0")}.bin`;
      const recordSize = Math.min(65_536, remaining);
      assert.ok(recordSize >= 46 + name.length);
      entries[name] = [new Uint8Array(), { comment: "x".repeat(recordSize - 46 - name.length) }];
      remaining -= recordSize;
    }
    const bytes = zipSync(entries);
    assert.equal(new DataView(bytes.buffer).getUint32(bytes.length - 10, true), size);
    if (size <= limit) {
      assert.equal(await formatContent(bytes, ".docx", ".md"), "bounded\n");
    } else {
      await assert.rejects(formatContent(bytes, ".docx", ".md"), ResourceLimitError);
    }
  }
});

// --- ODT ---

test("ODT input extracts headings, paragraphs, spaces, tabs, and breaks", async () => {
  const bytes = odt(
    '<text:h text:outline-level="1">ODT title</text:h>' +
      '<text:h text:outline-level="9">Deep</text:h>' +
      "<text:p>ODT <text:span>text</text:span></text:p>" +
      '<text:p>a<text:s text:c="3"/>b<text:tab/>c<text:line-break/>d</text:p>' +
      "<text:list><text:list-item><text:p>Listed</text:p></text:list-item></text:list>" +
      "<text:p>   </text:p>",
  );

  const { readOdt } = await import("../src/readers/odt.ts");

  assert.deepEqual(
    readOdt(bytes).blocks.map((block) => [block.kind, block.text]),
    [
      ["heading1", "ODT title"],
      ["heading6", "Deep"],
      ["paragraph", "ODT text"],
      ["paragraph", "a   b\tc\nd"],
      ["paragraph", "Listed"],
    ],
  );
  assert.equal(await formatContent(bytes, ".odt", ".md"), "# ODT title\n\n###### Deep\n\nODT text\n\na   b\tc\nd\n\nListed\n");
});

test("ODT input ignores non-text bodies and bounds space expansion", async () => {
  const { readOdt } = await import("../src/readers/odt.ts");

  assert.equal(readOdt(odt("<text:p>Cell</text:p>", "office:spreadsheet")).blocks.length, 0);
  const [bomb] = readOdt(odt('<text:p>x<text:s text:c="999999999"/>y</text:p>')).blocks;
  assert.ok((bomb?.text.length ?? Infinity) <= 1002);
});

test("ODT nested whitespace is preserved with archive resource limits", async () => {
  const bytes = odt(
    '<text:p>a<text:span>b</text:span><text:s text:c="3"/>c<text:tab/>d<text:line-break/>e</text:p>',
  );
  const entries = unzipSync(bytes);
  const partSize = entries["content.xml"]!.length;
  const totalSize = Object.values(entries).reduce((total, entry) => total + entry.length, 0);
  assert.equal(
    await formatContent(bytes, ".odt", ".md", {
      resourceLimits: { maxDecompressedBytes: partSize, maxTotalDecompressedBytes: totalSize },
    }),
    "ab   c\td\ne\n",
  );
  await assert.rejects(
    formatContent(bytes, ".odt", ".md", {
      resourceLimits: { maxDecompressedBytes: partSize - 1 },
    }),
    ResourceLimitError,
  );
  await assert.rejects(
    formatContent(bytes, ".odt", ".md", {
      resourceLimits: { maxTotalDecompressedBytes: totalSize - 1 },
    }),
    ResourceLimitError,
  );
});

test("malformed ODT is reported with format context", async () => {
  await assert.rejects(
    formatContent(encode("not an ODT archive"), ".odt", ".md"),
    (error) => error instanceof DocumentParseError && /^Could not read ODT document/.test(error.message),
  );
  await assert.rejects(formatContent(odt("<text:p>"), ".odt", ".md"), /Could not read ODT document/);
  await assert.rejects(
    formatContent(odt("<text:p>abcdef</text:p>"), ".odt", ".md", { resourceLimits: { maxDecompressedBytes: 50 } }),
    ResourceLimitError,
  );
});

// --- RTF ---

test("RTF Windows-1252 fallback decodes C1 bytes consistently across Node versions", async () => {
  const { readRtf } = await import("../src/readers/rtf.ts");
  for (const codePage of [1252, 999999]) {
    const header = Buffer.from(`{\\rtf1\\ansi\\ansicpg${codePage} `, "ascii");
    const raw = Buffer.concat([header, Buffer.from([0x80, 0x82, 0x9f, 0xe9]), Buffer.from("}")]);
    const escaped = encode(`{\\rtf1\\ansi\\ansicpg${codePage} \\'80\\'82\\'9f\\'e9}`);
    for (const source of [raw, escaped]) {
      assert.equal(readRtf(source).blocks[0]?.text, "\u20ac\u201a\u0178\u00e9");
    }
  }
});

test("RTF input extracts text and drops formatting and metadata groups", async () => {
  assert.match(await formatContent(encode("{\\rtf1\\ansi {\\b Bold} text\\par}"), ".rtf", ".md"), /^Bold text\n$/);
  assert.equal(
    await formatContent(
      encode(
        "{\\rtf1\\ansi{\\fonttbl{\\f0 Arial;}}{\\colortbl;\\red0;}{\\*\\generator Word}{\\info{\\title Secret}}" +
          "First\\par Second \\{braced\\} \\\\ \\u8364? \\uc0\\u233 \\par}",
      ),
      ".rtf",
      ".md",
    ),
    "First Second \\{braced\\} \\\\ € é\n",
  );
});

for (const [name, header, bytes, text] of [
  ["Windows-1252", "\\ansi\\ansicpg1252 ", [0x63, 0x61, 0x66, 0xe9], "café"],
  ["Windows-1251", "\\ansi\\ansicpg1251 ", [0xcf, 0xf0, 0xe8, 0xe2, 0xe5, 0xf2], "Привет"],
  ["default code page", "\\ansi ", [0x63, 0x61, 0x66, 0xe9], "café"],
] as const) {
  test(`RTF input decodes ${name} text`, async () => {
    const source = new Uint8Array([...encode(`{\\rtf1${header}`), ...bytes, ...encode("}")]);

    assert.equal(await formatContent(source, ".rtf", ".md"), `${text}\n`);
  });
}

test("RTF hex escapes use the declared code page, including inside groups", async () => {
  const hex = [0xcf, 0xf0, 0xe8, 0xe2, 0xe5, 0xf2].map((byte) => `\\'${byte.toString(16)}`).join("");

  assert.equal(
    await formatContent(encode(`{\\rtf1\\ansi\\ansicpg1251 {\\b ${hex}}\\par}`), ".rtf", ".md"),
    "Привет\n",
  );
});

test("RTF nested code-page transitions retain current npm behavior", async () => {
  const source = String.raw`{\rtf1\ansi\ansicpg1252 \'e9 {\ansicpg1251 \'cf} \'e9}`;
  assert.equal(await formatContent(encode(source), ".rtf", ".md"), "\u00e9 \u00cf \u00e9\n");
});

test("RTF input is tolerant of unknown code pages and unbalanced groups", async () => {
  assert.equal(await formatContent(encode("{\\rtf1\\ansi\\ansicpg999999 text}"), ".rtf", ".md"), "text\n");
  assert.equal(await formatContent(encode("{\\rtf1 a}}}b"), ".rtf", ".md"), "ab\n");
});

test("RTF input ignores control words that match Object.prototype names", async () => {
  assert.equal(
    await formatContent(encode("{\\rtf1\\ansi Hello \\constructor \\CONSTRUCTOR world}"), ".rtf", ".md"),
    "Hello world\n",
  );
});

test("RTF group depth and control-word length are bounded by the shared corpus", async () => {
  const corpus = await hostileInputs();
  const nested = encode(
    `{\\rtf1${"{".repeat(corpus.rtfGroupDepth - 1)}text${"}".repeat(corpus.rtfGroupDepth)}}`,
  );
  const overlong = encode(`{\\rtf1\\${corpus.overlongRtfControlWord} text}`);

  await assert.rejects(formatContent(nested, ".rtf", ".md"), ResourceLimitError);
  await assert.rejects(formatContent(overlong, ".rtf", ".md"), ResourceLimitError);
});

test("RTF input with long whitespace runs is parsed in linear time", async () => {
  const source = encode(`{\\rtf1 a${" ".repeat(200_000)}b\\par ${"\t".repeat(100_000)}c}`);

  const time = await elapsed(() => formatContent(source, ".rtf", ".md"));

  assert.ok(time < 2000, `took ${time} ms`);
});

test("RTF input respects maxInputBytes", async () => {
  await assert.rejects(
    formatContent(encode("{\\rtf1\\ansi text}"), ".rtf", ".md", { resourceLimits: { maxInputBytes: 4 } }),
    /maxInputBytes/,
  );
});

// --- PDF ---

test("PDF data directories use a trailing forward slash on every platform", () => {
  assert.equal(
    normalizePdfDataUrl("C:\\workspace\\pdfjs-dist\\standard_fonts\\"),
    "C:/workspace/pdfjs-dist/standard_fonts/",
  );
  assert.equal(
    normalizePdfDataUrl("/workspace/pdfjs-dist/standard_fonts/"),
    "/workspace/pdfjs-dist/standard_fonts/",
  );
});

test("PDF output and input round-trip text", async () => {
  const pdf = await formatContent("# Summary\n\n- First item\n\nParagraph text.", ".md", ".pdf", {
    preset: "friendly",
  });

  assert.equal(Buffer.from(pdf.subarray(0, 5)).toString("latin1"), "%PDF-");
  const warnings: unknown[][] = [];
  const originalWarn = console.warn;
  console.warn = (...args: unknown[]) => warnings.push(args);
  let markdown: string;
  try {
    markdown = await formatContent(pdf, ".pdf", ".md");
  } finally {
    console.warn = originalWarn;
  }
  assert.match(markdown, /Summary/);
  assert.match(markdown, /First item/);
  assert.match(markdown, /Paragraph text\\\./);
  assert.equal(
    warnings.some((args) => args.some((value) => String(value).includes("standardFontDataUrl"))),
    false,
  );
});

test("PDF output draws document text literally and replaces unsupported characters", async () => {
  const pdf = await formatContent(
    "<b>x</b> & <script>alert(1)</script> café — “quoted” Привет 😀",
    ".md",
    ".pdf",
    { preset: "formal" },
  );

  assert.equal(
    await formatContent(pdf, ".pdf", ".md"),
    "\\<b\\>x\\<\\/b\\> \\& \\<script\\>alert\\(1\\)\\<\\/script\\> café — “quoted” \\?\\?\\?\\?\\?\\? \\?\n",
  );
});

test("PDF output embeds provided fonts to preserve non-Windows-1252 text", async () => {
  const pdf = await formatContent("Unicode: **Привет** — café", ".md", ".pdf", {
    pdfFonts: {
      regular: fileURLToPath(
        new URL("../node_modules/pdfjs-dist/standard_fonts/LiberationSans-Regular.ttf", import.meta.url),
      ),
      bold: fileURLToPath(
        new URL("../node_modules/pdfjs-dist/standard_fonts/LiberationSans-Bold.ttf", import.meta.url),
      ),
    },
  });

  assert.equal(await formatContent(pdf, ".pdf", ".md"), "Unicode\\: Привет — café\n");
});

test("an embedded Latin font does not preserve CJK glyphs it lacks", async () => {
  const regular = fileURLToPath(
    new URL("../node_modules/pdfjs-dist/standard_fonts/LiberationSans-Regular.ttf", import.meta.url),
  );
  const pdf = await formatContent("Before \u4e16\u754c After", ".txt", ".pdf", {
    pdfFonts: { regular },
  });

  const extracted = await formatContent(pdf, ".pdf", ".md");
  assert.match(extracted, /^Before .*After\n$/u);
  assert.doesNotMatch(extracted, /[\u4e16\u754c]/u);
});

test("PDF Unicode output matches the shared text-extraction fixture", async () => {
  const source = (
    await readFile(
      fileURLToPath(new URL("../../test-fixtures/pdf-unicode.txt", import.meta.url)),
      "utf8",
    )
  ).trim();
  const pdf = await formatContent(source, ".md", ".pdf");
  const loading = getDocument({ data: new Uint8Array(pdf), standardFontDataUrl });
  const document = await loading.promise;

  try {
    const content = await (await document.getPage(1)).getTextContent();
    assert.equal(content.items.map((item) => ("str" in item ? item.str : "")).join(""), source);
  } finally {
    await loading.destroy();
  }
});

test("RTL text is preserved outside PDF output and degrades safely in built-in PDF fonts", async () => {
  const source = (
    await readFile(fileURLToPath(new URL("../../test-fixtures/rtl.txt", import.meta.url)), "utf8")
  ).trim();
  assert.equal(await formatContent(source, ".md", ".md"), `${source}\n`);
  assert.ok((await formatContent(source, ".md", ".html")).includes(`<p>${source}</p>`));
  const docxBytes = await formatContent(source, ".md", ".docx");
  assert.equal(await formatContent(docxBytes, ".docx", ".md"), `${source}\n`);
  const pdf = await formatContent(source, ".md", ".pdf");

  assert.equal(await formatContent(pdf, ".pdf", ".md"), "\\?\\?\\?\\?\\? \\?\\?\\?\\?\\?\\?\\?\n");
});

test("PDF output reuses the regular embedded font when no bold face is provided", async () => {
  const pdf = await formatContent("**Привет**", ".md", ".pdf", {
    pdfFonts: {
      regular: fileURLToPath(
        new URL("../node_modules/pdfjs-dist/standard_fonts/LiberationSans-Regular.ttf", import.meta.url),
      ),
    },
  });

  assert.equal(await formatContent(pdf, ".pdf", ".md"), "Привет\n");
});

test("PDF output rejects nonexistent regular and bold font files", async () => {
  const regular = fileURLToPath(
    new URL("../node_modules/pdfjs-dist/standard_fonts/LiberationSans-Regular.ttf", import.meta.url),
  );
  await withTempDir(async (directory) => {
    const missing = join(directory, "missing.ttf");
    await assert.rejects(
      formatContent("body", ".md", ".pdf", { pdfFonts: { regular: missing } }),
      { code: "ENOENT", path: missing },
    );
    await assert.rejects(
      formatContent("**bold**", ".md", ".pdf", { pdfFonts: { regular, bold: missing } }),
      { code: "ENOENT", path: missing },
    );
  });
});

test("PDF font options reject blank paths and non-PDF output", async () => {
  await assert.rejects(
    formatContent("text", ".md", ".pdf", { pdfFonts: { regular: " " } }),
    (error) => error instanceof InvalidOptionError && /regular font file path/.test(error.message),
  );
  await assert.rejects(
    formatContent("text", ".md", ".docx", { pdfFonts: { regular: "font.ttf" } }),
    (error) => error instanceof InvalidOptionError && /only be used when the output format is PDF/.test(error.message),
  );
});

test("extracted text and page limits apply to PDF", async () => {
  const pdf = await formatContent("# Summary", ".md", ".pdf");
  const onePage = await formatContent("Single page", ".md", ".pdf");
  const long = await formatContent(
    Array.from({ length: 120 }, (_, index) => `Paragraph ${index}`).join("\n\n"),
    ".md",
    ".pdf",
  );

  const loading = getDocument({ data: new Uint8Array(pdf), standardFontDataUrl });
  const document = await loading.promise;
  let exactTextLimit = 0;
  try {
    for (let pageNumber = 1; pageNumber <= document.numPages; pageNumber++) {
      const content = await (await document.getPage(pageNumber)).getTextContent();
      for (const item of content.items) {
        if ("str" in item) {
          exactTextLimit += Array.from(item.str).length;
          if (item.hasEOL) exactTextLimit++;
        }
      }
    }
  } finally {
    await loading.destroy();
  }
  assert.ok(exactTextLimit > 0);
  assert.match(
    await formatContent(pdf, ".pdf", ".md", {
      resourceLimits: { maxTextChars: exactTextLimit },
    }),
    /Summary/,
  );
  await assert.rejects(
    formatContent(pdf, ".pdf", ".md", {
      resourceLimits: { maxTextChars: exactTextLimit - 1 },
    }),
    /maxTextChars/,
  );
  assert.match(
    await formatContent(onePage, ".pdf", ".md", {
      resourceLimits: { maxPdfPages: 1 },
    }),
    /Single page/,
  );
  await assert.rejects(
    formatContent(long, ".pdf", ".md", { resourceLimits: { maxPdfPages: 1 } }),
    (error) => error instanceof ResourceLimitError && /PDF contains \d+ pages; configured maxPdfPages is 1/.test(error.message),
  );
});

test("encrypted PDFs are rejected with format context", async () => {
  const withPassword = await makePdf((pdf) => pdf.text("secret"), {
    userPassword: "secret",
    ownerPassword: "secret",
  });
  const ownerOnly = await makePdf((pdf) => pdf.text("restricted"), {
    ownerPassword: "owner",
    permissions: { copying: false },
  });

  for (const encrypted of [withPassword, ownerOnly]) {
    await assert.rejects(
      formatContent(encrypted, ".pdf", ".md"),
      (error) => error instanceof DocumentParseError && /encrypted PDFs are not supported/.test(error.message),
    );
  }
});

test("scanned PDFs without a text layer produce empty text", async () => {
  assert.equal(await formatContent(await makePdf(() => undefined), ".pdf", ".md"), "");
});

test("malformed PDFs have concise errors that include the source path", async () => {
  await withTempDir(async (directory) => {
    const source = join(directory, "broken.pdf");
    await writeFile(source, "not a PDF");

    await assert.rejects(
      formatFile(source, join(directory, "output.md")),
      (error) =>
        error instanceof DocumentParseError &&
        /missing %PDF- header/.test(error.message) &&
        error.message.includes("broken.pdf"),
    );
  });
  await assert.rejects(formatContent(encode("%PDF-1.7\n"), ".pdf", ".md"), /missing %%EOF marker/);
  await assert.rejects(
    formatContent(encode("%PDF-1.7\nbroken\n%%EOF"), ".pdf", ".md"),
    (error) => error instanceof DocumentParseError && /^Could not read PDF document/.test(error.message),
  );
});

// --- Optional dependencies ---

test("missing optional packages produce actionable errors", async () => {
  const pdf = await formatContent("# Resume", ".md", ".pdf");

  for (const [packageName, operation] of [
    ["pdfkit", () => formatContent("# Resume", ".md", ".pdf")],
    ["pdfjs-dist", () => formatContent(pdf, ".pdf", ".md")],
  ] as const) {
    const restore = blockPackages(packageName);
    try {
      await assert.rejects(
        operation(),
        (error) =>
          error instanceof MissingDependencyError &&
          error.packageName === packageName &&
          error.message.includes(`npm install ${packageName}`),
      );
    } finally {
      restore();
    }
  }
  assert.match(await formatContent(pdf, ".pdf", ".md"), /Resume/);
});

test("Markdown, HTML, and DOCX work without the optional PDF packages installed", () => {
  const result = spawnSync(
    process.execPath,
    ["--import", support("block-pdf-packages.ts"), fileURLToPath(support("lazy-import.ts"))],
    { encoding: "utf8" },
  );

  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout), { pdfkitBlocked: true, html: true, docx: true });
});
