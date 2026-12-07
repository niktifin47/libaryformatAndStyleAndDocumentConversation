"""Check the release changelog against the Python and npm source versions."""

import ast
import json
import re
import sys
from pathlib import Path

UNRELEASED = re.compile(r"(?:Unreleased|\[Unreleased\])(?: \([^()]+\))?")
RELEASE = re.compile(
    r"([0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9][A-Za-z0-9.+-]*)?)"
    r"(?: - [0-9]{4}-[0-9]{2}-[0-9]{2})?"
)


def changelog_version(path: Path) -> str:
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith("## "):
            continue
        heading = line[3:].strip()
        if UNRELEASED.fullmatch(heading):
            continue
        match = RELEASE.fullmatch(heading)
        if not match:
            raise ValueError(f"{path}: expected a release heading, found {heading!r}")
        return match[1]
    raise ValueError(f"{path}: missing a release heading")


def python_version(path: Path) -> str:
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assignments = [
        node.value
        for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets)
    ]
    if len(assignments) == 1:
        value = assignments[0]
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return value.value
    raise ValueError(f"{path}: expected a single literal __version__ assignment")


def npm_versions(path: Path, *, lockfile: bool = False) -> dict[str, object]:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        versions = {f"{path} version": manifest["version"]}
        if lockfile:
            versions[f"{path} packages[''].version"] = manifest["packages"][""]["version"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{path}: cannot read version metadata: {error}") from error
    return versions


def check(root: Path) -> str:
    expected = changelog_version(root / "CHANGELOG.md")
    initializer = root / "Linux_MacOs_Windows support" / "src" / "api_format_fix" / "__init__.py"
    npm = root / "npm package"
    versions = {
        f"{initializer} __version__": python_version(initializer),
        **npm_versions(npm / "package.json"),
        **npm_versions(npm / "package-lock.json", lockfile=True),
    }
    mismatches = [
        f"{field}: found {version!r}, expected {expected!r} from CHANGELOG.md"
        for field, version in versions.items()
        if version != expected
    ]
    if mismatches:
        raise ValueError("\n".join(mismatches))
    return expected


def main(root: Path) -> int:
    try:
        version = check(root)
    except (OSError, ValueError, SyntaxError) as error:
        print(f"Release version check failed:\n{error}", file=sys.stderr)
        return 1
    print(f"CHANGELOG.md, Python, and npm versions agree: {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(__file__).resolve().parents[1]))
