"""Download raw ESPN data for every season into data/raw/{season}/*.json.

    python -m ingest.fetch            # all missing seasons + the current one
    python -m ingest.fetch --all      # re-download everything
    python -m ingest.fetch --season 2024
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .espn_client import ROOT, EspnAuthError, EspnClient

RAW = ROOT / "data" / "raw"


def _save(season: int, name: str, data) -> None:
    d = RAW / str(season)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def _load(season: int, name: str):
    p = RAW / str(season) / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def find_current_season(client: EspnClient) -> tuple[int, dict]:
    today = dt.date.today()
    year = today.year if today.month >= 7 else today.year - 1
    last_err = None
    for y in (year, year - 1):
        # ESPN answers 401/403 (not 404) for a season a private league hasn't been renewed into
        try:
            data = client.league(y, ["mSettings", "mStatus"])
        except EspnAuthError as e:
            print(f"[{y}] not available ({e.__cause__.code if e.__cause__ else 'denied'}), trying the year before")
            last_err = e
            continue
        if data and data.get("settings"):
            return y, data
    if last_err:
        raise last_err
    raise RuntimeError("Could not find a current season for this league.")


def season_complete(league: dict) -> bool:
    st = league.get("status", {}) or {}
    if st.get("isActive") is False:
        return True
    final = st.get("finalScoringPeriod")
    latest = st.get("latestScoringPeriod")
    return bool(final and latest and latest > final)


def fetch_season(client: EspnClient, season: int) -> None:
    print(f"[{season}] league, teams, settings")
    league = client.league(season, ["mSettings", "mTeam", "mStatus"])
    if not league:
        print(f"[{season}] no data (league may not have existed), skipping")
        return
    _save(season, "league", league)

    print(f"[{season}] matchups")
    _save(season, "matchups", client.league(season, ["mMatchupScore", "mMatchup"]))

    print(f"[{season}] draft")
    _save(season, "draft", client.league(season, ["mDraftDetail"]))

    final = (league.get("status") or {}).get("finalScoringPeriod") or 18
    txs: dict = {}
    if season >= 2019:  # mTransactions2 is not populated for older seasons
        print(f"[{season}] transactions (weeks 0-{final})")
        for sp in range(0, final + 1):
            d = client.league(season, ["mTransactions2"], {"scoringPeriodId": sp})
            for t in (d or {}).get("transactions", []) or []:
                txs[t.get("id")] = t
    _save(season, "transactions", list(txs.values()))

    # weekly rosters: completed trades are rebuilt from week-to-week roster changes, because
    # ESPN's trade transaction records are incomplete and the activity feed is current-season only
    latest = (league.get("status") or {}).get("latestScoringPeriod") or final
    print(f"[{season}] weekly rosters (weeks 1-{min(final, latest)})")
    rosters = {}
    for sp in range(1, min(final, latest) + 1):
        d = client.league(season, ["mRoster"], {"scoringPeriodId": sp})
        rosters[sp] = {t["id"]: [e.get("playerId") for e in ((t.get("roster") or {}).get("entries") or [])]
                       for t in (d or {}).get("teams", []) or []}
    _save(season, "rosters", rosters)

    print(f"[{season}] activity feed")
    try:
        _save(season, "communication", client.communication(season))
    except RuntimeError as e:
        print(f"[{season}] activity feed unavailable: {e}")
        _save(season, "communication", None)

    # players: top scorers of the season (for positional finish ranks) + every referenced id
    print(f"[{season}] players")
    ids = set()
    for p in ((_load(season, "draft") or {}).get("draftDetail") or {}).get("picks", []) or []:
        ids.add(p.get("playerId"))
    for t in txs.values():
        for it in t.get("items", []) or []:
            ids.add(it.get("playerId"))
    ids.discard(None)
    players: dict = {}
    # ESPN rejects (400) a limit above ~1000, and a filterIds request that also carries a limit
    filters = [{"players": {
        "limit": 1000,
        "sortAppliedStatTotal": {"sortAsc": False, "sortPriority": 1, "value": f"00{season}"},
    }}]
    id_list = sorted(ids)
    for i in range(0, len(id_list), 200):
        filters.append({"players": {"filterIds": {"value": id_list[i:i + 200]}}})
    for flt in filters:
        try:
            d = client.league(season, ["kona_player_info"], fantasy_filter=flt)
        except RuntimeError as e:
            print(f"[{season}] player lookup failed: {e}")
            d = None
        for p in (d or {}).get("players", []) or []:
            pl = p.get("player") or {}
            if pl.get("id") is not None:
                players[pl["id"]] = p
    _save(season, "players", list(players.values()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="re-download every season")
    ap.add_argument("--season", type=int, action="append", help="only these seasons")
    args = ap.parse_args(argv)
    try:
        client = EspnClient.from_env()
        current, cur_data = find_current_season(client)
        seasons = sorted(set((cur_data.get("status") or {}).get("previousSeasons", []) + [current]))
        if args.season:
            seasons = [s for s in seasons if s in args.season] or args.season
        print(f"League {client.league_id}: seasons {seasons}")
        for s in seasons:
            cached = _load(s, "league")
            if not args.all and not args.season and s != current and cached and season_complete(cached):
                print(f"[{s}] cached, skipping")
                continue
            fetch_season(client, s)
    except EspnAuthError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
