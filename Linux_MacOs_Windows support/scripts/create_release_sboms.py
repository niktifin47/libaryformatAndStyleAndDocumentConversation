import argparse
import hashlib
import json
import re
import shutil
import sys
import tarfile
import zipfile
from email.parser import BytesParser
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

SCHEMA = "https://cyclonedx.org/schema/bom-1.6.schema.json"


def python_component(name: str, version: str) -> dict[str, str]:
    normalized = re.sub(r"[-_.]+", "-", name).lower()
    purl = f"pkg:pypi/{quote(normalized, safe='')}@{quote(version, safe='')}"
    return {"type": "library", "name": name, "version": version, "purl": purl, "bom-ref": purl}


def package_component(asset: Path) -> dict[str, str]:
    if asset.suffix == ".whl":
        with zipfile.ZipFile(asset) as archive:
            entries = [
                name for name in archive.namelist()
                if name.count("/") == 1 and name.endswith(".dist-info/METADATA")
            ]
            if len(entries) != 1:
                raise ValueError(f"{asset}: expected exactly one wheel METADATA file")
            headers = BytesParser().parsebytes(archive.read(entries[0]), headersonly=True)
    else:
        with tarfile.open(asset, "r:gz") as archive:
            entries = [
                member for member in archive
                if member.isfile() and member.name.count("/") == 1
                and member.name.endswith("/PKG-INFO")
            ]
            if len(entries) != 1:
                raise ValueError(f"{asset}: expected exactly one top-level PKG-INFO file")
            source = archive.extractfile(entries[0])
            if source is None:
                raise ValueError(f"{asset}: cannot read PKG-INFO")
            with source:
                headers = BytesParser().parse(source, headersonly=True)

    name, version = headers.get("Name"), headers.get("Version")
    if not name or not version:
        raise ValueError(f"{asset}: package metadata must include Name and Version")
    return python_component(name, version)


def bundle_contents(executable: Path) -> tuple[set[str], set[str]]:
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(executable))
    files = {name.replace("\\", "/").casefold() for name in archive.toc}
    modules: set[str] = set()
    for name, (*_, kind) in archive.toc.items():
        if kind == "z":
            modules.update(archive.open_embedded_archive(name).toc)
    if not modules:
        raise ValueError("PyInstaller executable has no embedded Python modules")
    return files, modules


def windows_components(asset: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    executable_name = "api-format-fix.exe"
    with zipfile.ZipFile(asset) as archive, TemporaryDirectory(prefix="release-sbom-") as work:
        executable = Path(work) / executable_name
        with archive.open(executable_name) as source, executable.open("wb") as destination:
            shutil.copyfileobj(source, destination)
        files, modules = bundle_contents(executable)

    major, minor, patch = sys.version_info[:3]
    if f"python{major}{minor}.dll" not in files:
        raise ValueError(f"{asset}: Python runtime does not match the build interpreter")

    components = []
    project_version = None
    for distribution in metadata.distributions():
        for file in distribution.files or ():
            path = file.as_posix()
            module = path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
            if path.casefold() in files or (path.endswith(".py") and module in modules):
                name = distribution.metadata["Name"]
                components.append(python_component(name, distribution.version))
                if name.casefold() == "lfsdc":
                    project_version = distribution.version
                break
    if project_version is None:
        raise ValueError(f"{asset}: could not identify the bundled LFSDC distribution")

    python_version = f"{major}.{minor}.{patch}"
    runtime_ref = f"pkg:generic/cpython@{python_version}"
    components.append({
        "type": "platform", "name": "CPython", "version": python_version,
        "purl": runtime_ref, "bom-ref": runtime_ref,
    })
    return {"type": "application", "name": "api-format-fix", "version": project_version}, components


def create_sbom(asset: Path, output_dir: Path) -> Path:
    components = []
    if asset.suffix == ".zip":
        subject, components = windows_components(asset)
    elif asset.name.endswith((".whl", ".tar.gz")):
        subject = package_component(asset)
    else:
        raise ValueError(f"{asset}: expected a wheel, .tar.gz source distribution, or Windows ZIP")

    checksum = hashlib.sha256()
    with asset.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    digest = checksum.hexdigest()
    ref = f"urn:sha256:{digest}"
    bom = {
        "$schema": SCHEMA,
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {"component": {
            **subject,
            "bom-ref": ref,
            "hashes": [{"alg": "SHA-256", "content": digest}],
            "properties": [{"name": "release:artifact", "value": asset.name}],
        }},
        "components": sorted(components, key=lambda component: component["bom-ref"]),
    }
    if asset.suffix == ".zip":
        bom["compositions"] = [{"aggregate": "incomplete", "assemblies": [ref]}]

    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f"{asset.name}.cdx.json"
    output.write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate CycloneDX SBOMs for release artifacts.")
    parser.add_argument("assets", nargs="+", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    for asset in args.assets:
        print(create_sbom(asset, args.output_dir))


if __name__ == "__main__":
    main()
