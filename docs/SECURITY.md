# Security notes

## Threat model and limits
- **Input is untrusted.** Parsers run on caller-provided files/bytes; malformed or hostile documents can trigger excessive CPU/memory use in third-party libraries (python-docx, pypdf, striprtf, odfpy, ReportLab, PDFBox on Android).
- **ZIP limits are partial guardrails.** ZIP archives are limited to 10,000 entries and a 16 MiB central directory; any entry with a compression ratio above 900:1 is rejected. XML nesting is limited to 256 levels in DOCX/ODT, HTML nesting to 512 elements, and Python/npm RTF group nesting to 256 with control words no longer than 32 characters. Android does not read ODT, HTML, or RTF input.
- **ResourceLimits are guardrails, not a sandbox.** They can reject oversized inputs/pages/text, but they do not guarantee bounded intermediate allocations for every parser or format. In particular, PDF page and text limits are checked after the PDF library has opened the file; they do not bound initial parser memory or CPU.
- **Hidden-character scanning is not malware detection.** Findings highlight suspicious invisible/control characters for review; cleanup is opt-in. The library does not verify authenticity, detect exploits, or inspect images/signatures/embedded objects.
- **Path safety is the caller's responsibility.** `format_file` uses supplied paths; applications exposed to untrusted path input must constrain paths to allowed directories.

## Safe usage recommendations
- Set max_input_bytes, max_pdf_pages, max_text_chars, max_decompressed_bytes, and max_total_decompressed_bytes when appropriate for untrusted inputs.
- Install only required optional extras and keep dependencies updated; monitor upstream advisories.
- Disable interactive prompts in automation (--remove-hidden-characters when cleanup is intended) and handle errors without exposing sensitive paths/content.
- Review CodeQL and CI results independently; passing tests/builds are not a security guarantee.

## Android DOCX XML and HTML regression evidence

Android disables `FEATURE_PROCESS_DOCDECL` in both XML readers:
`word/document.xml` and `word/numbering.xml`. `word/styles.xml` is size-checked
but not parsed. The V01 Robolectric SDK 35 regression uses a temporary,
non-sensitive sentinel file and a loopback-only HTTP responder: external entity
references fail with `DocumentParseException` and an XML parser cause, external
DTDs are not fetched, and styles declarations are ignored. No external host or
real user file is used. The sentinel is not expanded into output or diagnostics.
This is JVM parser evidence, not a guarantee for every Android device/provider;
device checks remain a separate objective.

The V08 HTML regression checks exact heading, paragraph, unordered-list and
ordered-list output for tags, quotes, ampersands and entity-looking text.
Input stays escaped text through both text and context-taking entry points.
Android HTML input remains unsupported.

## PDF isolation example

The benchmark script can generate a reproducible synthetic stress sample or measure a
local PDF. It reports elapsed extraction time and Python's traced heap peak; it is
not a malicious-document corpus and does not include native allocations:

```shell
python scripts/measure_pdf_resources.py
python scripts/measure_pdf_resources.py ./local-sample.pdf
python scripts/measure_pdf_resources.py --pages 1000 --chars-per-page 2048
```

On one Windows reference run (Python 3.14.7, pypdf 7.0.1), the default synthetic
sample was 238,851 bytes and yielded 204,999 characters in 2.080 seconds with
11,721,312 bytes of traced Python heap. A 1,000-page sample was 2,385,037 bytes
and yielded 2,049,999 characters in 7.786 seconds with 28,375,084 bytes of
traced heap. These are measurements of repeatable synthetic text samples, not
worst-case guarantees; they exclude native allocations and do not model hostile
images or complex object graphs.

For genuinely hostile PDFs, execute the conversion in a disposable, offline container
whose image already has a pinned package version and its PDF extra installed. The
following Linux-shell example mounts only the input read-only and gives output a
separate writable directory:

```shell
docker run --rm --network=none --memory=256m --cpus=1 --pids-limit=64 --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --mount "type=bind,src=$PWD/input,dst=/input,readonly" \
  --mount "type=bind,src=$PWD/output,dst=/output" \
  YOUR_PINNED_IMAGE \
  api-format-fix /input/untrusted.pdf /output/text.md \
    --max-input-bytes 20000000 --max-pdf-pages 200 --max-text-chars 2000000
```

Create the output directory before running the container. Apply a host-side timeout
as well: container CPU and memory limits do not guarantee a maximum wall-clock time.
