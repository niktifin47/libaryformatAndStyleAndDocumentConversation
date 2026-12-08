import {
  ResourceLimitError,
  formatContent,
  getFormatCapabilities,
} from "@niktifin47/api-format-fix";
import assert from "node:assert/strict";

const source = "# Project update\n\n**Ready to share.**";
const capabilities = getFormatCapabilities();
assert.ok(capabilities[".md"]?.canRead && capabilities[".html"]?.canWrite);

const html: string = await formatContent(source, "md", "html", {
  preset: "friendly",
  resourceLimits: { maxInputBytes: 1024 },
});
assert.ok(html.includes("<strong>Ready to share.</strong>"));

await assert.rejects(
  formatContent(source, "md", "html", { resourceLimits: { maxInputBytes: 4 } }),
  ResourceLimitError,
);
console.log("Rejected content that exceeded the input limit.");
console.log(html);
