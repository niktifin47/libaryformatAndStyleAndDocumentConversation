import { unzipSync } from "fflate";
import { SaxesParser } from "saxes";
import type { SaxesTagNS } from "saxes";

import { ApiFormatFixError, DocumentParseError, ResourceLimitError } from "./errors.ts";
import type { ResourceLimits } from "./models.ts";

export type { SaxesTagNS };

const MAX_ZIP_ENTRIES = 10_000;
const MAX_ZIP_CENTRAL_DIRECTORY_BYTES = 16 * 1024 * 1024;
const ZIP_END_SIGNATURE = 0x06054b50;
const ZIP64_END_SIGNATURE = 0x06064b50;
const ZIP64_LOCATOR_SIGNATURE = 0x07064b50;
const ZIP_CENTRAL_FILE_SIGNATURE = 0x02014b50;
const ZIP_CENTRAL_SIGNATURE_SIGNATURE = 0x05054b50;
const MAX_ZIP_COMPRESSION_RATIO = 900;

function describeError(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function checkZipDirectory(data: Uint8Array, format: string): void {
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  // Match fflate's end-record search so it reads the same directory we validate.
  const minimumEndOffset = Math.max(0, data.length - 22 - 0x10000);
  let endOffset = -1;
  for (let offset = data.length - 22; offset >= minimumEndOffset; offset--) {
    if (view.getUint32(offset, true) === ZIP_END_SIGNATURE) {
      endOffset = offset;
      break;
    }
  }
  if (endOffset < 0) {
    throw new DocumentParseError(`Could not read ${format} document: missing ZIP end record.`);
  }

  let entryCount = view.getUint16(endOffset + 10, true);
  let directorySize = view.getUint32(endOffset + 12, true);
  let directoryStart = view.getUint32(endOffset + 16, true);
  let directoryEnd = endOffset;

  const locatorOffset = endOffset - 20;
  if (locatorOffset >= 0 && view.getUint32(locatorOffset, true) === ZIP64_LOCATOR_SIGNATURE) {
    const zip64Offset = Number(view.getBigUint64(locatorOffset + 8, true));
    const recordSize = locatorOffset - zip64Offset - 12;
    if (
      recordSize < 44 ||
      view.getUint32(zip64Offset, true) !== ZIP64_END_SIGNATURE ||
      view.getBigUint64(zip64Offset + 4, true) !== BigInt(recordSize)
    ) {
      throw new DocumentParseError(
        `Could not read ${format} document: malformed ZIP64 end record.`,
      );
    }
    entryCount = Number(view.getBigUint64(zip64Offset + 32, true));
    directorySize = Number(view.getBigUint64(zip64Offset + 40, true));
    directoryStart = Number(view.getBigUint64(zip64Offset + 48, true));
    directoryEnd = zip64Offset;
  } else {
    // fflate uses the per-disk count for ordinary ZIPs.
    const diskCount = view.getUint16(endOffset + 8, true);
    entryCount = Math.max(entryCount, diskCount);
    if (entryCount <= MAX_ZIP_ENTRIES && diskCount !== view.getUint16(endOffset + 10, true)) {
      throw new DocumentParseError(`Could not read ${format} document: inconsistent ZIP entry count.`);
    }
  }

  if (entryCount > MAX_ZIP_ENTRIES) {
    throw new ResourceLimitError(
      `${format} ZIP exceeds maximum entry count (${MAX_ZIP_ENTRIES}).`,
    );
  }
  if (directorySize > MAX_ZIP_CENTRAL_DIRECTORY_BYTES) {
    throw new ResourceLimitError(
      `${format} ZIP central directory exceeds maximum size (${MAX_ZIP_CENTRAL_DIRECTORY_BYTES} bytes).`,
    );
  }

  if (directoryStart + directorySize !== directoryEnd) {
    throw new DocumentParseError(
      `Could not read ${format} document: malformed ZIP central directory.`,
    );
  }
  let offset = directoryStart;
  let actualEntries = 0;
  while (offset < directoryEnd) {
    const signature = directoryEnd - offset >= 4 ? view.getUint32(offset, true) : 0;
    if (signature === ZIP_CENTRAL_SIGNATURE_SIGNATURE) {
      if (offset + 6 <= directoryEnd && offset + 6 + view.getUint16(offset + 4, true) === directoryEnd) {
        offset = directoryEnd;
        break;
      }
    }
    if (signature !== ZIP_CENTRAL_FILE_SIGNATURE || offset + 46 > directoryEnd) {
      throw new DocumentParseError(
        `Could not read ${format} document: malformed ZIP central directory.`,
      );
    }
    const recordSize =
      46 +
      view.getUint16(offset + 28, true) +
      view.getUint16(offset + 30, true) +
      view.getUint16(offset + 32, true);
    offset += recordSize;
    if (offset > directoryEnd) {
      throw new DocumentParseError(
        `Could not read ${format} document: truncated ZIP central directory.`,
      );
    }
    if (++actualEntries > MAX_ZIP_ENTRIES) {
      throw new ResourceLimitError(
        `${format} ZIP exceeds maximum entry count (${MAX_ZIP_ENTRIES}).`,
      );
    }
  }
  if (offset !== directoryEnd || actualEntries !== entryCount) {
    throw new DocumentParseError(
      `Could not read ${format} document: inconsistent ZIP central directory.`,
    );
  }
}

/**
 * Read selected entries from a ZIP archive. Only the requested entries are inflated, and a declared
 * size above either configured decompression limit is rejected before any allocation.
 */
export function readZipEntries(
  data: Uint8Array,
  wanted: readonly string[],
  format: string,
  limits?: ResourceLimits | null,
): Map<string, Uint8Array> {
  const limit = limits?.maxDecompressedBytes ?? undefined;
  const totalLimit = limits?.maxTotalDecompressedBytes ?? undefined;
  let declaredTotal = 0;
  try {
    checkZipDirectory(data, format);
    const files = unzipSync(data, {
      filter(file) {
        if (
          file.originalSize > 0 &&
          (file.size === 0 || file.originalSize > file.size * MAX_ZIP_COMPRESSION_RATIO)
        ) {
          throw new ResourceLimitError(
            `${format} part ${file.name} exceeds the maximum ZIP compression ratio ` +
              `(${MAX_ZIP_COMPRESSION_RATIO}:1).`,
          );
        }
        if (totalLimit !== undefined) {
          if (file.originalSize > totalLimit - declaredTotal) {
            throw new ResourceLimitError(
              `${format} ZIP exceeds configured maxTotalDecompressedBytes (${totalLimit}).`,
            );
          }
          declaredTotal += file.originalSize;
        }
        if (!wanted.includes(file.name)) return false;
        if (limit !== undefined && file.originalSize > limit) {
          throw new ResourceLimitError(
            `${format} part ${file.name} exceeds configured maxDecompressedBytes (${limit}).`,
          );
        }
        return true;
      },
    });
    return new Map(Object.entries(files));
  } catch (error) {
    if (error instanceof ApiFormatFixError) throw error;
    throw new DocumentParseError(`Could not read ${format} document: ${describeError(error)}`, {
      cause: error,
    });
  }
}

const utf8 = new TextDecoder("utf-8");

// saxes resolves namespaces in time proportional to the nesting depth, so unbounded depth is quadratic.
const MAX_XML_DEPTH = 256;

export interface XmlHandlers {
  readonly opentag?: (tag: SaxesTagNS) => void;
  readonly closetag?: (tag: SaxesTagNS) => void;
  /** Called for both character data and CDATA sections. */
  readonly text?: (text: string) => void;
}

/** Stream XML through a namespace-aware parser; errors from handlers propagate unchanged. */
export function parseXml(source: Uint8Array, format: string, handlers: XmlHandlers): void {
  const parser = new SaxesParser({ xmlns: true });
  let depth = 0;
  parser.on("opentag", (tag) => {
    if (++depth > MAX_XML_DEPTH) {
      throw new DocumentParseError(
        `Could not read ${format} document: XML nesting is deeper than ${MAX_XML_DEPTH} levels.`,
      );
    }
    handlers.opentag?.(tag);
  });
  parser.on("closetag", (tag) => {
    handlers.closetag?.(tag);
    depth--;
  });
  if (handlers.text) {
    parser.on("text", handlers.text);
    parser.on("cdata", handlers.text);
  }
  try {
    parser.write(utf8.decode(source)).close();
  } catch (error) {
    if (error instanceof ApiFormatFixError) throw error;
    throw new DocumentParseError(`Could not read ${format} document: ${describeError(error)}`, {
      cause: error,
    });
  }
}

export function attribute(tag: SaxesTagNS, namespace: string, local: string): string | undefined {
  for (const candidate of Object.values(tag.attributes)) {
    if (candidate.uri === namespace && candidate.local === local) return candidate.value;
  }
  return undefined;
}
