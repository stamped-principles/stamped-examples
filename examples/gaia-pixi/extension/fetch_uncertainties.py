"""Retrieve DR3 errors and GSP-Phot intervals for the saved Gaia sample."""

import argparse
import csv
import io
from pathlib import Path

import requests

from gaia_archive import TIMEOUT, query_csv


FIELDS = ["source_id", "parallax", "parallax_error", "distance_gspphot",
          "distance_gspphot_lower", "distance_gspphot_upper"]


def read_url(url):
    response = requests.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    return response.text


def fetch(baseline, output, snapshot=None):
    with Path(baseline).open() as stream:
        ids = [row["source_id"] for row in csv.DictReader(stream)]
    if not ids or any(not source_id.isascii() or not source_id.isdecimal() for source_id in ids):
        raise ValueError("Expected Gaia source IDs")
    query = (
        f"SELECT {', '.join(FIELDS)} FROM gaiadr3.gaia_source "
        f"WHERE source_id IN ({','.join(ids)})"
    )
    data = query_csv(query, snapshot, get=read_url)
    reader = csv.DictReader(io.StringIO(data))
    rows = list(reader)
    if set(reader.fieldnames or []) != set(FIELDS):
        raise ValueError("The response does not have the expected measurement columns")
    if len(rows) != len(ids) or {row["source_id"] for row in rows} != set(ids):
        raise ValueError("The response does not cover the saved sample exactly")

    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: int(row["source_id"])))
    print(f"Saved {len(rows)} sources to {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("output")
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    fetch(args.baseline, args.output, args.snapshot)
