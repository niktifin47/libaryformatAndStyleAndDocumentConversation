# Migrating conversion error handling for Objective E

**Status:** This is an upgrade guide, not a release announcement. The
`v0.2.0` tag and the Objective G base (`ce9da9c`) do not contain Objective E's
new Python and Android exception classes. Use the new names only after
confirming that your installed version or pinned Android source includes them.

## Python (`LFSDC`, imported as `api_format_fix`)

| Condition | Current base | With Objective E |
| --- | --- | --- |
| Unsupported input/output or unsupported conversion entry point | `ValueError` | `UnsupportedFormatError` (`ValueError`) |
| Invalid conversion styling or limit configuration | `ValueError` | `InvalidOptionError` (`ValueError`) |
| Required optional format library missing | `ImportError` | `MissingDependencyError` (`ImportError`) |
| Library-reported document parse failure | `DocumentParseError` (`ValueError`) | Same name and parent |
| Resource limit exceeded | `ResourceLimitError` (`ValueError`) | Same name and parent |

Objective E also makes those five types subclasses of `ApiFormatFixError`.
Existing `except ValueError` and `except ImportError` handlers still catch
the corresponding cases, so keep them while supporting both versions.
After upgrading, catch a specific exception first if it needs special handling:

```python
from api_format_fix import ApiFormatFixError, MissingDependencyError, format_content

try:
    pdf = format_content("# Report", "md", "pdf")
except MissingDependencyError:
    print("Install LFSDC[pdf] to make PDF output available.")
except ApiFormatFixError as exc:
    print(f"Conversion failed: {exc}")
```

A library-error handler is not a catch-all. Keep separate handling for
filesystem `OSError` failures and invalid input argument types (`TypeError`).

## npm (`@niktifin47/api-format-fix`)

The `v0.2.0` public API already exports `ApiFormatFixError`,
`UnsupportedFormatError`, `InvalidOptionError`, `MissingDependencyError`,
`DocumentParseError`, and `ResourceLimitError`. Objective E does not introduce
new npm error types. It changes the wording of invalid-limit diagnostics, so
branch on `instanceof`, not message text. `MissingDependencyError.packageName`
identifies the optional dependency. Keep separate handling for native errors
such as filesystem failures and `TypeError`.

## Android (`com.niktifin47.apiformatfix`)

| Condition | Current base | With Objective E |
| --- | --- | --- |
| Unsupported input/output for the chosen operation | `IllegalArgumentException` | `UnsupportedFormatException` |
| Invalid styling options or resource-limit configuration | `IllegalArgumentException` | `InvalidOptionException` |
| Library-reported document parse failure | `DocumentParseException` | Unchanged |
| Resource limit exceeded | `ResourceLimitException` | Unchanged |

Both new types extend `IllegalArgumentException`, so existing broad handlers
still work. Once the app uses a revision with Objective E, put specific
handlers first, for example:

```kotlin
import com.niktifin47.apiformatfix.ApiFormatFix
import com.niktifin47.apiformatfix.UnsupportedFormatException

val html = try {
    ApiFormatFix.formatText("# Report", inputFormat, "html")
} catch (e: UnsupportedFormatException) {
    null // Ask the caller to select a supported input format.
}
```

Android's PDF dependency is resolved by Gradle, so there is no equivalent
runtime missing-optional-library exception to migrate.
