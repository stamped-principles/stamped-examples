"""Check the distributed Gaia project's boundaries and explicit provenance."""
import csv
from http.client import IncompleteRead
import json
from pathlib import Path
import runpy
import subprocess
import tomllib
from urllib.error import HTTPError

import pytest
from requests import Response
from requests.exceptions import ChunkedEncodingError, HTTPError as RequestsHTTPError

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "examples/gaia-pixi"
ARCHIVE = ROOT / "examples/gaia-archive"


def test_prepare_pins_reusable_input_and_public_url(tmp_path):
    baseline = BUNDLE / "gaia"
    before = subprocess.check_output(["git", "-C", str(baseline), "rev-parse", "HEAD"], text=True).strip()
    prepare = runpy.run_path(str(BUNDLE / "prepare-project.py"))["prepare"]
    output = tmp_path / "analysis"
    prepare(baseline, output)
    entry = subprocess.check_output(["git", "ls-files", "--stage", "inputs/gaia"], cwd=output, text=True)
    assert entry.startswith(f"160000 {before}")
    url = subprocess.check_output(["git", "config", "-f", ".gitmodules", "--get",
                                   "submodule.inputs/gaia.url"], cwd=output, text=True).strip()
    assert url == "https://github.com/stamped-principles/stamped-examples.git"
    provenance = json.loads((output / "source.json").read_text())
    assert provenance["gaia_commit"] == before
    assert "../gaia-archive/gaia_archive.py" in provenance["source_sha256"]
    assert "../gaia-archive/gaia_uncertainties.csv" in provenance["source_sha256"]
    assert (output / "code/gaia_archive.py").read_bytes() == (ARCHIVE / "gaia_archive.py").read_bytes()
    assert (output / "snapshots/gaia_uncertainties.csv").read_bytes() == (ARCHIVE / "gaia_uncertainties.csv").read_bytes()
    assert "reference_distances.csv" not in (output / "snapshots/README.md").read_text()
    assert (output / "LICENSES/LicenseRef-Gaia-DR3.txt").is_file()
    annotations = tomllib.loads((output / "REUSE.toml").read_text())["annotations"]
    assert "snapshots/*.csv" in annotations[0]["path"]
    assert annotations[0]["SPDX-License-Identifier"] == "LicenseRef-Gaia-DR3"
    assert (output / "pixi.lock").read_bytes() == (BUNDLE / "pixi.lock").read_bytes()
    assert not (output / "raw/gaia_uncertainties.csv").exists()
    assert (output / "inputs/gaia/Makefile").is_file()
    assert not subprocess.check_output(["git", "-C", str(baseline), "status", "--porcelain"])
    with pytest.raises(SystemExit, match="already exists"):
        prepare(baseline, output)


def test_records_expose_scripts_arguments_and_environment():
    pixi = tomllib.loads((BUNDLE / "pyproject.toml").read_text())["tool"]["pixi"]
    cases = [(pixi["tasks"]["baseline"], "default", "inputs/gaia/code/compute_distances.py"),
             (pixi["tasks"]["acquire"], "default", "code/fetch_uncertainties.py"),
             (pixi["feature"]["analysis"]["tasks"]["estimate"], "analysis", "code/estimate_distances.py"),
             (pixi["feature"]["plotting"]["tasks"]["figure"], "plotting", "code/plot_distances.py")]
    for task, environment, script in cases:
        command = task["cmd"]
        assert "datalad run --explicit --sidecar no" in command
        assert f"-- pixi run --environment {environment} --locked -- python {script} " in command
        assert f"-i {script}" in command
        assert "-i pyproject.toml -i pixi.lock" in command
        assert "-o " in command


def test_acquisition_declares_archive_inputs():
    pixi = tomllib.loads((BUNDLE / "pyproject.toml").read_text())["tool"]["pixi"]
    command = pixi["tasks"]["acquire"]["cmd"]
    assert "-i code/gaia_archive.py" in command
    assert "-i snapshots/gaia_uncertainties.csv" in command
    assert "--snapshot snapshots/gaia_uncertainties.csv" in command


@pytest.fixture
def archive_snapshot(tmp_path):
    query_csv = runpy.run_path(str(ARCHIVE / "gaia_archive.py"))["query_csv"]
    snapshot = tmp_path / "sample.csv"
    snapshot.write_text("source_id,parallax\n1,12.50\n2,13.5\n")
    return query_csv, snapshot


def test_archive_verifies_live_measurements_by_source_id(archive_snapshot, monkeypatch):
    query_csv, snapshot = archive_snapshot
    monkeypatch.setitem(query_csv.__globals__, "_download",
                        lambda *_: "source_id,parallax\n2,13.50\n1,12.5\n")
    assert query_csv("SELECT", snapshot) == snapshot.read_text()


@pytest.mark.parametrize("response", [
    "source_id,parallax\n1,12.60\n2,13.5\n",
    "source_id,parallax\n1,12.50\n3,13.5\n",
    "source_id,parallax_error\n1,12.50\n2,13.5\n",
    "source_id,parallax\n1,12.50\n1,13.5\n",
    "source_id,parallax,parallax\n1,12.50,12.50\n2,13.5,13.5\n",
    "SERVICE ERROR",
])
def test_archive_rejects_changed_or_malformed_live_measurements(archive_snapshot, monkeypatch, response):
    query_csv, snapshot = archive_snapshot
    monkeypatch.setitem(query_csv.__globals__, "_download", lambda *_: response)
    with pytest.raises(ValueError, match="Gaia"):
        query_csv("SELECT", snapshot)


@pytest.mark.parametrize("status", [429, 503])
def test_archive_uses_snapshot_when_service_refuses_query(archive_snapshot, monkeypatch, capsys, status):
    query_csv, snapshot = archive_snapshot

    def refuse(url, timeout):
        raise HTTPError(url, status, "Unavailable", {}, None)

    monkeypatch.setitem(query_csv.__globals__, "urlopen", refuse)
    assert query_csv("SELECT", snapshot) == snapshot.read_text()
    assert f"HTTP {status}" in capsys.readouterr().err
    with pytest.raises(query_csv.__globals__["GaiaUnavailable"]):
        query_csv("SELECT")


def test_archive_does_not_fall_back_on_a_bad_query(archive_snapshot, monkeypatch):
    query_csv, snapshot = archive_snapshot

    def bad_request(url, timeout):
        raise HTTPError(url, 400, "Bad query", {}, None)

    monkeypatch.setitem(query_csv.__globals__, "urlopen", bad_request)
    with pytest.raises(HTTPError):
        query_csv("SELECT", snapshot)


@pytest.mark.parametrize("error", [
    IncompleteRead(b"source_id,parallax"),
    ChunkedEncodingError("Body ended early"),
], ids=["urllib", "requests"])
def test_archive_uses_snapshot_when_response_is_truncated(archive_snapshot, capsys, error):
    query_csv, snapshot = archive_snapshot

    def truncated(url):
        raise error

    assert query_csv("SELECT", snapshot, get=truncated) == snapshot.read_text()
    assert "Using snapshot" in capsys.readouterr().err


@pytest.mark.parametrize("status", [400, 429, 503])
def test_archive_handles_requests_http_errors(archive_snapshot, status):
    query_csv, snapshot = archive_snapshot
    response = Response()
    response.status_code = status

    def refuse(url):
        raise RequestsHTTPError(response=response)

    if status == 400:
        with pytest.raises(RequestsHTTPError):
            query_csv("SELECT", snapshot, get=refuse)
    else:
        assert query_csv("SELECT", snapshot, get=refuse) == snapshot.read_text()


def test_reference_distances_match_the_uncertainty_snapshot():
    with (ARCHIVE / "gaia_uncertainties.csv").open() as stream:
        expected = {row["source_id"]: row["distance_gspphot"] for row in csv.DictReader(stream)
                    if row["distance_gspphot"]}
    with (ARCHIVE / "reference_distances.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(expected) == 48
    assert {row["source_id"]: row["distance_gspphot"] for row in rows} == expected
