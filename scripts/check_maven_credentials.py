"""Check Maven publishing credential presence without printing secret values."""

import os
import sys

SIGNING_PASSWORD = "ORG_GRADLE_PROJECT_signingInMemoryKeyPassword"
REQUIRED_CREDENTIALS = (
    "ORG_GRADLE_PROJECT_mavenCentralUsername",
    "ORG_GRADLE_PROJECT_mavenCentralPassword",
    "ORG_GRADLE_PROJECT_signingInMemoryKey",
    SIGNING_PASSWORD,
)


def main() -> int:
    missing = []
    for name in REQUIRED_CREDENTIALS:
        value = os.environ.get(name)
        if not value or (name != SIGNING_PASSWORD and not value.strip()):
            missing.append(name)
    if missing:
        print(f"Missing Maven publishing credentials: {', '.join(missing)}", file=sys.stderr)
        return 1
    print("Maven credential values are present; validity and authorization were not checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
