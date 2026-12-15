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

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "open_without_redirect",
        missing,
    )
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
        "open_without_redirect",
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
                "confirm_unused": False,
                "require_unused_confirmation": False,
                "require_prior_attempt": False,
                "require_published": False,
                "poll_interval": 10,
                "timeout": 300,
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
        "open_without_redirect",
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

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "open_without_redirect",
        forbidden,
    )
    with pytest.raises(ValueError, match="HTTP 403"):
        pypi_contract["reconcile"](manifest, directory, version, commit)

    def unavailable(request, timeout):
        raise URLError("unavailable")

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "open_without_redirect",
        unavailable,
    )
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
                "confirm_unused": False,
                "require_unused_confirmation": False,
                "require_prior_attempt": False,
                "require_published": False,
                "poll_interval": 10,
                "timeout": 300,
            },
        )(),
    )
    monkeypatch.setattr(sys, "argv", ["reconcile_pypi_release.py"])

    def unexpected_request(request, timeout):
        raise AssertionError(f"Unexpected registry request: {request.full_url}")

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "open_without_redirect",
        unexpected_request,
    )
    assert pypi_contract["main"]() == 0
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state"] == "UPLOAD_OUTCOME_UNKNOWN"
    assert "read-back is required" in capsys.readouterr().out


def test_pypi_post_upload_verification_preserves_unknown_state_until_hashes_match(
    pypi_contract, pypi_assets, tmp_path, monkeypatch, capsys,
):
    manifest, directory, version, commit, files = pypi_assets
    expected = {
        name: hashlib.sha256(body).hexdigest()
        for name, body in files.items()
    }
    state_file = tmp_path / "attempt-state.json"
    pypi_contract["write_state"](
        state_file,
        version=version,
        commit=commit,
        state="UPLOAD_OUTCOME_UNKNOWN",
        artifacts=expected,
    )
    url = pypi_contract["PYPI_API"].format(version=version)
    responses = iter([None, {
        "info": {"name": "LFSDC", "version": version},
        "urls": [
            {"filename": name, "digests": {"sha256": digest}}
            for name, digest in expected.items()
        ],
    }])

    def lookup(request, timeout):
        response = next(responses)
        if response is None:
            raise HTTPError(request.full_url, 404, "Not Found", None, None)
        return Response(url, json.dumps(response).encode())

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "open_without_redirect",
        lookup,
    )
    result = pypi_contract["reconcile"](
        manifest,
        directory,
        version,
        commit,
        require_published=True,
        poll_interval=1,
        timeout=30,
    )
    assert result == "matches"

    pypi_contract["write_state"](
        state_file,
        version=version,
        commit=commit,
        state="PUBLISHED_VERIFIED",
        artifacts=expected,
    )
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state"] == "PUBLISHED_VERIFIED"
    assert [entry["state"] for entry in state["history"]] == [
        "UPLOAD_OUTCOME_UNKNOWN",
        "PUBLISHED_VERIFIED",
    ]


def test_pypi_resume_requires_attempt_evidence_and_preserves_unknown_state(
    pypi_contract, pypi_assets, tmp_path, monkeypatch, capsys,
):
    manifest, directory, version, commit, files = pypi_assets
    expected = {
        name: hashlib.sha256(body).hexdigest()
        for name, body in files.items()
    }
    state_file = tmp_path / "attempt-state.json"
    pypi_contract["write_state"](
        state_file,
        version=version,
        commit=commit,
        state="UPLOAD_OUTCOME_UNKNOWN",
        artifacts=expected,
    )

    def missing(request, timeout):
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "open_without_redirect",
        missing,
    )

    def run(confirm_unused, require_published=False):
        args = type(
            "Args",
            (),
            {
                "manifest": manifest,
                "python_dir": directory,
                "version": version,
                "commit": commit,
                "github_output": tmp_path / "github-output.txt",
                "state_file": state_file,
                "mark_upload_started": False,
                "confirm_unused": confirm_unused,
                "require_unused_confirmation": True,
                "require_prior_attempt": True,
                "require_published": require_published,
                "poll_interval": 0,
                "timeout": 0,
            },
        )()
        monkeypatch.setattr(
            pypi_contract["argparse"].ArgumentParser,
            "parse_args",
            lambda self: args,
        )
        return pypi_contract["main"]()

    assert run(confirm_unused=False) == 1
    assert "previous PyPI upload outcome is still unknown" in capsys.readouterr().err
    saved_state = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved_state["state"] == "UPLOAD_OUTCOME_UNKNOWN"
    assert saved_state["artifacts"] == expected

    assert run(confirm_unused=True, require_published=True) == 1
    assert "did not expose the exact release files" in capsys.readouterr().err
    assert json.loads(state_file.read_text(encoding="utf-8"))["state"] == (
        "UPLOAD_OUTCOME_UNKNOWN"
    )

    assert run(confirm_unused=True) == 0
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state"] == "UPLOAD_OUTCOME_UNKNOWN"
    assert "publish_required=true" in (tmp_path / "github-output.txt").read_text(
        encoding="utf-8"
    )
