#!/usr/bin/env python3
"""Fetch the demo market snapshot (end-of-day prices of the demo universe) into
backend/src/myportfolio/demo/snapshot.json.

Needs TWELVE_DATA_API_KEY and EODHD_API_KEY (environment or the git-ignored .env). Responses are
cached under data/cache/providers, so a re-run does not repeat calls that already answered
(EODHD bills failed calls too and allows 20 per day on the free plan).

    cd backend && uv run python ../scripts/fetch_demo_snapshot.py [--start D] [--end D]
"""

import argparse
import os
import sys
from datetime import date
from pathlib import Path

import httpx

from myportfolio.demo.fetch import SnapshotError, build_snapshot
from myportfolio.demo.snapshot import DEFAULT_SNAPSHOT_PATH, dump_snapshot
from myportfolio.demo.universe import PROVIDER_EODHD, PROVIDER_TWELVE_DATA, UNIVERSE
from myportfolio.providers.base import CallBudget, RateLimiter
from myportfolio.providers.eodhd import FREE_PLAN_DAILY_CALLS, EodhdClient
from myportfolio.providers.nbp import NbpClient
from myportfolio.providers.twelvedata import FREE_PLAN_INTERVAL_SECONDS, TwelveDataClient

ROOT = Path(__file__).resolve().parents[1]


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip("'\"")
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 17))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 30))
    parser.add_argument("--eodhd-budget", type=int, default=FREE_PLAN_DAILY_CALLS)
    parser.add_argument("--output", type=Path, default=DEFAULT_SNAPSHOT_PATH)
    args = parser.parse_args()

    env = {**read_env(ROOT / ".env"), **os.environ}
    missing = [k for k in ("TWELVE_DATA_API_KEY", "EODHD_API_KEY") if not env.get(k)]
    if missing:
        print(f"Missing in .env or environment: {', '.join(missing)}", file=sys.stderr)
        return 2

    with httpx.Client(timeout=30.0) as http:
        sources = {
            PROVIDER_TWELVE_DATA: TwelveDataClient(
                env["TWELVE_DATA_API_KEY"], http, RateLimiter(FREE_PLAN_INTERVAL_SECONDS)
            ),
            PROVIDER_EODHD: EodhdClient(
                env["EODHD_API_KEY"], http, CallBudget(args.eodhd_budget)
            ),
        }
        try:
            snapshot = build_snapshot(
                UNIVERSE, sources, NbpClient(http), args.start, args.end,
                ROOT / "data" / "cache" / "providers", log=lambda m: print(m, flush=True),
            )
        except SnapshotError as error:
            print(f"\nSnapshot not written: {error}", file=sys.stderr)
            return 1
    dump_snapshot(snapshot, args.output)
    print(f"\nWrote {args.output.relative_to(ROOT)} (as of {snapshot.as_of}, "
          f"{len(snapshot.instruments)} instruments)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
