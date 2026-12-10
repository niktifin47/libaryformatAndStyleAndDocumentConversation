# Generated public API reference

The public entry points are Python's `api_format_fix`, npm's
`@niktifin42/api-format-fix`, and Android's `com.niktifin47.apiformatfix`.
The references below are generated from source signatures and documentation
comments, rather than maintained as a separate list of signatures.

| Platform | Local reference to open | CI artifact |
| --- | --- | --- |
| Python | `reports/api-reference/api_format_fix.html` | `quality-reports` |
| npm | `npm package/dist/index.d.ts` and its re-export targets | `npm-node-22-reports` or `npm-node-24-reports` |
| Android | `mobile development support/android/build/dokka/html/index.html` | `android-reports` |

On an Actions CI run, download the relevant artifact from the run summary.
References describe that run's checkout, not necessarily a published release.

## Build locally

Run each block from a fresh shell at the root of the checkout.

**Python** — pydoc reads the package's exported functions, type annotations,
and docstrings. No format extras are needed.

```sh
python -m pip install -e "./Linux_MacOs_Windows support"
mkdir -p reports/api-reference
cd reports/api-reference
python -m pydoc -w api_format_fix
```

**npm** — TypeScript emits `.d.ts` files with the same types and TSDoc shown by
editors. Start at `dist/index.d.ts`; a declaration file under `dist/` is not
a supported import path unless the package export map exposes it.

```sh
cd "npm package"
npm ci
npm run build
```

**Android** — Dokka renders KDoc and Kotlin signatures into an HTML reference.
Use the [Android integration prerequisites](ANDROID_INTEGRATION.md).

```sh
cd "mobile development support"
./gradlew :android:dokkaGenerate
```

Use `.\gradlew.bat` on Windows PowerShell. References are build outputs; do not
commit them. To see the APIs in use, run the [examples](EXAMPLES.md).
