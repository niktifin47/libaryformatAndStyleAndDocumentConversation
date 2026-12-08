import { readFile } from "node:fs/promises";
import { TextDecoder } from "node:util";

import { InvalidOptionError } from "./errors.ts";
import type { ColorScheme, Template } from "./models.ts";
import { resolveStyle } from "./style.ts";

export const PREVIEW = "# Theme preview\n\nA paragraph with **emphasis**.\n\n- First item\n- Second item\n";

function section(value: unknown, name: string, fields: readonly string[]): Record<string, unknown> {
  if (typeof value === "object" && value !== null && !Array.isArray(value)
      && Object.keys(value).every((key) => fields.includes(key))) {
    return value as Record<string, unknown>;
  }
  throw new InvalidOptionError(`${name} must be an object with fields: ${fields.join(", ")}.`);
}

function stringField(value: unknown, field: string): string {
  if (typeof value !== "string" || !value.trim()) {
    throw new InvalidOptionError(`${field} must be a nonempty string.`);
  }
  return value;
}

function numberField(value: unknown, field: string): number {
  if (typeof value !== "number") throw new InvalidOptionError(`${field} must be a number.`);
  return value;
}

export async function loadStyle(path: string): Promise<{
  preset: string | Template;
  colorScheme?: ColorScheme;
}> {
  const bytes = await readFile(path);
  try {
    const data = section(
      JSON.parse(new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes)),
      "Configuration", ["colorScheme", "template"],
    );
    if (!Object.keys(data).length) {
      throw new InvalidOptionError("Configuration must define template or colorScheme.");
    }
    let preset: string | Template = "formal";
    let colorScheme: ColorScheme | undefined;
    if (Object.hasOwn(data, "template")) {
      const fields = section(data.template, "template", [
        "colorScheme", "fontFamily", "fontSizePt", "headingSizePt",
      ]);
      preset = {
        name: "custom",
        fontFamily: stringField(fields.fontFamily, "fontFamily"),
        fontSizePt: numberField(fields.fontSizePt, "fontSizePt"),
        headingSizePt: numberField(fields.headingSizePt, "headingSizePt"),
        colorScheme: stringField(Object.hasOwn(fields, "colorScheme") ? fields.colorScheme : "navy", "colorScheme"),
      };
      resolveStyle(preset);
    }
    if (Object.hasOwn(data, "colorScheme")) {
      const fields = section(data.colorScheme, "colorScheme", ["accent", "background", "heading", "text"]);
      colorScheme = {
        name: "custom",
        text: stringField(fields.text, "text"),
        heading: stringField(fields.heading, "heading"),
        accent: stringField(fields.accent, "accent"),
        background: stringField(Object.hasOwn(fields, "background") ? fields.background : "#ffffff", "background"),
      };
      resolveStyle(preset, colorScheme);
    }
    return { preset, colorScheme };
  } catch (error) {
    if (!(error instanceof InvalidOptionError || error instanceof SyntaxError || error instanceof TypeError)) throw error;
    throw new InvalidOptionError(`Invalid style configuration '${path}': ${error.message}`, { cause: error });
  }
}
