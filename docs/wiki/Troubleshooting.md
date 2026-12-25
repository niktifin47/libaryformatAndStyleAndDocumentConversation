# CLI troubleshooting

## Input or output format is unsupported

**Cause:** the extension or explicit format override is not available in the
installed runtime.

**Fix:** run `api-format-fix --diagnostics`, inspect the supported input/output
lists, and use a supported extension or format override.

## `--input-format` is required

**Cause:** stdin (`-`) has no filename extension to infer.

**Fix:** supply `--input-format md`, `docx`, or another supported input name.

## `--output-format` is required

**Cause:** stdout or batch mode does not provide an unambiguous output extension.

**Fix:** supply `--output-format` with a supported output format.

## Input file was not found

**Cause:** the source path does not exist or is not readable.

**Fix:** verify the path and file permissions, then retry. User-supplied paths
should be constrained to an allowed directory.

## Batch destination already exists

**Cause:** the planned destination file exists, or multiple inputs would produce
the same case-insensitive name.

**Fix:** use a fresh output directory or rename inputs. Completed earlier batch
outputs are not rolled back.

## Invalid or missing style configuration

**Cause:** the JSON is malformed, lacks `template` and `colorScheme`, or contains
unknown/invalid fields.

**Fix:** use valid JSON and finite positive font sizes, six-digit hex palette
values, and a supported font name.

## Configured resource limit exceeded

**Cause:** input bytes, PDF pages, extracted text, or ZIP/XML expansion reached
a caller-supplied limit.

**Fix:** inspect the specific limit reported in the error and increase or remove
it only if the input is trusted and process memory is already bounded.
