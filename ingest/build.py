"""One command for the whole pipeline: fetch from ESPN, rebuild the database, export site JSON.

    python -m ingest.build              # normal update (needs .env cookies)
    python -m ingest.build --all        # re-download every season
    python -m ingest.build --no-fetch   # rebuild from the cached raw files only
    python -m ingest.build --sample     # made-up data, to preview the site without ESPN
"""
from __future__ import annotations

import argparse

from . import export, fetch, make_sample, normalize
from .espn_client import ROOT


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--sample", action="store_true")
    a = ap.parse_args(argv)
    raw = ROOT / "data" / "raw"
    if a.sample:
        raw = ROOT / "data" / "raw_sample"
        make_sample.make(raw, 2016, 2025)
    elif not a.no_fetch:
        rc = fetch.main(["--all"] if a.all else [])
        if rc:
            return rc
    db = ROOT / "data" / "league.db"
    normalize.main(["--raw", str(raw), "--db", str(db)])
    return export.main(["--db", str(db)])


if __name__ == "__main__":
    raise SystemExit(main())
