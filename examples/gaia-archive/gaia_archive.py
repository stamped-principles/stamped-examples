"""Query the Gaia archive and verify responses against saved DR3 measurements."""

import csv
from decimal import Decimal, InvalidOperation
import io
from http.client import HTTPException
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import urlopen


TAP_URL = "https://gea.esac.esa.int/tap-server/tap/sync"
TIMEOUT = 30
UNAVAILABLE = {429, 500, 502, 503, 504}


class GaiaUnavailable(Exception):
    """The archive could not serve the query."""


def nearby_snapshot(limit, min_parallax, max_error_ratio):
    """Return the snapshot for the original parallax selection."""
    if (limit, min_parallax, max_error_ratio) == (100, 10, 0.1):
        return "snapshots/gaia_nearby.csv"
    return None


def _read_url(url):
    with urlopen(url, timeout=TIMEOUT) as response:
        return response.read().decode("utf-8")


def _download(query, get):
    params = urlencode({"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": query})
    try:
        return get(f"{TAP_URL}?{params}")
    except (OSError, HTTPException) as error:
        status = getattr(error, "code", None)
        if status is None:
            status = getattr(getattr(error, "response", None), "status_code", None)
        if status is not None and status not in UNAVAILABLE:
            raise
        reason = f"HTTP {status}" if status is not None else str(error)
        raise GaiaUnavailable(reason) from error


def _measurements(data):
    """Parse a table by source ID so row order and CSV formatting do not matter."""
    reader = csv.DictReader(io.StringIO(data))
    columns = reader.fieldnames or []
    if "source_id" not in columns:
        raise ValueError("Expected a Gaia CSV with a source_id column")
    measurements = {}
    for row in reader:
        source_id = row["source_id"]
        if None in row or None in row.values() or not source_id:
            raise ValueError("Invalid row in Gaia CSV")
        if source_id in measurements:
            raise ValueError(f"Duplicate Gaia source ID {source_id}")
        try:
            values = {key: Decimal(value) if value else None for key, value in row.items()
                      if key != "source_id"}
        except InvalidOperation as error:
            raise ValueError(f"Invalid measurement for Gaia source ID {source_id}") from error
        measurements[source_id] = values
    return sorted(columns), measurements


def query_csv(query, snapshot=None, *, get=_read_url):
    """Try the live query. For a pinned sample, return its canonical CSV."""
    try:
        live = _download(query, get)
    except GaiaUnavailable as error:
        if snapshot is None:
            raise
        print(f"Gaia archive unavailable ({error}). Using snapshot {snapshot}.", file=sys.stderr)
        return Path(snapshot).read_text(encoding="utf-8")

    if snapshot is None:
        return live

    saved = Path(snapshot).read_text(encoding="utf-8")
    if _measurements(live) != _measurements(saved):
        raise ValueError(f"Live Gaia measurements differ from snapshot {snapshot}")
    print(f"Live Gaia measurements match snapshot {snapshot}.", file=sys.stderr)
    return saved
