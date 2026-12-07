import assert from "node:assert/strict";
import { test } from "node:test";

import { readZipEntries } from "../src/archive.ts";
import { DocumentParseError, ResourceLimitError } from "../src/errors.ts";
import { zip } from "./helpers.ts";

function directoryFields(data: Uint8Array): { view: DataView; end: number; start: number } {
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  const end = data.length - 22;
  return { view, end, start: view.getUint32(end + 16, true) };
}

function zip64(data: Uint8Array): Uint8Array {
  const { view, end, start } = directoryFields(data);
  const result = new Uint8Array(data.length + 76);
  result.set(data.subarray(0, end));
  result.set(data.subarray(end), end + 76);
  const output = new DataView(result.buffer);
  output.setUint32(end, 0x06064b50, true);
  output.setBigUint64(end + 4, 44n, true);
  output.setBigUint64(end + 24, BigInt(view.getUint16(end + 8, true)), true);
  output.setBigUint64(end + 32, BigInt(view.getUint16(end + 10, true)), true);
  output.setBigUint64(end + 40, BigInt(view.getUint32(end + 12, true)), true);
  output.setBigUint64(end + 48, BigInt(start), true);
  output.setUint32(end + 56, 0x07064b50, true);
  output.setBigUint64(end + 64, BigInt(end), true);
  output.setUint32(end + 72, 1, true);
  return result;
}

test("ZIP64 directories are read and their size and count limits are enforced", () => {
  const data = zip64(zip({ "content.xml": "content" }));
  const { view, end } = directoryFields(data);
  const zip64End = end - 76;
  assert.equal(new TextDecoder().decode(readZipEntries(data, ["content.xml"], "ODT").get("content.xml")), "content");

  for (const [offset, value, message] of [
    [zip64End + 32, 10_001n, /maximum entry count/],
    [zip64End + 40, 16_777_217n, /central directory exceeds maximum size/],
  ] as const) {
    const invalid = data.slice();
    new DataView(invalid.buffer).setBigUint64(offset, value, true);
    assert.throws(() => readZipEntries(invalid, [], "ODT"), (error) =>
      error instanceof ResourceLimitError && message.test(error.message));
  }
  view.setBigUint64(zip64End + 4, 43n, true);
  assert.throws(() => readZipEntries(data, [], "ODT"), /malformed ZIP64 end record/);
});

test("malformed ZIP directory metadata is rejected", () => {
  const data = zip({ "content.xml": "content" });
  const { end, start } = directoryFields(data);
  const cases: Array<[string, (view: DataView) => void, RegExp]> = [
    ["disk count", (view) => view.setUint16(end + 8, 0, true), /inconsistent ZIP entry count/],
    ["directory offset", (view) => view.setUint32(end + 16, start + 1, true), /malformed ZIP central directory/],
    ["record signature", (view) => view.setUint32(start, 0, true), /malformed ZIP central directory/],
    ["record length", (view) => view.setUint16(start + 28, 0xffff, true), /truncated ZIP central directory/],
    ["actual count", (view) => {
      view.setUint16(end + 8, 2, true);
      view.setUint16(end + 10, 2, true);
    }, /inconsistent ZIP central directory/],
  ];
  for (const [name, mutate, message] of cases) {
    const invalid = data.slice();
    mutate(new DataView(invalid.buffer));
    assert.throws(() => readZipEntries(invalid, [], "ODT"), (error) =>
      error instanceof DocumentParseError && message.test(error.message), name);
  }
  assert.throws(() => readZipEntries(new Uint8Array(), [], "ODT"), /missing ZIP end record/);
});

test("ZIP central-directory signatures and actual entry counts are checked", () => {
  const original = zip({ "content.xml": "content" });
  const { end, start } = directoryFields(original);
  const signature = new Uint8Array(original.length + 6);
  signature.set(original.subarray(0, end));
  signature.set(original.subarray(end), end + 6);
  const signatureView = new DataView(signature.buffer);
  signatureView.setUint32(end, 0x05054b50, true);
  signatureView.setUint32(end + 6 + 12, end - start + 6, true);
  assert.equal(
    new TextDecoder().decode(readZipEntries(signature, ["content.xml"], "ODT").get("content.xml")),
    "content",
  );
  signatureView.setUint16(end + 4, 1, true);
  assert.throws(() => readZipEntries(signature, [], "ODT"), /malformed ZIP central directory/);

  const record = original.subarray(start, end);
  const many = new Uint8Array(start + record.length * 10_001 + 22);
  many.set(original.subarray(0, start));
  for (let index = 0; index < 10_001; index++) {
    many.set(record, start + record.length * index);
  }
  const manyEnd = many.length - 22;
  many.set(original.subarray(end), manyEnd);
  new DataView(many.buffer).setUint32(manyEnd + 12, record.length * 10_001, true);
  assert.throws(() => readZipEntries(many, [], "ODT"), /maximum entry count/);
});
