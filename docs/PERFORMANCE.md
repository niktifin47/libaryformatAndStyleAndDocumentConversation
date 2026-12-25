# Document performance probes

These are synthetic observations, not performance guarantees or security
bounds. Run each command in a fresh process, on an otherwise idle machine,
and record the revision, operating system, CPU, runtime, dependency versions,
sample hash, all elapsed samples, and peak process RSS. Repeat whole runs
before drawing conclusions. Private stage helpers used by the Python probe
may change; they measure parsing or rendering alone, not the complete public
conversion pipeline.

The generated corpus contains no real documents. It uses a heading and
numbered, repetitive synthetic paragraphs: four for small documents and 256
for large structured documents. The plain-text large case has 4,096
paragraphs. DOCX and ODT archive timestamps are normalized; compression and
library versions can still affect bytes. These samples do not represent
images, complex layouts, multilingual documents, or hostile input.

From the repository root, with the Python `all` extra and development tools
installed and `npm ci` completed in `npm package`, run for example:

```sh
python scripts/measure_document_resources.py --case plain --size large --iterations 5
python scripts/measure_document_resources.py --case docx --size large --iterations 5
python scripts/measure_document_resources.py --case odt --size large --iterations 5
python scripts/measure_document_resources.py --case rtf --size large --iterations 5
python scripts/measure_document_resources.py --case html --size large --iterations 5
python scripts/measure_document_resources.py --case markdown --size large --iterations 5
python scripts/measure_document_resources.py --case outputs --size large --iterations 5
python scripts/measure_document_resources.py --case repeat --size large --iterations 20
node --experimental-strip-types "npm package/scripts/measure-document-resources.ts" --size large --iterations 5
```

Select `small` or `large` and one to 20 iterations. The Python DOCX case
separates extraction from HTML rendering; `outputs` times Markdown, CV, HTML,
DOCX, and PDF rendering from a pre-parsed document. The plain case times the
public TXT-to-HTML in-memory API. Peak RSS is the process high-water mark,
including startup and sample preparation, not a phase-specific measurement.
The repeat case reports Python traced allocations after garbage collection,
excluding the probes and `tracemalloc` files. It also samples current process
RSS after each collection on Windows and Linux; on other systems the RSS
series is `null`. Instrumentation affects both timing and memory, and neither
series proves whether memory or other resources are retained. Missing optional
dependencies and invalid arguments are errors, not skipped measurements.

## Example observations

On 2026-12-23, Windows 11 (10.0.26300), AMD Ryzen 7 7800X3D, Python 3.14.7,
python-docx 1.2.0, odfpy 1.4.1, striprtf 0.0.35 and reportlab 5.1.0, three
iterations per fresh Python process produced these median seconds and
whole-process peak MiB. Other activity was present, so these are only
examples; use repeated idle-machine runs for comparisons.

| Case | Small median seconds | Large median seconds | Small / large peak MiB |
| --- | ---: | ---: | ---: |
| TXT to HTML | 0.00008 | 0.05866 | 29.7 / 33.8 |
| DOCX extraction / HTML rendering | 0.02090 / 0.00002 | 0.23567 / 0.00063 | 63.0 / 64.6 |
| ODT extraction | 0.00118 | 0.00303 | 32.1 / 33.0 |
| RTF extraction | 0.00043 | 0.01421 | 29.7 / 30.0 |
| HTML parsing | 0.00009 | 0.00140 | 29.4 / 29.6 |
| Markdown parsing | 0.00001 | 0.00022 | 29.4 / 29.8 |
| Output Markdown / CV / HTML | 0.00001 / 0.00001 / 0.00003 | 0.00004 / 0.00003 / 0.00045 | 53.8 / 54.0 |
| Output DOCX / PDF | 0.05825 / 0.00218 | 0.02588 / 0.03877 | 53.8 / 54.0 |

For the same machine and Python version, a separate five-iteration
TXT-to-HTML run using Node.js 26.13.1 and Python produced:

| Input | SHA-256 | Python median / peak | Node median / peak |
| --- | --- | --- | --- |
| Small, 404 bytes | `0e1320188fe5748a4c2fe1cb8bd6904c83bd2436d082f7ae0fbac81802cf9761` | 0.00009 s / 29.5 MiB | 0.00009 s / 71.3 MiB |
| Large, 393,236 bytes | `d59682a1c20ff7fb86f96d5f71ca69fb4e49bdb5547c503b078ac5b923e1a0a1` | 0.05756 s / 34.1 MiB | 0.00715 s / 84.7 MiB |

Matching input hashes do not establish equivalent output or workloads.
Different runtimes, dependencies, warmup, garbage collection, and hardware
make absolute comparisons unreliable. Compare like-for-like runs on the same
machine and retain environment details; do not rank devices from these
numbers. Android measurements are not included.

In one 20-iteration large repeat run on the same machine, current working set
after collection rose from 31,469,568 to 31,670,272 bytes; peak working set
was 31,703,040 bytes. Traced Python allocations rose from 13,277 to 25,799
bytes. This short, instrumented run is not a leak detector. Use longer,
workload-specific process-memory and resource monitoring before making
retention claims.

The existing PDF probes in `scripts/measure_pdf_resources.py` and
`npm package/scripts/measure-pdf-resources.ts` cover different generated
inputs. Their timings are not directly comparable. Hostile PDF measurements
remain dependent on Objective I. Android device measurements were not
performed; issue #191 was closed as not planned because a representative
device was unavailable.

## Automation and budgets

Focused tests check sample determinism, output shape, supported cases, accepted
1 and 20 iteration limits, invalid and out-of-range iteration counts, and
retention fields on supported platforms. Subprocess timeouts prevent a hung
probe from blocking indefinitely. These checks are stability and boundary
guards, not performance budgets. No throughput, latency, or memory regression
budget is enforced by these probes. Agree on budgets only after collecting
repeated baselines on controlled representative machines and deciding acceptable
variance and failure handling. The decision on numeric budgets is deferred;
Q11 remains open.
