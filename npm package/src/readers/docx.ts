import { attribute, parseXml, readZipEntries } from "../archive.ts";
import { DocumentParseError } from "../errors.ts";
import { checkTextSize } from "../limits.ts";
import { createDocument } from "../models.ts";
import type { BlockKind, Document, DocumentBlock, ResourceLimits } from "../models.ts";
import { codePointLength, stripPy } from "../text.ts";

const WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";

interface Styles {
  readonly names: Map<string, string>;
  defaultName: string;
}

function isOn(value: string | undefined): boolean {
  return value === "1" || value === "true" || value === "on";
}

function readStyles(xml: Uint8Array | undefined): Styles {
  const styles: Styles = { names: new Map(), defaultName: "normal" };
  if (!xml) return styles;

  let current: { id: string; isDefault: boolean } | null = null;
  parseXml(xml, "DOCX", {
    opentag(tag) {
      if (tag.uri !== WORD) return;
      if (tag.local === "style") {
        current =
          attribute(tag, WORD, "type") === "paragraph"
            ? {
                id: attribute(tag, WORD, "styleId") ?? "",
                isDefault: isOn(attribute(tag, WORD, "default")),
              }
            : null;
      } else if (tag.local === "name" && current) {
        const name = attribute(tag, WORD, "val");
        if (name !== undefined) {
          styles.names.set(current.id, name);
          if (current.isDefault) styles.defaultName = name;
        }
      }
    },
    closetag(tag) {
      if (tag.uri === WORD && tag.local === "style") current = null;
    },
  });
  return styles;
}

interface NumberingLevel {
  readonly kind: "list_item" | "ordered_item";
  readonly start: number;
}

function readNumbering(xml: Uint8Array | undefined): Map<string, NumberingLevel> {
  const resolved = new Map<string, NumberingLevel>();
  if (!xml) return resolved;

  const abstractLevels = new Map<string, Map<number, NumberingLevel>>();
  let number: {
    readonly id: string;
    abstractId: string | undefined;
    readonly overrides: Map<number, Partial<NumberingLevel>>;
  } | undefined;
  let abstractId: string | undefined;
  let overrideLevel: number | undefined;
  let currentLevel:
    | { readonly level: number; readonly isOverride: boolean; format?: string; start?: number }
    | undefined;

  parseXml(xml, "DOCX", {
    opentag(tag) {
      if (tag.uri !== WORD) return;
      if (tag.local === "abstractNum") {
        abstractId = attribute(tag, WORD, "abstractNumId");
      } else if (tag.local === "num") {
        const id = attribute(tag, WORD, "numId");
        number = id === undefined ? undefined : { id, abstractId: undefined, overrides: new Map() };
      } else if (tag.local === "lvlOverride" && number) {
        const value = Number.parseInt(attribute(tag, WORD, "ilvl") ?? "0", 10);
        overrideLevel = Number.isSafeInteger(value) && value >= 0 ? value : 0;
      } else if (tag.local === "lvl") {
        const value = Number.parseInt(attribute(tag, WORD, "ilvl") ?? String(overrideLevel ?? 0), 10);
        currentLevel = {
          level: Number.isSafeInteger(value) && value >= 0 ? value : 0,
          isOverride: overrideLevel !== undefined,
        };
      } else if (tag.local === "abstractNumId" && number) {
        number.abstractId = attribute(tag, WORD, "val");
      } else if (tag.local === "numFmt" && currentLevel) {
        currentLevel.format = attribute(tag, WORD, "val");
      } else if (tag.local === "start" && currentLevel) {
        const value = Number.parseInt(attribute(tag, WORD, "val") ?? "1", 10);
        currentLevel.start = Number.isSafeInteger(value) && value > 0 ? value : 1;
      } else if (tag.local === "startOverride" && number && overrideLevel !== undefined) {
        const value = Number.parseInt(attribute(tag, WORD, "val") ?? "1", 10);
        number.overrides.set(overrideLevel, {
          ...number.overrides.get(overrideLevel),
          start: Number.isSafeInteger(value) && value > 0 ? value : 1,
        });
      }
    },
    closetag(tag) {
      if (tag.uri !== WORD) return;
      if (tag.local === "lvl" && currentLevel) {
        if (currentLevel.isOverride && number) {
          const current = number.overrides.get(currentLevel.level);
          const start = current?.start ?? currentLevel.start;
          number.overrides.set(currentLevel.level, {
            ...current,
            ...(currentLevel.format === undefined
              ? {}
              : { kind: currentLevel.format === "bullet" ? "list_item" : "ordered_item" }),
            ...(start === undefined ? {} : { start }),
          });
        } else if (abstractId !== undefined) {
          const levels = abstractLevels.get(abstractId) ?? new Map<number, NumberingLevel>();
          levels.set(currentLevel.level, {
            kind: currentLevel.format === "bullet" ? "list_item" : "ordered_item",
            start: currentLevel.start ?? 1,
          });
          abstractLevels.set(abstractId, levels);
        }
        currentLevel = undefined;
      } else if (tag.local === "lvlOverride") {
        overrideLevel = undefined;
      } else if (tag.local === "num" && number) {
        const levels = new Map(abstractLevels.get(number.abstractId ?? "") ?? []);
        for (const [level, override] of number.overrides) {
          const base = levels.get(level) ?? { kind: "list_item", start: 1 };
          levels.set(level, { ...base, ...override });
        }
        for (const [level, definition] of levels) {
          resolved.set(`${number.id}:${level}`, definition);
        }
        number = undefined;
      } else if (tag.local === "abstractNum") {
        abstractId = undefined;
      }
    },
  });
  return resolved;
}

interface Paragraph {
  readonly depth: number;
  styleId: string | undefined;
  list: boolean;
  numId: string | undefined;
  level: number;
  text: string;
}

/** Extract paragraphs, headings, and list items from a DOCX file; layout and embedded content are dropped. */
export function readDocx(data: Uint8Array, limits?: ResourceLimits | null): Document {
  const entries = readZipEntries(
    data,
    ["word/document.xml", "word/styles.xml", "word/numbering.xml"],
    "DOCX",
    limits,
  );
  const documentXml = entries.get("word/document.xml");
  if (!documentXml) {
    throw new DocumentParseError("Could not read DOCX document: missing word/document.xml.");
  }
  const styles = readStyles(entries.get("word/styles.xml"));
  const numbering = readNumbering(entries.get("word/numbering.xml"));

  const blocks: DocumentBlock[] = [];
  let textSize = 0;
  const path: string[] = [];
  let current: Paragraph | null = null;
  let inPPr = false;
  let inText = false;
  let skipDepth = 0;

  const finish = (paragraph: Paragraph): void => {
    if (!stripPy(paragraph.text)) return;
    textSize += codePointLength(paragraph.text);
    checkTextSize(textSize, ".docx", limits);

    const styleName = (
      paragraph.styleId === undefined
        ? styles.defaultName
        : (styles.names.get(paragraph.styleId) ?? paragraph.styleId)
    ).toLowerCase();
    let kind: BlockKind = "paragraph";
    if (styleName.startsWith("heading")) {
      const level = Math.min(Number.parseInt(/\d+/.exec(styleName)?.[0] ?? "1", 10), 6);
      kind = `heading${level}` as BlockKind;
    } else if (styleName.includes("list") || paragraph.list) {
      kind = /number|ordered/.test(styleName) ? "ordered_item" : "list_item";
    }
    const definition =
      paragraph.numId === undefined
        ? undefined
        : numbering.get(`${paragraph.numId}:${paragraph.level}`);
    if (!styleName.startsWith("heading") && definition) kind = definition.kind;
    const listGroup =
      definition && (kind === "list_item" || kind === "ordered_item")
        ? paragraph.numId
        : undefined;
    const previous = blocks.length > 0 ? blocks[blocks.length - 1] : undefined;
    const listStart =
      kind === "ordered_item" &&
      definition &&
      (previous?.kind !== kind || previous.listGroup !== listGroup)
        ? definition.start
        : undefined;
    blocks.push({
      kind,
      text: paragraph.text,
      ...(listGroup === undefined ? {} : { listGroup }),
      ...(listStart === undefined ? {} : { listStart }),
    });
  };

  parseXml(documentXml, "DOCX", {
    opentag(tag) {
      path.push(tag.uri === WORD ? tag.local : "");
      if (skipDepth || tag.uri !== WORD) return;
      const depth = path.length;
      const insideRun = path[depth - 2] === "r";
      switch (tag.local) {
        case "txbxContent":
          skipDepth = depth;
          break;
        case "p":
          current ??= {
            depth,
            styleId: undefined,
            list: false,
            numId: undefined,
            level: 0,
            text: "",
          };
          break;
        case "pPr":
          if (current && depth === current.depth + 1) inPPr = true;
          break;
        case "pStyle":
          if (current && inPPr && depth === current.depth + 2) {
            current.styleId = attribute(tag, WORD, "val");
          }
          break;
        case "numPr":
          if (current && inPPr && depth === current.depth + 2) current.list = true;
          break;
        case "numId":
          if (current && inPPr) current.numId = attribute(tag, WORD, "val");
          break;
        case "ilvl":
          if (current && inPPr) {
            const value = Number.parseInt(attribute(tag, WORD, "val") ?? "0", 10);
            current.level = Number.isSafeInteger(value) && value >= 0 ? value : 0;
          }
          break;
        case "t":
          if (current && insideRun) inText = true;
          break;
        case "tab":
        case "ptab":
          if (current && insideRun) current.text += "\t";
          break;
        case "br":
          if (current && insideRun) {
            const type = attribute(tag, WORD, "type");
            if (type === undefined || type === "textWrapping") current.text += "\n";
          }
          break;
        case "cr":
          if (current && insideRun) current.text += "\n";
          break;
        case "noBreakHyphen":
          if (current && insideRun) current.text += "-";
          break;
      }
    },
    text(text) {
      if (inText && current && !skipDepth) current.text += text;
    },
    closetag(tag) {
      const depth = path.length;
      if (skipDepth) {
        if (depth === skipDepth) skipDepth = 0;
      } else if (tag.uri === WORD) {
        if (tag.local === "t") {
          inText = false;
        } else if (tag.local === "pPr" && current && depth === current.depth + 1) {
          inPPr = false;
        } else if (tag.local === "p" && current && depth === current.depth) {
          finish(current);
          current = null;
        }
      }
      path.pop();
    },
  });

  return createDocument(blocks);
}
