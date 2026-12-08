"""Query the Gaia archive and verify responses against saved DR3 measurements."""

import csv
from decimal import Decimal, InvalidOperation
import io
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen


TAP_URL = "https://gea.esac.esa.int/tap-server/tap/sync"
TIMEOUT = 30
UNAVAILABLE = {429, 500, 502, 503, 504}


class GaiaUnavailable(Exception):
    """The archive could not serve the query."""


def _download(query, request):
    params = urlencode({"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": query})
    url = f"{os.environ.get('GAIA_TAP_URL', TAP_URL)}?{params}"
    if request is not None:
        import requests

        try:
            response = request(url, timeout=TIMEOUT)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as error:
            raise GaiaUnavailable(str(error)) from error
        if response.status_code in UNAVAILABLE:
            raise GaiaUnavailable(f"HTTP {response.status_code}")
        response.raise_for_status()
        return response.text

    try:
        with urlopen(url, timeout=TIMEOUT) as response:
            return response.read().decode("utf-8")
    except HTTPError as error:
        if error.code in UNAVAILABLE:
            raise GaiaUnavailable(f"HTTP {error.code}") from error
        raise
    except (URLError, TimeoutError, ConnectionError) as error:
        raise GaiaUnavailable(str(error)) from error


def _measurements(data):
    """Parse a table by source ID so row order and CSV formatting do not matter."""
    reader = csv.DictReader(io.StringIO(data))
    columns = reader.fieldnames or []
    if "source_id" not in columns or len(columns) < 2 or len(set(columns)) != len(columns):
        raise ValueError("Expected a Gaia CSV with a source_id and measurement columns")
    measurements = {}
    for row in reader:
        source_id = row["source_id"]
        if None in row or None in row.values() or not source_id.isascii() or not source_id.isdecimal():
            raise ValueError("Invalid row in Gaia CSV")
        if source_id in measurements:
            raise ValueError(f"Duplicate Gaia source ID {source_id}")
        try:
            values = {key: Decimal(value) if value else None for key, value in row.items()
                      if key != "source_id"}
        except InvalidOperation as error:
            raise ValueError(f"Invalid measurement for Gaia source ID {source_id}") from error
        if any(value is not None and not value.is_finite() for value in values.values()):
            raise ValueError(f"Non-finite measurement for Gaia source ID {source_id}")
        measurements[source_id] = values
    return set(columns), measurements


def query_csv(query, snapshot=None, *, request=None):
    """Try the live query. For a pinned sample, return its canonical CSV."""
    try:
        live = _download(query, request)
    except GaiaUnavailable as error:
        if snapshot is None:
            raise
        saved = Path(snapshot).read_text(encoding="utf-8")
        _measurements(saved)
        print(f"Gaia archive unavailable ({error}). Using snapshot {snapshot}.", file=sys.stderr)
        return saved

    actual = _measurements(live)
    if snapshot is None:
        return live

    saved = Path(snapshot).read_text(encoding="utf-8")
    if actual != _measurements(saved):
        raise ValueError(f"Live Gaia measurements differ from snapshot {snapshot}")
    print(f"Live Gaia measurements match snapshot {snapshot}.", file=sys.stderr)
    return saved
