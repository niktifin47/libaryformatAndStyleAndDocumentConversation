# Security notes

## Threat model and limits
- **Input is untrusted.** Parsers run on caller-provided files/bytes; malformed or hostile documents can trigger excessive CPU/memory use in third-party libraries (python-docx, pypdf, striprtf, odfpy, ReportLab, PDFBox on Android).
- **ZIP limits are partial guardrails.** ZIP archives are limited to 10,000 entries and a 16 MiB central directory; any entry with a compression ratio above 900:1 is rejected. XML nesting is limited to 256 levels in DOCX/ODT, HTML nesting to 512 elements, and Python/npm RTF group nesting to 256 with control words no longer than 32 characters. Android does not read ODT, HTML, or RTF input.
- **ResourceLimits are guardrails, not a sandbox.** They can reject oversized inputs/pages/text, but they do not guarantee bounded intermediate allocations for every parser or format. In particular, PDF page and text limits are checked after the PDF library has opened the file; they do not bound initial parser memory or CPU.
- **Hidden-character scanning is not malware detection.** Findings highlight suspicious invisible/control characters for review; cleanup is opt-in. The library does not verify authenticity, detect exploits, or inspect images/signatures/embedded objects.
- **Path safety is the caller's responsibility.** File conversion uses supplied paths; applications exposed to untrusted path input must constrain paths to allowed directories and protect temporary files.

## Safe usage recommendations
- Set max_input_bytes, max_pdf_pages, max_text_chars, max_decompressed_bytes, and max_total_decompressed_bytes when appropriate for untrusted inputs.
- Install only required optional extras and keep dependencies updated; monitor upstream advisories.
- Disable interactive prompts in automation (--remove-hidden-characters when cleanup is intended) and handle errors without exposing sensitive paths/content.
- Review CodeQL and CI results independently; passing tests/builds are not a security guarantee.

## Archive and legacy-input test inventory

The shared [hostile-input parameters](../test-fixtures/hostile-inputs.json)
describe generated cases, not a collection of binary documents. The
[cross-platform contract](../test-fixtures/cross-platform-contract.json) also
contains RTF cases shared by Python and npm. Android does not read RTF,
ODT, or HTML, so those input checks do not apply there.

| Area | Existing evidence | Remaining investigation |
| --- | --- | --- |
| ZIP limits | Python and npm exercise entry count, total-decompressed size, and compression ratio immediately below, at, and above their limits for DOCX and ODT; Android exercises those boundaries for DOCX. All three check central-directory size boundaries for DOCX and reject the tested truncated compressed document entry. | Review malformed metadata differences below; the ratio fixture verifies its compressed size before checking the limit. |
| XML | Python and npm test depths 255, 256 and 257 for DOCX document, styles and numbering XML and ODT content XML. Android tests those depths for document and numbering XML; it does not parse styles. All three reject the tested malformed and prematurely ended parsed DOCX XML. | Other package parts are not covered by these focused depth tests. |
| Per-part limits | Python tests an oversized XML part without inflating it; Python, npm, and Android check DOCX styles and numbering independently below, at, and above the per-part limit. Android also checks document XML at those boundaries. | Preserve these independent checks when changing package readers. |
| ODT | Python and npm check nested spans, whitespace, tabs, and line breaks with exact archive resource limits and reject limits one byte too small. Both also check bounded space expansion. | Preserve whitespace and resource-limit checks together. |
| RTF | Python and npm test code pages, unknown-page fallback, group and control-word limits, deterministic generated inputs, escaped braces with a nested hidden destination, and Unicode controls with explicit expected text. | Review the recorded nested code-page transition difference below. |
| HTML | Python and npm test depths 511 and 512 and rejection at 513, malformed nesting, and deterministic generated inputs. Python additionally checks void elements. An unclosed script suppresses the remaining input in the tested case. | Preserve explicit depth errors and the recorded extraction behavior; these cases do not cover every malformed tree. |

The corresponding tests are in
[Python's renderer tests](../Linux_MacOs_Windows%20support/tests/test_renderer.py),
[npm's format tests](../npm%20package/test/formats.test.ts),
[npm's archive tests](../npm%20package/test/archive.test.ts), and
[Android's API tests](../mobile%20development%20support/android/src/test/kotlin/com/niktifin47/apiformatfix/ApiFormatFixTest.kt).
These are coverage observations, not proof of parser safety or a claim that
the remaining cases are defects. Reuse existing tests and record reproducible
differences before proposing compatibility changes.

For a DOCX containing two `word/document.xml` entries, the Python, npm, and
Android tests currently observe text from the last entry. Android tests both
orders for document and numbering entries: the last local entry is used.
Duplicate styles are not parsed, but each duplicate part counts toward the
per-part and total limits. Python and npm likewise observe the last
`content.xml` entry in the tested ODT. These are observations, not guarantees
for malformed archives; callers needing an unambiguous archive should reject
duplicate names.

Earlier Android revisions accepted a document or numbering part containing
`<root><child>` at EOF. The reader now rejects that incomplete XML with
`DocumentParseException`, while styles remain unparsed. The Robolectric tests
also cover empty XML, mismatched tags, and multiple roots.

For the tested ZIPs, an inconsistent per-disk entry count was accepted by
Python 3.14.7 but rejected by npm and Android. A central-directory offset
incremented by one byte produced a bare `ValueError` for Python DOCX, a
`DocumentParseError` for Python ODT, and a parse error in npm. Android now
rejects the tested inconsistent offset, entry sizes, CRC, method, and local
header metadata. All three rejected the tested damaged directory signature.
These are observations, not a general validation guarantee; investigate
Python error normalization separately.

For the RTF input `{\rtf1\ansi\ansicpg1252 \'e9 {\ansicpg1251 \'cf} \'e9}`,
Python with striprtf 0.0.35 produced `é П й`, while npm on Node 26.13.1
produced `é Ï é` (each followed by a newline). The separate regression tests
record these observations; they do not establish which interpretation is
correct. Android does not support RTF input. Decide the intended scoped
code-page behavior before changing either reader.

These checks do not establish when the remaining cross-platform differences
arose. Apart from the explicitly described Android hardening, this inventory
does not change those parsing or error contracts.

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

Malformed DOCX XML and ZIP error summaries do not include parser messages.
Underlying causes may still contain input data and must not be exposed in logs
or user-facing diagnostics without appropriate protection. Android file
conversion and its destination-replacement limitations are described in the
[integration guide](ANDROID_INTEGRATION.md#file-conversion).

### Objective V case map

| Case and owner | Android regression evidence |
| --- | --- |
| V01 [#365](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/365) | Harmless local-file and loopback entity/DTD sentinels for both parsed XML parts. |
| V02 [#201](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/201) | Truncated headers and payloads, invalid names, unsupported methods and inconsistent ZIP metadata. |
| V03 [#202](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/202) | Both duplicate orders for document, numbering and styles, with per-part and total accounting. |
| V04 [#203](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/203), [#204](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/204) | Parsed XML depth 255/256/257 and malformed or prematurely ended XML. |
| V05 [#205](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/205), [#200](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/200) | Document, styles and numbering per-part boundaries and total ZIP-entry accounting. |
| V06 [#283](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/283) | Strict UTF-8 failures for byte conversion, inspection and file-buffer boundaries. |
| V07 [#282](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/282) | Byte and code-point limits for ASCII, supplementary characters, combining sequences and empty input. |
| V08 [#221](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/221) | Exact escaped HTML in headings, paragraphs and lists. |
| V09 [#366](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/366) | File conversion, stream failures, cleanup and destination preservation. |
| V10 [#367](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/367) | The bounded suite below and a seeded XML depth-guard removal. |

From `mobile development support`, run the bounded JVM suite:

```shell
./gradlew :android:testDebugUnitTest --tests 'com.niktifin47.apiformatfix.ApiFormatFixTest' --tests 'com.niktifin47.apiformatfix.AtomicFileConversionTest' --tests 'com.niktifin47.apiformatfix.HtmlSnapshotTest' --no-daemon --console=plain
```

In a local seeded check, removing the document XML depth guard made the hostile
fixture test fail; the guard was restored. The fixtures and configured
boundaries are deterministic, but these tests do not establish a CPU or memory
sandbox. Android device coverage remains separate from Robolectric.

## PDF isolation example

The benchmark script can generate a reproducible synthetic stress sample or measure a
local PDF. It reports elapsed extraction time, Python's traced heap peak, and peak
process resident memory (Windows peak working set or Unix maximum RSS). The process
measurement includes Python startup and, for generated samples, PDF generation; it
does not isolate parser-only memory:

```shell
python scripts/measure_pdf_resources.py
python scripts/measure_pdf_resources.py ./local-sample.pdf
python scripts/measure_pdf_resources.py --pages 1000 --chars-per-page 2048
```

### Measurement scope

Treat these results as observations about named samples and pinned runtimes, not as
PDF parser worst-case guarantees. For repeatable comparisons, use deterministic,
legally shareable fixtures and record each sample's hash, byte size, page count,
runtime, parser version, and configured limits without recording document contents.
Never use private user documents as benchmark fixtures.

### Cross-format benchmark input policy

Benchmark inputs must be synthetic, author-controlled, and redistributable. They
must not contain private documents, customer data, credentials, external URLs, or
unlicensed third-party material. Generated binary documents use fixed seeds,
fixed metadata, and repository-controlled generator code; source text uses short,
non-sensitive sentences and Unicode boundary cases already covered by the shared
fixtures.

Define one small baseline and one bounded scale-up for every measured format:

| Format or operation | Small baseline | Scale-up and boundaries |
| --- | --- | --- |
| Plain text and Markdown | A short UTF-8 document with one paragraph and a few block transitions | A larger deterministic text stream; cover headings, lists, mixed newlines, terminal newline, and Unicode |
| DOCX extraction/rendering | A small repository-generated archive with paragraphs, one list, and basic styling | Separate nested-list, numbering, table, wrap, tab, and long-token cases; keep archive and ZIP expansion bounded |
| ODT and RTF extraction | A small deterministic document using supported paragraphs, lists, and basic text | Separate paragraph/list transitions, markup boundaries, malformed controls, and supported code-page behavior |
| HTML | A small escaped document with headings, paragraphs, and both list types | Separate entity-looking text, deep but bounded nesting, malformed tags, and hidden-character inputs |
| PDF extraction | Generated ordinary text and one or more pages | Separate high page count, indirect object graph, compressed streams, images, malformed/truncated controls, and configured limits |
| Output generation | A shared document fixture converted to one supported output format | Repeat Markdown, HTML, DOCX, and PDF generation separately; isolate layout-heavy PDF work |

Keep format parsing, extraction, rendering, and output timing as separate
measurements. Do not report one aggregate conversion time as evidence for a parser
or renderer component. Record peak process memory and elapsed time separately from
language-heap measurements; preserve the platform-specific caveats in the metric
checklist below.

External fixtures require an explicit redistribution permission or license, a
source URL or provenance record, fixed runtime/tool versions, a SHA-256 digest,
and a review that excludes private payloads. Where an external fixture is
unavailable or its permissions are unclear, use a repository-generated synthetic
fixture instead. Reproduce all generated samples in disposable offline workers
and compare hashes and fixed boundaries after changing a generator or parser
dependency.

Measure one sample per disposable, offline worker with read-only input, bounded
memory and CPU, and a host-side timeout. Record elapsed time, peak process memory,
and extracted text size separately; Python's `tracemalloc` value is Python heap
only, not process memory. Include ordinary text, high-page-count, complex-object,
compressed-stream or image-heavy, and malformed/truncated samples where safe
fixtures are available. Record timeout, memory-limit, and parse failures as
outcomes rather than treating them as successful bounded parses.

Keep parser measurements separate from the library's `max_input_bytes`,
`max_pdf_pages`, and `max_text_chars` checks: page and text limits are applied only
after the PDF library opens the document. Report the largest measured sample and
its environment explicitly; do not generalize it into a guaranteed upper bound.
The existing synthetic runs establish a reproducible baseline, not hostile-input
bounds. Retain the current PDF behavior and limits until isolated measurements
show a repeatable problem; do not infer a new parser limit from synthetic samples
alone.

### Reproducibility contract

Record the repository commit, command line, runtime version, parser and generator
versions, OS/architecture, device or emulator identity, sample hash, byte size,
page/object/image counts, configured library and process limits, result, and
failure/exit status. Do not record PDF contents or private file paths.

From the repository root, the current Python measurements can be reproduced with
an editable install and the exact versions used for the recorded Windows run:

```shell
git rev-parse HEAD
python -VV
python -m pip install -e "./Linux_MacOs_Windows support[pdf]" "pypdf==7.0.1" "reportlab==5.1.0"
python scripts/measure_pdf_resources.py
python scripts/measure_pdf_resources.py --pages 1000 --chars-per-page 2048
python scripts/measure_pdf_resources.py --object-graph-nodes 10000
python scripts/measure_pdf_resources.py --compressed-stream-pages 10
python scripts/measure_pdf_resources.py --image-count 16
python scripts/compare_pdf_limits.py --pages 8 --chars-per-page 64
python scripts/probe_pdf_constraints.py
```

The focused tests run the object-graph, compressed-stream, and image-heavy
measurements in separate child processes; the direct commands above run in the
calling process. Generated files are not persisted. Run the focused tests from
the Python package directory so repository-relative resource paths match CI:

```shell
cd "Linux_MacOs_Windows support"
python -m pytest tests/test_pdf_benchmark.py
```

For Node.js, `npm ci` installs the lockfile's pdf.js and PDFKit versions. From
the repository root:

```shell
node --version
npm --version
npm --prefix "npm package" ci
node --experimental-strip-types "npm package/scripts/measure-pdf-resources.ts"
node --experimental-strip-types "npm package/scripts/measure-pdf-resources.ts" --pages 1000 --chars-per-page 2048
```

On Windows PowerShell installations that block `npm.ps1`, use `npm.cmd` for the
`npm` commands above.

For Android, use one fresh emulator or physical device per run, record the
model, OS/API level, ABI, heap class and total RAM, and capture the benchmark
log after the instrumentation test:

```shell
cd "mobile development support"
./gradlew :android:connectedDebugAndroidTest --tests com.niktifin47.apiformatfix.PdfResourceBenchmarkInstrumentedTest
adb logcat -d -s PdfResourceBenchmark:I
```

On Windows, use `.\gradlew.bat` and the SDK's `adb.exe` instead. The measured
AVD name and device identity are evidence, not portable benchmark prerequisites.

### Metric and caveat checklist

Do not compare unlike measurements directly:

| Platform | Wall-time region | Memory metric | Main exclusion/caveat |
| --- | --- | --- | --- |
| Python | Extraction or indicated resolver/conversion block | Traced Python heap plus Windows peak working set or Unix maximum RSS | Process RSS starts at process launch and includes generated sample setup; `tracemalloc` excludes native parser memory |
| Node.js | PDF text extraction only | `process.resourceUsage().maxRSS` converted from KiB to bytes | Includes worker startup, generated PDF setup, and parsing; not a parser-only value |
| Android | PDF conversion only | PSS sampled every 5 ms while converting | PSS is sampled, not an OS high-water mark; AVD results do not represent physical hardware |

Use synthetic hashes as generator fingerprints, not as security guarantees.
Changing Python, ReportLab, pypdf, Node.js, pdf.js, PDFKit, PDFBox Android, an
AVD image, or generator code can change bytes, timings, and memory. Rerun the
repeatability tests and update both the environment record and hash together.
One successful run is an observation; repeat each sample enough to distinguish
noise before proposing a limit or compatibility change.

Record timeout and memory termination as distinct outcomes. A completed
process, `ResourceLimitError`/`DocumentParseError`, parser crash, host timeout,
OOM/container kill, and invalid benchmark configuration are not interchangeable.
No result from these synthetic samples proves that arbitrary PDFs are safe.

### Selected PDF samples

The repository currently has no checked-in PDF binaries. Use PDFs generated from
repository-controlled code and synthetic content for this investigation; do not
add private user documents or externally sourced PDFs with unclear redistribution
rights.

- Use `scripts/measure_pdf_resources.py` with its fixed seed for the text baseline
  and larger page-count sample.
- Generate a deterministic object-graph sample in the isolated tests for I07.
- Generate compressed-stream and image-heavy samples from synthetic text and
  programmatically created image data with the I08 benchmark options below.
- Derive malformed and truncated controls from generated valid samples rather
  than sourcing third-party documents.

PDF binaries are generated at test or benchmark runtime and are not checked in.
The generators use fixed seeds and invariant PDF metadata. Regenerate and verify
hashes when a generator or its PDF library version changes.

Generated on Windows with Python 3.14.7 and ReportLab 5.1.0; extracted with
pypdf 7.0.1:

| Sample | Generator parameters | Pages | Bytes | Extracted characters | SHA-256 |
| --- | --- | ---: | ---: | ---: | --- |
| Text baseline | 100 pages, 2,048 characters/page, seed 510 | 100 | 238,851 | 204,999 | `a176ce8fae44db394e4d7a37effd5fd293d0a7851640958c17012b73d0ac73ba` |
| Page-count scale-up | 1,000 pages, 2,048 characters/page, seed 510 | 1,000 | 2,385,037 | 2,049,999 | `25be32ff8d99ad2cbc73ea6f73ae2184e57dc861895b8458d518dc7b6055fc5f` |

On a Windows reference run (Python 3.14.7, ReportLab 5.1.0, pypdf 7.0.1), the
100-page sample yielded 204,999 characters in 1.161 seconds, with 11,721,026
bytes peak traced Python heap and 57,106,432 bytes peak process working set. The
1,000-page sample yielded 2,049,999 characters in 6.848 seconds, with 28,172,984
bytes peak traced Python heap and 86,753,280 bytes peak process working set.
These are measurements of repeatable synthetic text samples, not worst-case
guarantees; they do not model hostile images or complex object graphs.

### Isolated page-count and object-graph checks

The Python benchmark tests generate a 1,000-page PDF in a child process with a
30-second timeout and verify that `max_pdf_pages=999` rejects it. A separate
child process generates a one-page PDF with 10,000 linked indirect dictionary
objects, resolves the full chain and checks its checksum, then passes that PDF
through the public conversion API. Run:

```shell
python -m pytest tests/test_pdf_benchmark.py
python scripts/measure_pdf_resources.py --object-graph-nodes 10000
```

The object-graph sample is deterministic with pypdf 7.0.1: 707,160 bytes,
SHA-256 `f436358eee2dbbdfaf30f9a35009c6b0b2744f6bf17cec48b626d9f0ff99d1af`.
On Windows with Python 3.14.7 and pypdf 7.0.1, resolving the 10,000 nodes took
0.560079 seconds; conversion of the one-page document took 0.129234 seconds.
Peak process working set was 79,376,384 bytes and peak traced Python heap was
13,794,988 bytes. The checksum was 49,995,000 and conversion extracted no text,
as expected for its blank page.

The chain is a synthetic custom Catalog entry; the library conversion does not
traverse this private entry. The separate resolver exercises indirect-object
materialization, while conversion measures normal PDF open/page handling for
the same file. Child-process timeouts bound test duration, but these tests do
not impose a hard memory cap. Do not treat this sample as a parser worst-case
guarantee.

### Isolated compressed-stream and image checks

The Python benchmark runs each generated sample in its own child process with a
30-second test timeout:

```shell
python -m pytest tests/test_pdf_benchmark.py
python scripts/measure_pdf_resources.py --compressed-stream-pages 10
python scripts/measure_pdf_resources.py --image-count 16
```

The compressed-stream sample uses 10 pages with 100 repeated-text lines per
page; pypdf found 10 Flate-compressed page streams (9,010 compressed bytes,
208,340 decoded bytes). The image sample contains 16 distinct generated 128-by-128
RGB PNG images across four pages (786,432 decoded image bytes). On Windows with
Python 3.14.7, ReportLab 5.1.0, and pypdf 7.0.1:

| Sample | Pages | Bytes | Extracted characters | Compressed streams / bytes | Decoded image bytes | Extraction seconds | Peak process working set bytes | SHA-256 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Compressed streams | 10 | 13,358 | 176,009 | 10 / 9,010 | 0 | 0.536579 | 57,290,752 | `aea74fc7548cc7d46254a728e094fbcd7c042708c6fe60bc911d2c7e9b42c2b2` |
| Synthetic images | 4 | 990,995 | 0 | 4 / 923 | 786,432 | 0.013100 | 61,702,144 | `8ff56f249540e606a2638a83203440dbd7f96cd39677ba6cd1ccf1b1278d6dfe` |

Image count is limited to 32 and image dimensions are fixed at 128×128 for
bounded test inputs. The tests verify decompression and image-XObject counts,
then exercise normal library conversion. They do not model expensive image
rendering, malformed decoder behavior, or worst-case compression ratios, and
they impose a timeout but no hard memory cap.

### Node.js PDF measurements

From `npm package`, run:

```shell
node --experimental-strip-types scripts/measure-pdf-resources.ts
```

The script starts one fresh Node worker per sample and prints JSON with input size
and hash, extracted character count, extraction wall time, and
`process.resourceUsage().maxRSS` converted from KiB to bytes. Peak RSS includes
worker startup, PDF generation, and parsing; elapsed time covers extraction only.
The worker has a 120-second timeout, but this synthetic benchmark does not impose
an OS memory or CPU cap.

On Windows with Node.js 26.13.1, pdfkit 0.21.0, and pdfjs-dist 6.5.438:

| Sample | Pages | Bytes | Extracted characters | Extraction seconds | Peak process RSS bytes | SHA-256 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Text baseline | 100 | 66,994 | 204,999 | 0.304 | 142,979,072 | `a465ae51468b012328feff7f536162f038627b2ab51cc53713903c6c5c1c058a` |
| Page-count scale-up | 1,000 | 666,822 | 2,049,999 | 0.979 | 230,117,376 | `830248011a7da85532889160b05f1880991fe817424daf705d548e08b87cde1b` |

The 100-page sample's hash matched on a second run; measured RSS varied
slightly, as expected for process working-set measurements. These synthetic
samples do not establish worst-case behavior or parser-only memory bounds.

### Android PDF measurements

The Android instrumentation benchmark generates PDF input with PDFBox from
synthetic ASCII text, then samples the test process's PSS every 5 ms while
`ApiFormatFix` extracts the text. Run
`:android:connectedDebugAndroidTest` with a connected emulator or device. The
reported peak is the highest sampled PSS, not a continuous OS high-water mark;
it includes all memory in the instrumentation process, not just PDFBox. Input
generation occurs before timing and sampling, though retained allocations still
contribute to sampled PSS.

One emulator run on the `Medium_Phone_API_37.0` AVD reported model
`sdk_gphone64_x86_64`, Android API 37 (release 17), x86_64 ABI, 192 MiB app
memory class, and 201,326,592-byte runtime heap maximum. The emulator exposed
4,005,308 KiB total RAM. Measurements:

| Sample | Pages | Bytes | Extracted characters | Extraction seconds | Peak sampled process PSS bytes | SHA-256 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Text baseline | 100 | 53,821 | 206,600 | 2.4326486 | 78,709,760 | `f7b8d5aa43fea3e6e6d45ae84d00cdda722725c6603f769b998a1236a367988d` |
| Page-count scale-up | 1,000 | 541,434 | 2,066,000 | 15.7428909 | 148,486,144 | `b0d9165fdcbe68bf68b6a39a0230751773323362aaf5de35f924f5be552bb792` |

This is emulator evidence only, not a representative physical-device survey.
Performance and PSS on physical Android devices remain unmeasured; do not infer
device-wide limits from this single run.

### Timeout and memory-limit outcomes

Run the isolation-control probe separately from the PDF samples:

```shell
python scripts/probe_pdf_constraints.py
```

The probe starts fresh child processes. Its timeout worker sleeps for two
seconds under a 50 ms parent deadline; the parent terminates the worker and
records that forced timeout. Its memory worker receives a 192 MiB process
address/commit limit (Windows Job Object process memory on Windows,
`RLIMIT_AS` where available) and attempts a 384 MiB byte-array allocation. The
probe records a rejected Python allocation, a process terminated by the OS, or
an explicit setup failure when the platform does not expose `RLIMIT_AS`.
macOS can report `memory_limit_setup_failed` when lowering `RLIMIT_AS` below
the runner's existing process mappings is rejected; that is a documented
platform limitation, not a parser result. The probe does not use or expose
document contents.

The Windows reference run on Python 3.14.7 reported:

| Constraint | Configuration | Observed outcome |
| --- | --- | --- |
| Timeout | 50 ms deadline, 2 s worker delay | Worker terminated after 0.065214 s |
| Memory | 192 MiB process limit, 384 MiB allocation | Allocation rejected with `MemoryError` |

All current Python PDF stress tests completed within their 30-second child
timeouts. The Python benchmark's largest measured peak working set was below
the 192 MiB probe limit. The Node benchmark's worker has a 120-second timeout
and completed in under one second in the recorded runs; it does not currently
apply a hard OS-memory cap, so its RSS numbers are observations, not enforced
limits. The Android emulator completed both samples; its 148,486,144-byte peak
sampled PSS was numerically below the separately reported 192 MiB app memory
class, but PSS and heap-class values measure different things. No PDF sample
hit a timeout or memory termination in these runs.

The constraint probe validates the outer termination/enforcement mechanism; it
is not a PDF parser test and does not prove any parser is bounded. For hostile
documents, enforce CPU time, wall-clock timeout, and process/container memory
limits externally in the application or deployment environment.

### Configured limits versus observed parser activity

Run the Python comparison probe to generate one deterministic PDF and repeat
the same sample in fresh child processes:

```shell
python scripts/compare_pdf_limits.py
```

The probe accepts the exact configured boundary and then sets each limit one
below the sample's measured value. It counts `PdfReader` construction and PDF
page-text extraction calls separately; reported RSS includes sample generation
and Python/runtime startup. A Windows reference run with 8 pages and 64
characters per page produced these results:

| Limit | Exact boundary | One below boundary | Observed parser stage |
| --- | --- | --- | --- |
| `max_input_bytes` | Accepted 5,018-byte PDF with one parser open and 8 page extractions | `ResourceLimitError`; 0 parser opens and 0 page extractions | Checked before PDF parser construction |
| `max_pdf_pages` | Accepted limit 8 with 8 page extractions | `ResourceLimitError`; 1 parser open and 0 page extractions | PDF opens and page count is read, then extraction is skipped |
| `max_text_chars` | Accepted raw extracted-text boundary 520 with 8 page extractions | `ResourceLimitError`; 1 parser open and all 8 page extractions completed | Entire current page is extracted before the cumulative check; rejected output is not rendered |

The raw extracted-text value was 520 code points; rendered Markdown was 527
characters after paragraph separators and the final newline. This is why the
comparison records the parser input to the text limit rather than output byte
or character length.

Cross-platform enforcement follows the same three stages:

| Limit | Python | Node.js | Android |
| --- | --- | --- | --- |
| Input bytes | In-memory size is checked first; files read at most `limit + 1` bytes | In-memory size is checked first; files read at most `limit + 1` bytes | Caller already owns the byte array, then its length is checked before PDFBox |
| PDF pages | pypdf opens and reports pages before extraction | pdf.js loads the document and reports `numPages` before `getTextContent` | PDFBox loads the `PDDocument`, then checks `numberOfPages` before `PDFTextStripper` |
| Extracted text | Checks each whole `extract_text()` result | Builds each whole page's text after `getTextContent`, then checks code points | Uses `LimitedWriter` during `PDFTextStripper.writeText` and aborts once code points exceed the limit |

Existing Python, Node, and Android PDF tests cover exact acceptance plus
one-below rejection for page and extracted-text limits, including Unicode code
points on Android/Node. Input-byte checks are separately covered by all three
test suites. The configured values are content limits only: a 5,018-byte
input can be rejected before parser startup, but a permitted PDF can still lead
to tens or hundreds of MiB of process memory. For example, the recorded
1,000-page samples had inputs around 0.5–2.4 MB while peak process metrics were
roughly 83–220 MiB, with different generators and metric definitions.

Decision: retain the existing semantics and public option names. Do not infer a
memory or CPU bound from `max_input_bytes`, `max_pdf_pages`, or `max_text_chars`;
use process/container controls from the timeout and memory-limit probe for
hostile-input isolation.

### Measured-decision and tracker reconciliation

Objective I did not produce a measured library defect that justifies changing
parser defaults, resource-limit semantics, or public compatibility:

| Observation | Decision |
| --- | --- |
| No generated sample timed out, was memory-killed, crashed, or failed unexpectedly | No production parser change |
| Input, page, and text limits accepted exact boundaries and rejected one-below boundaries | Preserve the documented limit behavior and option names |
| Page limits run after parser/page-tree load; text limits run during or after page materialization | Keep documenting the parser-startup allocation gap; do not describe these options as a sandbox |
| Memory metrics differed by runtime and included worker/device setup to different degrees | Do not compare them as a common bound or derive new defaults from them |
| Android has emulator evidence but no representative physical-device runs | Do not generalize emulator PSS to real-device safety; #191 was later closed as not planned |
| Isolation controls terminated a timed-out worker and rejected an over-limit allocation | Treat process/container isolation as the required hostile-input boundary |

A targeted production fix should be proposed only if later evidence records a
reproducible crash, timeout, unhandled parser error, cross-platform boundary
divergence, or unacceptable externally enforced resource outcome on a safe,
legally shareable sample. The proposal must identify the affected runtime,
enforcement stage, reproducing hash/environment, expected compatibility, and
focused tests before implementation. The present evidence supports no such fix.

Reconciliation for the related trackers:

- **#92 / D10:** retain the closed state. Its deterministic benchmark and
  caveats remain the original investigation; #390 adds Objective I evidence and
  explicitly corrects any reading of "worst case" as a universal guarantee.
- **#82 / Objective D:** the tracker and its D01-D15 issues are closed.
  Their repository milestones were still open with no open issues when checked
  on 2026-12-23; their status requires separate human review and approval.
- **#185 / Objective I:** the tracker is closed, and #191 was closed as not
  planned without representative Android evidence. Related device work remains
  open in #375 and #376; closure does not establish physical-device safety.

For genuinely hostile PDFs, execute the conversion in a disposable, offline
container whose image already has pinned package versions and its PDF extra
installed. The following Linux-shell example starts a read-only, non-networked
container, mounts input read-only, gives output a separate writable mount, caps
CPU/memory/process count, and applies a host-side wall-clock deadline:

```shell
timeout 120s docker run --rm \
  --network=none --cpus=1 --memory=256m --memory-swap=256m --pids-limit=64 \
  --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --mount "type=bind,src=$PWD/input,dst=/input,readonly" \
  --mount "type=bind,src=$PWD/output,dst=/output" \
  YOUR_PINNED_IMAGE \
  api-format-fix /input/untrusted.pdf /output/text.md \
    --max-input-bytes 20000000 --max-pdf-pages 200 --max-text-chars 2000000
```

Create the output directory before running the container and choose an image
whose digest and parser versions are recorded. `max_input_bytes`,
`max_pdf_pages`, and `max_text_chars` remain defense-in-depth checks; the
container memory, CPU, PID, network, and filesystem controls are the actual
isolation boundary. Run the container from an orchestrator that discards it and
retains only sanitized logs/metadata. Record the exit status, including host
timeout and OOM/container termination, rather than inspecting untrusted content
in the long-lived service.
