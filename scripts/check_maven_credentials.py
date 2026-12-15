"""Check Maven publishing credential presence without printing secret values."""

import argparse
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--central-only", action="store_true")
    args = parser.parse_args()
    required = REQUIRED_CREDENTIALS[:2] if args.central_only else REQUIRED_CREDENTIALS
    missing = []
    for name in required:
        value = os.environ.get(name)
        if not value or (name != SIGNING_PASSWORD and not value.strip()):
            missing.append(name)
    if missing:
        print("Missing required Maven publishing credentials.", file=sys.stderr)
        return 1
    print("Maven credential values are present; validity and authorization were not checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
