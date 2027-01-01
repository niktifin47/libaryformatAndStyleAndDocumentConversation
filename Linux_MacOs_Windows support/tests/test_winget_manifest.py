import hashlib
import subprocess
import sys
from pathlib import Path


def test_winget_manifest_contains_release_url_and_asset_hash(tmp_path: Path):
    asset = tmp_path / "api-format-fix-windows-x64.zip"
    asset.write_bytes(b"test release asset")
    repository = "https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation"
    release_url = f"{repository}/releases/download/v0.1.0/{asset.name}"
    output = tmp_path / "manifests"
    script = Path(__file__).parents[1] / "scripts" / "create_winget_manifests.py"

    subprocess.run(
        [
            sys.executable,
            str(script),
            "--version",
            "0.1.0",
            "--asset",
            str(asset),
            "--release-url",
            release_url,
            "--output-dir",
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    manifest = (
        output
        / "manifests"
        / "n"
        / "niktifin47"
        / "APIFormatFix"
        / "0.1.0"
        / "niktifin47.APIFormatFix.installer.yaml"
    )
    content = manifest.read_text(encoding="utf-8")
    assert f"InstallerUrl: {release_url}" in content
    assert hashlib.sha256(asset.read_bytes()).hexdigest().upper() in content
    locale = manifest.with_name("niktifin47.APIFormatFix.locale.en-US.yaml").read_text(encoding="utf-8")
    assert f"PackageUrl: {repository}\n" in locale
    assert f"ReleaseNotesUrl: {repository}/releases/tag/v0.1.0\n" in locale
