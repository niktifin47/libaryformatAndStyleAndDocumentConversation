"""Prepare and verify the exact Android Maven artifacts used by a release."""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

GROUP = "io.github.niktifin47"
ARTIFACT = "LFASADC-android"
MAVEN_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){1,2}")
COMMIT = re.compile(r"[0-9a-f]{40}")
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 20_000
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
BUILD_FILES = {
    "pom": ("publications/maven/pom-default.xml", "pom"),
    "module": ("publications/maven/module.json", "module"),
    "aar": ("outputs/aar/android-release.aar", "aar"),
    "sources": ("intermediates/source_jar/release/release-sources.jar", "sources"),
    "javadoc": ("libs/android-javadoc.jar", "javadoc"),
}


def versioned_filename(extension: str, version: str) -> str:
    if extension == "pom":
        return f"{ARTIFACT}-{version}.pom"
    if extension == "module":
        return f"{ARTIFACT}-{version}.module"
    if extension == "aar":
        return f"{ARTIFACT}-{version}.aar"
    return f"{ARTIFACT}-{version}-{extension}.jar"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_bounded(path: Path) -> bytes:
    try:
        size = path.stat().st_size
    except OSError as error:
        raise ValueError(f"Required Maven artifact is missing or unreadable: {path.name}") from error
    if not path.is_file() or size <= 0 or size > MAX_FILE_BYTES:
        raise ValueError(f"Maven artifact has an invalid size: {path.name}")
    try:
        return path.read_bytes()
    except OSError as error:
        raise ValueError(f"Required Maven artifact is unreadable: {path.name}") from error


def local_name(element: ElementTree.Element, name: str) -> bool:
    return element.tag.rsplit("}", 1)[-1] == name


def child_text(element: ElementTree.Element, name: str) -> str | None:
    for child in element:
        if local_name(child, name):
            return child.text.strip() if child.text else None
    return None


def validate_pom(path: Path, version: str) -> None:
    data = read_bounded(path)
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("Maven POM must not contain a document type")
    try:
        project = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise ValueError("Maven POM is invalid XML") from error
    coordinates = (
        child_text(project, "groupId"),
        child_text(project, "artifactId"),
        child_text(project, "version"),
    )
    if coordinates != (GROUP, ARTIFACT, version):
        raise ValueError("Maven POM coordinates do not match the approved release")
    if child_text(project, "packaging") != "aar":
        raise ValueError("Maven POM must declare AAR packaging")
    if not child_text(project, "name") or not child_text(project, "description"):
        raise ValueError("Maven POM is missing the project name or description")
    project_url = child_text(project, "url")
    if not project_url or not project_url.startswith("https://github.com/"):
        raise ValueError("Maven POM is missing a secure project URL")

    licenses = [
        license
        for parent in project
        if local_name(parent, "licenses")
        for license in parent
        if local_name(license, "license")
    ]
    if not any(
        child_text(license, "name") == "BSD 3-Clause License"
        and (child_text(license, "url") or "").startswith("https://")
        for license in licenses
    ):
        raise ValueError("Maven POM is missing the BSD 3-Clause license metadata")

    scm_entries = [child for child in project if local_name(child, "scm")]
    if len(scm_entries) != 1:
        raise ValueError("Maven POM must contain one SCM entry")
    scm = scm_entries[0]
    if (
        not (child_text(scm, "url") or "").startswith("https://github.com/")
        or not (child_text(scm, "connection") or "").startswith("scm:git:")
        or not (child_text(scm, "developerConnection") or "").startswith("scm:git:")
    ):
        raise ValueError("Maven POM SCM metadata is incomplete")

    dependencies = [
        dependency
        for parent in project
        if local_name(parent, "dependencies")
        for dependency in parent
        if local_name(dependency, "dependency")
    ]
    if not any(
        child_text(dependency, "groupId") == "com.tom-roush"
        and child_text(dependency, "artifactId") == "pdfbox-android"
        and child_text(dependency, "version") == "2.0.27.0"
        for dependency in dependencies
    ):
        raise ValueError("Maven POM is missing the transitive PDFBox Android dependency")


def archive_entries(path: Path) -> set[str]:
    read_bounded(path)
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                raise ValueError(f"Maven archive has too many entries: {path.name}")
            total_size = sum(entry.file_size for entry in entries)
            if total_size > MAX_ARCHIVE_BYTES:
                raise ValueError(f"Maven archive exceeds the expanded size limit: {path.name}")
            names = [entry.filename for entry in entries]
            if len(names) != len(set(names)):
                raise ValueError(f"Maven archive contains duplicate entries: {path.name}")
            if archive.testzip() is not None:
                raise ValueError(f"Maven archive is corrupt: {path.name}")
            return {name for name in names if not name.endswith("/")}
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError(f"Maven archive is invalid: {path.name}") from error


def validate_module(path: Path, version: str, artifact_directory: Path) -> None:
    try:
        metadata = json.loads(read_bounded(path))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Gradle module metadata is invalid JSON") from error
    if not isinstance(metadata, dict):
        raise TypeError("Gradle module metadata has an invalid shape")
    component = metadata.get("component")
    if not isinstance(component, dict) or (
        component.get("group"), component.get("module"), component.get("version")
    ) != (GROUP, ARTIFACT, version):
        raise ValueError("Gradle module coordinates do not match the approved release")
    variants = metadata.get("variants")
    if not isinstance(variants, list) or not variants:
        raise ValueError("Gradle module metadata has no publication variants")
    files: dict[str, dict[str, object]] = {}
    for variant in variants:
        if not isinstance(variant, dict):
            raise TypeError("Gradle module metadata has an invalid variant")
        references = variant.get("files", [])
        if not isinstance(references, list):
            raise TypeError("Gradle module metadata has an invalid file list")
        for reference in references:
            if not isinstance(reference, dict):
                raise TypeError("Gradle module metadata has an invalid file entry")
            name = reference.get("name")
            if (
                not isinstance(name, str)
                or Path(name).name != name
                or "\\" in name
                or not isinstance(reference.get("sha256"), str)
            ):
                raise ValueError("Gradle module metadata contains an unsafe file entry")
            files[name] = reference
    for name, reference in files.items():
        artifact = artifact_directory / name
        if not artifact.is_file():
            raise ValueError(f"Gradle module metadata references a missing artifact: {name}")
        if (
            reference.get("size") != artifact.stat().st_size
            or reference.get("sha256") != sha256(artifact)
        ):
            raise ValueError(f"Gradle module metadata digest does not match: {name}")


def artifact_files(directory: Path, version: str) -> dict[str, Path]:
    return {
        versioned_filename(extension, version): directory / versioned_filename(extension, version)
        for extension in ("pom", "module", "aar", "sources", "javadoc")
    }


def validate_artifact_directory(directory: Path, version: str) -> dict[str, str]:
    if not isinstance(version, str) or MAVEN_VERSION.fullmatch(version) is None:
        raise ValueError("Maven version must be stable X.Y or X.Y.Z")
    files = artifact_files(directory, version)
    for path in files.values():
        read_bounded(path)
    validate_pom(files[versioned_filename("pom", version)], version)

    aar = files[versioned_filename("aar", version)]
    aar_entries = archive_entries(aar)
    if not {"AndroidManifest.xml", "R.txt", "classes.jar"}.issubset(aar_entries):
        raise ValueError("Android AAR is missing its manifest, resource table, or classes JAR")
    source_entries = archive_entries(files[versioned_filename("sources", version)])
    if not any(name.endswith((".kt", ".java")) for name in source_entries):
        raise ValueError("Android sources JAR contains no Kotlin or Java sources")
    javadoc_entries = archive_entries(files[versioned_filename("javadoc", version)])
    if "index.html" not in javadoc_entries:
        raise ValueError("Dokka Javadoc JAR is missing index.html")
    validate_module(
        files[versioned_filename("module", version)],
        version,
        directory,
    )
    return {name: sha256(path) for name, path in files.items()}


def prepare(android_build_dir: Path, output_dir: Path, version: str, commit: str) -> Path:
    if not isinstance(commit, str) or COMMIT.fullmatch(commit) is None:
        raise ValueError("Release artifact preparation requires a full commit SHA")
    if not isinstance(version, str) or MAVEN_VERSION.fullmatch(version) is None:
        raise ValueError("Maven version must be stable X.Y or X.Y.Z")
    repository = output_dir / "repository"
    artifact_directory = repository / Path(*GROUP.split(".")) / ARTIFACT / version
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError("Maven release output directory must be empty")
    artifact_directory.mkdir(parents=True, exist_ok=True)

    for build_path, extension in BUILD_FILES.values():
        source = android_build_dir / Path(build_path)
        destination = artifact_directory / versioned_filename(extension, version)
        destination.write_bytes(read_bounded(source))

    hashes = validate_artifact_directory(artifact_directory, version)
    manifest = {
        "schemaVersion": 1,
        "group": GROUP,
        "artifact": ARTIFACT,
        "version": version,
        "commit": commit,
        "artifacts": hashes,
    }
    manifest_path = output_dir / "release-manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest_path


def validate_release_directory(output_dir: Path, version: str, commit: str) -> None:
    manifest_path = output_dir / "release-manifest.json"
    try:
        manifest = json.loads(read_bounded(manifest_path))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Maven release manifest is invalid JSON") from error
    if not isinstance(manifest, dict) or (
        manifest.get("schemaVersion"),
        manifest.get("group"),
        manifest.get("artifact"),
        manifest.get("version"),
        manifest.get("commit"),
    ) != (1, GROUP, ARTIFACT, version, commit):
        raise ValueError("Maven release manifest does not match the approved identity")

    artifact_directory = output_dir / "repository" / Path(*GROUP.split(".")) / ARTIFACT / version
    hashes = validate_artifact_directory(artifact_directory, version)
    if manifest.get("artifacts") != hashes:
        raise ValueError("Maven artifacts differ from the build-time release manifest")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Approved Maven artifact version")
    parser.add_argument("--commit", required=True, help="Full approved commit SHA")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--android-build-dir", type=Path)
    args = parser.parse_args()
    try:
        if args.android_build_dir is not None:
            manifest = prepare(args.android_build_dir, args.output_dir, args.version, args.commit)
            print(f"Prepared Maven release manifest: {manifest}")
        else:
            validate_release_directory(args.output_dir, args.version, args.commit)
            print("Maven artifacts match the approved release manifest.")
    except (OSError, TypeError, ValueError, zipfile.BadZipFile) as error:
        print(f"Maven artifact validation failed:\n{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
