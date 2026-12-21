"""Load cached raw ESPN JSON (data/raw) into a clean SQLite database (data/league.db).

    python -m ingest.normalize [--raw DIR] [--db FILE]

Owners (not teams) are the stable identity across seasons. Owner ids are a short
hash of the ESPN member id, so the real id never reaches the published site.
Use ingest/owners.json to rename owners or merge two accounts of one person:
    {"names": {"<owner_id>": "Alan"}, "merge": {"<old_owner_id>": "<owner_id>"}}
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from .espn_client import ROOT

POSITIONS = {1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "D/ST", 7: "OP", 9: "DL", 10: "LB", 11: "DB"}
# activity-feed message types (kona_league_communication)
MSG_TRADE = {244}
MSG_FA_ADD = {178}
MSG_WAIVER_ADD = {180}
MSG_DROP = {179, 181, 239}

SCHEMA = """
CREATE TABLE seasons(season INTEGER PRIMARY KEY, league_name TEXT, team_count INTEGER,
  reg_weeks INTEGER, playoff_teams INTEGER, current_week INTEGER, complete INTEGER, auction INTEGER);
CREATE TABLE owners(owner_id TEXT PRIMARY KEY, display_name TEXT);
CREATE TABLE teams(season INTEGER, team_id INTEGER, owner_id TEXT, team_name TEXT, abbrev TEXT,
  final_rank INTEGER, playoff_seed INTEGER, espn_wins INTEGER, espn_losses INTEGER, espn_ties INTEGER,
  espn_pf REAL, espn_pa REAL, PRIMARY KEY(season, team_id));
CREATE TABLE matchups(season INTEGER, week INTEGER, matchup_id INTEGER, home_team INTEGER,
  away_team INTEGER, home_pts REAL, away_pts REAL, winner TEXT, is_playoff INTEGER, bracket TEXT,
  completed INTEGER, PRIMARY KEY(season, matchup_id));
CREATE TABLE draft_picks(season INTEGER, overall INTEGER, round INTEGER, round_pick INTEGER,
  team_id INTEGER, player_id INTEGER, keeper INTEGER, bid REAL, PRIMARY KEY(season, overall));
CREATE TABLE transactions(tx_id TEXT, season INTEGER, date TEXT, kind TEXT, item_type TEXT,
  team_id INTEGER, player_id INTEGER, from_team INTEGER, to_team INTEGER, bid REAL, week INTEGER);
CREATE TABLE players(player_id INTEGER PRIMARY KEY, name TEXT, position TEXT);
CREATE TABLE player_seasons(season INTEGER, player_id INTEGER, points REAL, PRIMARY KEY(season, player_id));
"""


def owner_hash(member_id: str) -> str:
    return hashlib.sha1(member_id.strip("{}").lower().encode()).hexdigest()[:10]


def _ms_to_iso(ms) -> str | None:
    if not ms:
        return None
    return dt.datetime.fromtimestamp(ms / 1000, tz=dt.timezone.utc).date().isoformat()


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _member_name(m: dict) -> str:
    first, last = (m.get("firstName") or "").strip(), (m.get("lastName") or "").strip()
    if first:
        return f"{first} {last[:1]}." if last else first
    return m.get("displayName") or "Unknown"


def load_overrides() -> dict:
    p = ROOT / "ingest" / "owners.json"
    o = _load(p) or {}
    return {"names": o.get("names", {}), "merge": o.get("merge", {})}


def build(raw_dir: Path, db_path: Path) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    ov = load_overrides()
    owners: dict[str, str] = {}
    owner_seen: dict[str, int] = {}  # latest season a name was seen, so newest name wins

    def resolve(oid: str) -> str:
        seen = set()
        while oid in ov["merge"] and oid not in seen:
            seen.add(oid)
            oid = ov["merge"][oid]
        return oid

    seasons = sorted(int(p.name) for p in raw_dir.iterdir() if p.is_dir() and p.name.isdigit())
    for season in seasons:
        sd = raw_dir / str(season)
        league = _load(sd / "league.json")
        if not league:
            continue
        settings = league.get("settings") or {}
        sched = settings.get("scheduleSettings") or {}
        status = league.get("status") or {}
        reg_weeks = sched.get("matchupPeriodCount") or 13
        playoff_teams = sched.get("playoffTeamCount") or 4
        teams_raw = league.get("teams") or []
        draft_type = (settings.get("draftSettings") or {}).get("type")
        final = status.get("finalScoringPeriod")
        latest = status.get("latestScoringPeriod")
        complete = int(status.get("isActive") is False or bool(final and latest and latest > final))
        con.execute("INSERT INTO seasons VALUES (?,?,?,?,?,?,?,?)", (
            season, settings.get("name"), len(teams_raw), reg_weeks, playoff_teams,
            status.get("currentMatchupPeriod"), complete, int(draft_type == "AUCTION")))

        members = {m.get("id"): m for m in league.get("members") or []}
        seeds: dict[int, int] = {}
        for t in teams_raw:
            tid = t.get("id")
            swid = t.get("primaryOwner") or next(iter(t.get("owners") or []), None)
            if isinstance(swid, dict):
                swid = swid.get("id")
            oid = resolve(owner_hash(swid) if swid else f"team{tid}")
            name = (t.get("name") or f"{t.get('location', '')} {t.get('nickname', '')}").strip() \
                or t.get("abbrev") or f"Team {tid}"
            disp = _member_name(members[swid]) if swid in members else name
            if oid not in owner_seen or season >= owner_seen[oid]:
                owners[oid], owner_seen[oid] = disp, season
            rec = (t.get("record") or {}).get("overall") or {}
            seeds[tid] = t.get("playoffSeed") or 99
            con.execute("INSERT INTO teams VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                season, tid, oid, name, t.get("abbrev"),
                t.get("rankCalculatedFinal") or t.get("finalStandingsPosition") or None,
                t.get("playoffSeed"), rec.get("wins"), rec.get("losses"), rec.get("ties"),
                rec.get("pointsFor"), rec.get("pointsAgainst")))

        # --- matchups -------------------------------------------------------
        mdata = _load(sd / "matchups.json") or league
        for m in mdata.get("schedule") or []:
            home, away = m.get("home") or {}, m.get("away") or {}
            if not away or away.get("teamId") is None:
                continue  # bye week / unopposed
            week = m.get("matchupPeriodId")
            is_po = int(week > reg_weeks)
            tier = m.get("playoffTierType")
            if not is_po:
                bracket = "REG"
            elif tier and tier != "NONE":
                bracket = "WINNERS" if tier == "WINNERS_BRACKET" else "CONSOLATION"
            else:  # older data has no tier: winners bracket if both teams were playoff seeds
                both = seeds.get(home["teamId"], 99) <= playoff_teams and seeds.get(away["teamId"], 99) <= playoff_teams
                bracket = "WINNERS" if both else "CONSOLATION"
            winner = m.get("winner") or "UNDECIDED"
            con.execute("INSERT INTO matchups VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                season, week, m.get("id"), home.get("teamId"), away.get("teamId"),
                home.get("totalPoints"), away.get("totalPoints"), winner, is_po, bracket,
                int(winner in ("HOME", "AWAY", "TIE"))))

        # --- draft ----------------------------------------------------------
        draft = _load(sd / "draft.json") or {}
        for p in ((draft.get("draftDetail") or {}).get("picks") or []):
            con.execute("INSERT OR REPLACE INTO draft_picks VALUES (?,?,?,?,?,?,?,?)", (
                season, p.get("overallPickNumber"), p.get("roundId"), p.get("roundPickNumber"),
                p.get("teamId"), p.get("playerId"), int(bool(p.get("keeper"))), p.get("bidAmount")))

        # --- transactions ---------------------------------------------------
        # adds/drops come from ESPN's transaction records; completed trades come from the
        # activity feed when ESPN still serves it (current season), else from weekly rosters
        rows = _transactions(season, _load(sd / "transactions.json") or [])
        comm = _communication(season, _load(sd / "communication.json"))
        if not rows:
            rows = [r for r in comm if r[3] != "TRADE"]
        trades = [r for r in comm if r[3] == "TRADE"]
        if not trades:
            adds = defaultdict(set)  # (player, team) -> weeks it was picked up
            for r in rows:
                if r[4] == "ADD":
                    adds[(r[6], r[5])].add(r[10])
            trades = _roster_trades(season, _load(sd / "rosters.json"), draft, adds)
        con.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows + trades)

        # --- players --------------------------------------------------------
        for entry in _load(sd / "players.json") or []:
            pl = entry.get("player") or entry
            pid = pl.get("id")
            if pid is None:
                continue
            con.execute("INSERT OR REPLACE INTO players VALUES (?,?,?)", (
                pid, pl.get("fullName"), POSITIONS.get(pl.get("defaultPositionId"), "?")))
            for s in pl.get("stats") or []:
                if s.get("seasonId") == season and s.get("statSourceId") == 0 and s.get("statSplitTypeId") == 0:
                    con.execute("INSERT OR REPLACE INTO player_seasons VALUES (?,?,?)",
                                (season, pid, s.get("appliedTotal")))

    for oid, name in owners.items():
        con.execute("INSERT INTO owners VALUES (?,?)", (oid, ov["names"].get(oid, name)))
    con.commit()
    return con


def _transactions(season: int, txs: list) -> list:
    """Waiver and free-agent adds/drops. Trades are NOT taken from here: ESPN's trade
    records are incomplete and mislabelled (completed trades show as CANCELED/PENDING)."""
    rows = []
    for t in txs:
        ttype = t.get("type") or ""
        if t.get("status") != "EXECUTED" or ttype not in ("WAIVER", "FREEAGENT"):
            continue
        date = _ms_to_iso(t.get("processDate") or t.get("proposedDate"))
        kind = "WAIVER" if ttype == "WAIVER" else "FA"
        for i in t.get("items") or []:
            it = i.get("type")
            if it not in ("ADD", "DROP"):
                continue
            team = i.get("toTeamId") if it == "ADD" else i.get("fromTeamId")
            rows.append((str(t.get("id")), season, date, kind, it, team if team is not None else t.get("teamId"),
                         i.get("playerId"), i.get("fromTeamId"), i.get("toTeamId"),
                         t.get("bidAmount") if it == "ADD" else None, t.get("scoringPeriodId")))
    return rows


def _roster_trades(season: int, rosters, draft: dict, adds: dict) -> list:
    """Rebuild completed trades from week-to-week roster changes.

    A player found on team A one week and team B the next moved directly between them.
    Moves explained by a waiver/free-agent add in that window are drop-then-pickups.
    The rest are trades: two-team swaps, cycles among three or more teams, and one-sided
    moves (the return was a player released before the next weekly snapshot, or nothing).
    Checked against ESPN's activity feed (2026) and Transaction Counter.
    """
    if not rosters:
        return []
    weeks = {0: defaultdict(list)}
    for p in ((draft or {}).get("draftDetail") or {}).get("picks") or []:
        weeks[0][str(p.get("teamId"))].append(p.get("playerId"))
    for sp, teams in rosters.items():
        weeks[int(sp)] = teams
    rows = []
    ks = sorted(weeks)
    for prev, cur in zip(ks, ks[1:]):
        owner_prev = {p: int(t) for t, ps in weeks[prev].items() for p in ps}
        moves = [(p, owner_prev[p], int(t)) for t, ps in weeks[cur].items() for p in ps
                 if p in owner_prev and owner_prev[p] != int(t)
                 and not any(w is None or prev <= w <= cur for w in adds.get((p, int(t)), ()))]
        # two-team swaps first, so two separate trades by one team in one week stay separate
        by_pair = defaultdict(list)
        for m in moves:
            by_pair[frozenset(m[1:])].append(m)
        rest = []
        for pair, ms in by_pair.items():
            if len({m[1] for m in ms}) == 2:
                a, b = sorted(pair)
                tid = f"r{season}-{cur}-{a}-{b}"
                rows += [(tid, season, None, "TRADE", "TRADE", t, p, f, t, None, cur) for p, f, t in ms]
            else:
                rest += ms
        moves = rest
        # what's left: three-or-more-team trades are cycles of one-way moves
        parent = {}
        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for _, f, t in moves:
            parent[find(f)] = find(t)
        groups = defaultdict(list)
        for m in moves:
            groups[find(m[1])].append(m)
        for root, ms in groups.items():
            senders, receivers = {m[1] for m in ms}, {m[2] for m in ms}
            if senders == receivers:  # a cycle: one multi-team trade
                tid = f"r{season}-{cur}-{root}"
                rows += [(tid, season, None, "TRADE", "TRADE", t, p, f, t, None, cur) for p, f, t in ms]
            else:  # unexplained one-sided moves: one trade per team pair
                for (f, t), pms in _group(ms).items():
                    tid = f"r{season}-{cur}-{f}-{t}-1"
                    rows += [(tid, season, None, "TRADE", "TRADE", t, p, f, t, None, cur) for p, _, _ in pms]
    return rows


def _group(moves):
    g = defaultdict(list)
    for m in moves:
        g[(m[1], m[2])].append(m)
    return g


def _communication(season: int, comm) -> list:
    rows = []
    for topic in (comm or {}).get("topics") or []:
        date = _ms_to_iso(topic.get("date"))
        tid = f"c{topic.get('id')}"
        for m in topic.get("messages") or []:
            mt, pid = m.get("messageTypeId"), m.get("targetId")
            frm, to = m.get("from"), m.get("to")
            if mt in MSG_TRADE:
                rows.append((tid, season, date, "TRADE", "TRADE", to, pid, frm, to, None, None))
            elif mt in MSG_FA_ADD or mt in MSG_WAIVER_ADD:
                rows.append((tid, season, date, "WAIVER" if mt in MSG_WAIVER_ADD else "FA", "ADD",
                             to, pid, None, to, None, None))
            elif mt in MSG_DROP:
                rows.append((tid, season, date, "FA", "DROP", frm, pid, frm, None, None, None))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "league.db")
    a = ap.parse_args(argv)
    con = build(a.raw, a.db)
    n = con.execute("SELECT COUNT(*) FROM seasons").fetchone()[0]
    g = con.execute("SELECT COUNT(*) FROM matchups").fetchone()[0]
    print(f"Built {a.db}: {n} seasons, {g} matchups")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
