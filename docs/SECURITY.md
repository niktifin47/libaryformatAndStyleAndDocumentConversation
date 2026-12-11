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
`RLIMIT_AS` elsewhere) and attempts a 384 MiB byte-array allocation. The probe
records either a rejected Python allocation or a process terminated by the OS.
It does not use or expose document contents.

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
