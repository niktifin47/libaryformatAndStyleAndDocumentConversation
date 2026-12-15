import hashlib
import io
import json
import sys
from pathlib import Path
from runpy import run_path
from urllib.error import HTTPError, URLError

import pytest


@pytest.fixture
def pypi_contract():
    return run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "reconcile_pypi_release.py")
    )


@pytest.fixture
def pypi_assets(tmp_path):
    version = "0.3.0"
    commit = "a" * 40
    directory = tmp_path / "python"
    directory.mkdir()
    files = {
        f"lfsdc-{version}-py3-none-any.whl": b"wheel bytes",
        f"lfsdc-{version}.tar.gz": b"source bytes",
    }
    for name, body in files.items():
        (directory / name).write_bytes(body)
    manifest = {
        "schemaVersion": 1,
        "commit": commit,
        "pythonVersion": version,
        "pythonArtifacts": {
            name: hashlib.sha256(body).hexdigest()
            for name, body in files.items()
        },
    }
    manifest_path = tmp_path / "release-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path, directory, version, commit, files


class Response(io.BytesIO):
    def __init__(self, url, body):
        super().__init__(body)
        self.url = url
        self.status = 200

    def geturl(self):
        return self.url


def test_pypi_reconciliation_distinguishes_absent_and_exact_versions(
    pypi_contract, pypi_assets, tmp_path, monkeypatch,
):
    manifest, directory, version, commit, files = pypi_assets
    url = pypi_contract["PYPI_API"].format(version=version)
    calls = {"count": 0}

    def missing(request, timeout):
        calls["count"] += 1
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(pypi_contract["reconcile"].__globals__, "urlopen", missing)
    assert pypi_contract["reconcile"](manifest, directory, version, commit) == "missing"

    response = {
        "info": {"name": "LFSDC", "version": version},
        "urls": [
            {
                "filename": name,
                "digests": {"sha256": hashlib.sha256(body).hexdigest()},
            }
            for name, body in files.items()
        ],
    }
    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "urlopen",
        lambda request, timeout: Response(url, json.dumps(response).encode()),
    )
    assert pypi_contract["reconcile"](manifest, directory, version, commit) == "matches"

    output = tmp_path / "github-output.txt"
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setattr(
        pypi_contract["argparse"].ArgumentParser,
        "parse_args",
        lambda self: type(
            "Args",
            (),
            {
                "manifest": manifest,
                "python_dir": directory,
                "version": version,
                "commit": commit,
                "github_output": output,
                "state_file": None,
                "mark_upload_started": False,
            },
        )(),
    )
    assert pypi_contract["main"]() == 0
    assert "already_published=true" in output.read_text(encoding="utf-8")
    assert "publish_required=false" in output.read_text(encoding="utf-8")


def test_pypi_reconciliation_rejects_mismatched_and_incomplete_artifacts(
    pypi_contract, pypi_assets, monkeypatch,
):
    manifest, directory, version, commit, files = pypi_assets
    url = pypi_contract["PYPI_API"].format(version=version)
    response = {
        "info": {"name": "LFSDC", "version": version},
        "urls": [
            {"filename": name, "digests": {"sha256": "0" * 64}}
            for name in files
        ],
    }
    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "urlopen",
        lambda request, timeout: Response(url, json.dumps(response).encode()),
    )
    with pytest.raises(ValueError, match="different or incomplete"):
        pypi_contract["reconcile"](manifest, directory, version, commit)

    response["info"]["name"] = "another-project"
    with pytest.raises(ValueError, match="project and version"):
        pypi_contract["reconcile"](manifest, directory, version, commit)


def test_pypi_reconciliation_fails_closed_on_registry_errors(
    pypi_contract, pypi_assets, monkeypatch,
):
    manifest, directory, version, commit, _ = pypi_assets

    def forbidden(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", None, None)

    monkeypatch.setitem(pypi_contract["reconcile"].__globals__, "urlopen", forbidden)
    with pytest.raises(ValueError, match="HTTP 403"):
        pypi_contract["reconcile"](manifest, directory, version, commit)

    def unavailable(request, timeout):
        raise URLError("unavailable")

    monkeypatch.setitem(pypi_contract["reconcile"].__globals__, "urlopen", unavailable)
    with pytest.raises(ValueError, match="lookup failed"):
        pypi_contract["reconcile"](manifest, directory, version, commit)


def test_pypi_state_ledger_preserves_unknown_attempt_and_verified_readback(
    pypi_contract, pypi_assets, tmp_path,
):
    _, _, version, commit, files = pypi_assets
    expected = {
        name: hashlib.sha256(body).hexdigest()
        for name, body in files.items()
    }
    state_file = tmp_path / "pypi-state.json"
    write_state = pypi_contract["write_state"]

    write_state(
        state_file,
        version=version,
        commit=commit,
        state="NOT_PUBLISHED",
        artifacts=expected,
    )
    write_state(
        state_file,
        version=version,
        commit=commit,
        state="UPLOAD_OUTCOME_UNKNOWN",
        artifacts=expected,
    )
    write_state(
        state_file,
        version=version,
        commit=commit,
        state="PUBLISHED_VERIFIED",
        artifacts=expected,
    )

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert [entry["state"] for entry in state["history"]] == [
        "NOT_PUBLISHED",
        "UPLOAD_OUTCOME_UNKNOWN",
        "PUBLISHED_VERIFIED",
    ]


def test_pypi_cli_marks_an_upload_attempt_before_publication(
    pypi_contract, pypi_assets, tmp_path, monkeypatch, capsys,
):
    manifest, directory, version, commit, _ = pypi_assets
    state_file = tmp_path / "attempt-state.json"
    monkeypatch.setattr(
        pypi_contract["argparse"].ArgumentParser,
        "parse_args",
        lambda self: type(
            "Args",
            (),
            {
                "manifest": manifest,
                "python_dir": directory,
                "version": version,
                "commit": commit,
                "github_output": None,
                "state_file": state_file,
                "mark_upload_started": True,
            },
        )(),
    )
    monkeypatch.setattr(sys, "argv", ["reconcile_pypi_release.py"])

    def unexpected_request(request, timeout):
        raise AssertionError(f"Unexpected registry request: {request.full_url}")

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "urlopen",
        unexpected_request,
    )
    assert pypi_contract["main"]() == 0
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state"] == "UPLOAD_OUTCOME_UNKNOWN"
    assert "read-back is required" in capsys.readouterr().out
