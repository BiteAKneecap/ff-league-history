"""Compute league stats from data/league.db and write JSON for the site (site/data/).

    python -m ingest.export [--db FILE] [--out DIR]

Only owner display names and hashed owner ids are written: no ESPN member ids or emails.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from .espn_client import ROOT

TOP_N = 10


def _rows(con, sql, args=()):
    con.row_factory = sqlite3.Row
    return [dict(r) for r in con.execute(sql, args)]


def _pct(w, l, t):
    g = w + l + t
    return round((w + 0.5 * t) / g, 4) if g else 0.0


def load(con):
    seasons = {s["season"]: s for s in _rows(con, "SELECT * FROM seasons ORDER BY season")}
    owners = {o["owner_id"]: o["display_name"] for o in _rows(con, "SELECT * FROM owners")}
    teams = {(t["season"], t["team_id"]): t for t in _rows(con, "SELECT * FROM teams")}
    matchups = _rows(con, "SELECT * FROM matchups WHERE completed=1 ORDER BY season, week, matchup_id")
    return seasons, owners, teams, matchups


def team_games(matchups, teams):
    """One row per team per completed game."""
    out = []
    for m in matchups:
        for side, opp, pf, pa, won in (
            ("home_team", "away_team", m["home_pts"], m["away_pts"], "HOME"),
            ("away_team", "home_team", m["away_pts"], m["home_pts"], "AWAY"),
        ):
            t, o = teams.get((m["season"], m[side])), teams.get((m["season"], m[opp]))
            if not t or not o:
                continue
            res = "T" if m["winner"] == "TIE" else ("W" if m["winner"] == won else "L")
            out.append({
                "season": m["season"], "week": m["week"], "bracket": m["bracket"],
                "owner": t["owner_id"], "team": t["team_name"], "opp": o["owner_id"],
                "opp_team": o["team_name"], "pf": round(pf or 0, 2), "pa": round(pa or 0, 2), "result": res,
            })
    return out


def all_play(games):
    """{(season, owner): expected wins} from regular-season all-play."""
    by_week = defaultdict(list)
    for g in games:
        if g["bracket"] == "REG":
            by_week[(g["season"], g["week"])].append(g)
    exp = defaultdict(float)
    ap_wl = defaultdict(lambda: [0.0, 0.0])
    for (season, _), gs in by_week.items():
        n = len(gs)
        if n < 2:
            continue
        for g in gs:
            beats = sum(1 for x in gs if x is not g and x["pf"] < g["pf"]) + \
                0.5 * sum(1 for x in gs if x is not g and x["pf"] == g["pf"])
            exp[(season, g["owner"])] += beats / (n - 1)
            ap_wl[(season, g["owner"])][0] += beats
            ap_wl[(season, g["owner"])][1] += (n - 1) - beats
    return exp, ap_wl


def season_standings(seasons, teams, games, exp, ap_wl):
    out = {}
    for season, s in seasons.items():
        rows = {}
        for (yr, tid), t in teams.items():
            if yr != season:
                continue
            rows[t["owner_id"]] = {
                "owner": t["owner_id"], "team": t["team_name"], "team_id": tid,
                "w": 0, "l": 0, "t": 0, "pf": 0.0, "pa": 0.0,
                "po_w": 0, "po_l": 0, "rank": t["final_rank"], "seed": t["playoff_seed"],
                "espn": {"w": t["espn_wins"], "l": t["espn_losses"], "t": t["espn_ties"],
                         "pf": t["espn_pf"], "pa": t["espn_pa"]},
            }
        for g in games:
            if g["season"] != season or g["owner"] not in rows:
                continue
            r = rows[g["owner"]]
            if g["bracket"] == "REG":
                r[{"W": "w", "L": "l", "T": "t"}[g["result"]]] += 1
                r["pf"] += g["pf"]
                r["pa"] += g["pa"]
            elif g["bracket"] == "WINNERS":
                r["po_w" if g["result"] == "W" else "po_l"] += 1
        for r in rows.values():
            r["pf"], r["pa"] = round(r["pf"], 2), round(r["pa"], 2)
            gp = r["w"] + r["l"] + r["t"]
            r["pct"] = _pct(r["w"], r["l"], r["t"])
            r["ppg"] = round(r["pf"] / gp, 2) if gp else 0
            r["exp_w"] = round(exp.get((season, r["owner"]), 0), 2)
            r["luck"] = round(r["w"] + 0.5 * r["t"] - r["exp_w"], 2)
            apw, apl = ap_wl.get((season, r["owner"]), (0, 0))
            r["all_play"] = [round(apw, 1), round(apl, 1)]
            r["made_playoffs"] = bool((r["seed"] and r["seed"] <= s["playoff_teams"]) or r["po_w"] or r["po_l"])
        ordered = sorted(rows.values(), key=lambda r: (
            r["rank"] if (s["complete"] and r["rank"]) else 999, -r["pct"], -r["pf"]))
        out[season] = ordered
    return out


def champions(seasons, standings):
    out = []
    for season, s in seasons.items():
        rows = standings[season]
        ranked = [r for r in rows if r["rank"]]
        if not s["complete"] or not ranked:
            continue
        by_rank = sorted(ranked, key=lambda r: r["rank"])
        top_pf = max(rows, key=lambda r: r["pf"])
        out.append({
            "season": season,
            "champion": by_rank[0]["owner"], "champion_team": by_rank[0]["team"],
            "runner_up": by_rank[1]["owner"] if len(by_rank) > 1 else None,
            "third": by_rank[2]["owner"] if len(by_rank) > 2 else None,
            "last": by_rank[-1]["owner"], "last_team": by_rank[-1]["team"],
            "top_pf": top_pf["owner"], "top_pf_pts": top_pf["pf"],
            "luckiest": max(rows, key=lambda r: r["luck"])["owner"],
            "unluckiest": min(rows, key=lambda r: r["luck"])["owner"],
        })
    return out


def alltime(owners, standings, awards, games):
    acc = {o: {"owner": o, "seasons": 0, "w": 0, "l": 0, "t": 0, "pf": 0.0, "pa": 0.0, "po_apps": 0,
               "po_w": 0, "po_l": 0, "titles": 0, "runner_ups": 0, "lasts": 0, "luck": 0.0,
               "exp_w": 0.0, "finishes": [], "by_season": []} for o in owners}
    for season, rows in standings.items():
        for r in rows:
            a = acc[r["owner"]]
            a["seasons"] += 1
            for k in ("w", "l", "t", "pf", "pa", "po_w", "po_l", "luck", "exp_w"):
                a[k] += r[k]
            a["po_apps"] += int(r["made_playoffs"])
            if r["rank"]:
                a["finishes"].append(r["rank"])
            a["by_season"].append({k: r[k] for k in (
                "team", "w", "l", "t", "pf", "pa", "rank", "seed", "luck", "ppg", "made_playoffs")} | {"season": season})
    for aw in awards:
        acc[aw["champion"]]["titles"] += 1
        if aw["runner_up"]:
            acc[aw["runner_up"]]["runner_ups"] += 1
        acc[aw["last"]]["lasts"] += 1
    out = []
    for a in acc.values():
        if not a["seasons"]:
            continue
        gp = a["w"] + a["l"] + a["t"]
        a["pf"], a["pa"], a["luck"], a["exp_w"] = (round(a[k], 2) for k in ("pf", "pa", "luck", "exp_w"))
        a["pct"] = _pct(a["w"], a["l"], a["t"])
        a["ppg"] = round(a["pf"] / gp, 2) if gp else 0
        a["papg"] = round(a["pa"] / gp, 2) if gp else 0
        f = a.pop("finishes")
        a["best_finish"] = min(f) if f else None
        a["avg_finish"] = round(sum(f) / len(f), 2) if f else None
        own = sorted((g for g in games if g["owner"] == a["owner"]), key=lambda g: -g["pf"])
        a["best_week"] = own[0] if own else None
        a["worst_week"] = own[-1] if own else None
        out.append(a)
    return sorted(out, key=lambda a: (-a["titles"], -a["pct"], -a["pf"]))


def head_to_head(owners, games):
    cells = defaultdict(lambda: {"w": 0, "l": 0, "t": 0, "po_w": 0, "po_l": 0, "pf": 0.0, "pa": 0.0})
    meetings = defaultdict(list)
    for g in games:
        if g["bracket"] == "CONSOLATION":
            continue
        c = cells[(g["owner"], g["opp"])]
        if g["bracket"] == "REG":
            c[{"W": "w", "L": "l", "T": "t"}[g["result"]]] += 1
        else:
            c["po_w" if g["result"] == "W" else "po_l"] += 1
        c["pf"] += g["pf"]
        c["pa"] += g["pa"]
        if g["owner"] < g["opp"]:
            meetings[f"{g['owner']}|{g['opp']}"].append(
                {k: g[k] for k in ("season", "week", "bracket", "team", "opp_team", "pf", "pa", "result")})
    matrix = {a: {b: {k: (round(v, 2) if isinstance(v, float) else v) for k, v in c.items()}
                  for (x, b), c in cells.items() if x == a} for a in owners}
    return {"matrix": matrix, "meetings": meetings}


def streaks(games):
    by_owner = defaultdict(list)
    for g in sorted(games, key=lambda g: (g["season"], g["week"])):
        if g["bracket"] != "CONSOLATION":
            by_owner[g["owner"]].append(g)
    best = {"W": [], "L": []}
    for owner, gs in by_owner.items():
        run, start = None, 0
        for i, g in enumerate(gs + [None]):
            res = g["result"] if g else None
            if res != run:
                if run in best and i - start >= 2:
                    best[run].append({"owner": owner, "len": i - start,
                                      "from": [gs[start]["season"], gs[start]["week"]],
                                      "to": [gs[i - 1]["season"], gs[i - 1]["week"]],
                                      "active": g is None})
                run, start = res, i
    return {k: sorted(v, key=lambda s: -s["len"])[:TOP_N] for k, v in best.items()}


def records(games, standings):
    pick = lambda g: {k: g[k] for k in ("season", "week", "bracket", "owner", "team", "opp", "opp_team", "pf", "pa", "result")}
    once = [g for g in games if g["result"] == "W" or (g["result"] == "T" and g["owner"] < g["opp"])]
    season_rows = [dict(r, season=s) for s, rows in standings.items() for r in rows if (r["w"] + r["l"] + r["t"])]
    srow = lambda r: {k: r[k] for k in ("season", "owner", "team", "w", "l", "t", "pf", "pa", "ppg", "pct", "luck", "rank")}
    return {
        "high_score": [pick(g) for g in sorted(games, key=lambda g: -g["pf"])[:TOP_N]],
        "low_score": [pick(g) for g in sorted(games, key=lambda g: g["pf"])[:TOP_N]],
        "blowouts": [pick(g) | {"margin": round(g["pf"] - g["pa"], 2)}
                     for g in sorted(once, key=lambda g: -(g["pf"] - g["pa"]))[:TOP_N]],
        "closest": [pick(g) | {"margin": round(g["pf"] - g["pa"], 2)}
                    for g in sorted(once, key=lambda g: g["pf"] - g["pa"])[:TOP_N]],
        "high_combined": [pick(g) | {"total": round(g["pf"] + g["pa"], 2)}
                          for g in sorted(once, key=lambda g: -(g["pf"] + g["pa"]))[:TOP_N]],
        "best_season_ppg": [srow(r) for r in sorted(season_rows, key=lambda r: -r["ppg"])[:TOP_N]],
        "worst_season_ppg": [srow(r) for r in sorted(season_rows, key=lambda r: r["ppg"])[:TOP_N]],
        "best_record": [srow(r) for r in sorted(season_rows, key=lambda r: (-r["pct"], -r["pf"]))[:TOP_N]],
        "worst_record": [srow(r) for r in sorted(season_rows, key=lambda r: (r["pct"], r["pf"]))[:TOP_N]],
        "luckiest": [srow(r) for r in sorted(season_rows, key=lambda r: -r["luck"])[:TOP_N]],
        "unluckiest": [srow(r) for r in sorted(season_rows, key=lambda r: r["luck"])[:TOP_N]],
        "streaks": streaks(games),
    }


def transactions(con, teams, players):
    owner_of = lambda s, t: (teams.get((s, t)) or {}).get("owner_id")
    pts = {(r["season"], r["player_id"]): r["points"] for r in _rows(con, "SELECT * FROM player_seasons")}
    pinfo = lambda s, pid: {"id": pid, "name": (players.get(pid) or {}).get("name") or f"Player #{pid}",
                            "pos": (players.get(pid) or {}).get("position") or "?",
                            "season_pts": pts.get((s, pid))}
    trades = {}
    for r in _rows(con, "SELECT * FROM transactions WHERE kind='TRADE' ORDER BY date"):
        t = trades.setdefault(r["tx_id"], {"season": r["season"], "date": r["date"], "week": r["week"], "sides": {}})
        frm, to = owner_of(r["season"], r["from_team"]), owner_of(r["season"], r["to_team"])
        p = pinfo(r["season"], r["player_id"])
        for o in (frm, to):
            if o:
                t["sides"].setdefault(o, {"owner": o, "received": [], "sent": []})
        if to:
            t["sides"][to]["received"].append(p)
        if frm:
            t["sides"][frm]["sent"].append(p)
    trade_list = [dict(t, sides=list(t["sides"].values())) for t in trades.values()]

    moves, summary = [], defaultdict(lambda: {"adds": 0, "drops": 0, "waivers": 0, "fa": 0, "faab": 0, "trades": 0})
    for r in _rows(con, "SELECT * FROM transactions WHERE kind!='TRADE' ORDER BY date"):
        o = owner_of(r["season"], r["team_id"])
        if not o:
            continue
        s = summary[(r["season"], o)]
        if r["item_type"] == "ADD":
            s["adds"] += 1
            s["waivers" if r["kind"] == "WAIVER" else "fa"] += 1
            s["faab"] += r["bid"] or 0
        else:
            s["drops"] += 1
        moves.append({"season": r["season"], "date": r["date"], "owner": o, "kind": r["kind"],
                      "type": r["item_type"], "player": pinfo(r["season"], r["player_id"]), "bid": r["bid"]})
    for t in trade_list:
        for side in t["sides"]:
            summary[(t["season"], side["owner"])]["trades"] += 1
    return {
        "trades": sorted(trade_list, key=lambda t: (t["season"], t["date"] or "", t["week"] or 0), reverse=True),
        "moves": moves,
        "summary": [dict(v, season=s, owner=o) for (s, o), v in sorted(summary.items())],
    }


def drafts(con, teams, players):
    pts = defaultdict(dict)
    for r in _rows(con, "SELECT * FROM player_seasons WHERE points IS NOT NULL"):
        pts[r["season"]][r["player_id"]] = r["points"]
    out = {}
    for season in sorted({r["season"] for r in _rows(con, "SELECT DISTINCT season FROM draft_picks")}):
        picks = _rows(con, "SELECT * FROM draft_picks WHERE season=? ORDER BY overall", (season,))
        # positional finish rank among every player we know the season total for
        finish = {}
        by_pos = defaultdict(list)
        for pid, p in pts[season].items():
            by_pos[(players.get(pid) or {}).get("position")].append((p, pid))
        for pos, lst in by_pos.items():
            for i, (_, pid) in enumerate(sorted(lst, reverse=True)):
                finish[pid] = i + 1
        drafted_rank = defaultdict(int)
        rows = []
        for p in picks:
            pl = players.get(p["player_id"]) or {}
            pos = pl.get("position") or "?"
            drafted_rank[pos] += 1
            fr = finish.get(p["player_id"])
            team = teams.get((season, p["team_id"])) or {}
            rows.append({
                "overall": p["overall"], "round": p["round"], "pick": p["round_pick"],
                "owner": team.get("owner_id"), "team": team.get("team_name"),
                "player": pl.get("name") or f"Player #{p['player_id']}", "pos": pos,
                "keeper": bool(p["keeper"]), "bid": p["bid"],
                "pts": pts[season].get(p["player_id"]),
                "pos_drafted": drafted_rank[pos], "pos_finish": fr,
                "value": (drafted_rank[pos] - fr) if fr else None,
            })
        valued = [r for r in rows if r["value"] is not None and r["pos"] not in ("K", "D/ST")]
        out[season] = {
            "picks": rows,
            "steals": sorted(valued, key=lambda r: -r["value"])[:5],
            "busts": sorted([r for r in valued if r["round"] and r["round"] <= 6], key=lambda r: r["value"])[:5],
        }
    return out


def build_all(con) -> dict:
    seasons, owners, teams, matchups = load(con)
    players = {p["player_id"]: p for p in _rows(con, "SELECT * FROM players")}
    games = team_games(matchups, teams)
    exp, ap_wl = all_play(games)
    standings = season_standings(seasons, teams, games, exp, ap_wl)
    awards = champions(seasons, standings)
    current = max(seasons) if seasons else None
    season_pages = {}
    for season, s in seasons.items():
        gs = [g for g in games if g["season"] == season and (g["result"] == "W" or (g["result"] == "T" and g["owner"] < g["opp"]))]
        season_pages[season] = {
            **s, "standings": standings[season],
            "games": [{k: g[k] for k in ("week", "bracket", "owner", "team", "opp", "opp_team", "pf", "pa", "result")} for g in gs],
            "awards": next((a for a in awards if a["season"] == season), None),
        }
    return {
        "meta": {
            "league_name": seasons[current]["league_name"] if current else None,
            "seasons": sorted(seasons), "current_season": current,
            "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "owners": [{"id": o, "name": n} for o, n in sorted(owners.items(), key=lambda x: x[1].lower())],
        },
        "alltime": alltime(owners, standings, awards, games),
        "awards": awards,
        "seasons": season_pages,
        "h2h": head_to_head(owners, games),
        "records": records(games, standings),
        "transactions": transactions(con, teams, players),
        "drafts": drafts(con, teams, players),
    }


def write(data: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, obj in data.items():
        (out / f"{name}.json").write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "league.db")
    ap.add_argument("--out", type=Path, default=ROOT / "site" / "data")
    a = ap.parse_args(argv)
    data = build_all(sqlite3.connect(a.db))
    write(data, a.out)
    print(f"Wrote {len(data)} files to {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
