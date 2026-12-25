# Performance and cross-platform benchmark evidence

The benchmark scripts produce reproducible synthetic inputs, but their timing
and peak-memory numbers are observations for the host where they run. They are
not cross-platform rankings and must not be interpreted as guaranteed behavior
on other machines.

## Reproducible PDF comparison

Run the same two-page, 32-character-per-page text case from the repository root:

```shell
python scripts/measure_pdf_resources.py --pages 2 --chars-per-page 32
node --experimental-strip-types npm package/scripts/measure-pdf-resources.ts --pages 2 --chars-per-page 32
```

The Python and Node implementations generate PDFs with different serializers,
so input sizes and hashes are implementation-specific. Compare extracted
characters and process evidence only alongside the runtime, operating system,
CPU, workload, and repeated runs.

One local Windows run produced:

| Runtime | OS | Extracted characters | Elapsed seconds | Peak process RSS bytes |
| --- | --- | ---: | ---: | ---: |
| Python 3.14.7 | Windows NT 10.0.26300.0 | 67 | 0.541 | 57,696,256 |
| Node.js 26.13.1 | Windows NT 10.0.26300.0 | 67 | 0.277 | 125,952,000 |

This observation does not establish a faster implementation or a stable
regression budget. A meaningful comparison requires multiple repeated runs on
the same host, a documented workload, and evidence from Python and Node rather
than a single execution or synthetic PDF as a general performance guarantee.

## Evidence boundaries

- Record peak process RSS as well as language-level heap when available.
- Keep host identity, runtime versions, and isolation method beside reported
  numbers.
- Use representative fixture sizes and hostile samples only where Objective I
  evidence is also available.
- Compare platform results for decision-making without treating one shared
  host or one run as cross-platform evidence.
- Do not enforce timing budgets in CI until repeated runs show that a budget is
  stable and materially useful.
