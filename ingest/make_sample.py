"""Write a fake, ESPN-shaped raw dataset for testing and for previewing the site
before the real cookies are set up. Every name and number in it is made up.

    python -m ingest.make_sample [--out data/raw_sample] [--seasons 2016-2025]
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from .espn_client import ROOT

FIRST = ["Sample Owner A", "Sample Owner B", "Sample Owner C", "Sample Owner D", "Sample Owner E",
         "Sample Owner F", "Sample Owner G", "Sample Owner H", "Sample Owner I", "Sample Owner J"]
TEAM_WORDS = ["Gridiron", "Blitz", "Hail Mary", "End Zone", "Fumble", "Red Zone", "Pylon", "Audible",
              "Two Point", "Pick Six", "Sack", "Huddle"]
POS_IDS = [1] * 2 + [2] * 5 + [3] * 5 + [4] * 2 + [5] + [16]


def swid(i):
    return "{%08d-0000-0000-0000-%012d}" % (i, i)


def make(out: Path, first: int, last: int, seed: int = 7) -> None:
    rng = random.Random(seed)
    n, reg, po = 10, 13, 4
    skill = [rng.uniform(-12, 12) for _ in range(n)]
    players = [{"id": 1000 + i, "fullName": f"Sample Player {i}", "defaultPositionId": rng.choice(POS_IDS)}
               for i in range(400)]
    for season in range(first, last + 1):
        sd = out / str(season)
        sd.mkdir(parents=True, exist_ok=True)
        members = [{"id": swid(i), "displayName": f"owner{i}", "firstName": FIRST[i].rsplit(" ", 1)[0],
                    "lastName": FIRST[i].rsplit(" ", 1)[1]} for i in range(n)]
        # schedule: round robin, then playoffs
        sched, mid = [], 1
        scores = {}
        for wk in range(1, reg + 1):
            order = list(range(n))
            rng.shuffle(order)
            for a, b in zip(order[::2], order[1::2]):
                pa = round(rng.gauss(110 + skill[a], 22), 2)
                pb = round(rng.gauss(110 + skill[b], 22), 2)
                sched.append({"id": mid, "matchupPeriodId": wk, "playoffTierType": "NONE",
                              "home": {"teamId": a + 1, "totalPoints": pa},
                              "away": {"teamId": b + 1, "totalPoints": pb},
                              "winner": "HOME" if pa > pb else "AWAY" if pb > pa else "TIE"})
                mid += 1
                for t, f, ag in ((a, pa, pb), (b, pb, pa)):
                    w = scores.setdefault(t, [0, 0, 0, 0.0, 0.0])
                    w[0 if f > ag else 1 if ag > f else 2] += 1
                    w[3] += f
                    w[4] += ag
        seeds = sorted(range(n), key=lambda t: (-scores[t][0], -scores[t][3]))
        # playoffs: 1v4, 2v3, final, 3rd place; losers bracket game for 5..
        def game(wk, a, b, tier):
            nonlocal mid
            pa = round(rng.gauss(112 + skill[a], 22), 2)
            pb = round(rng.gauss(112 + skill[b], 22), 2)
            if pa == pb:
                pa += 0.01
            sched.append({"id": mid, "matchupPeriodId": wk, "playoffTierType": tier,
                          "home": {"teamId": a + 1, "totalPoints": pa},
                          "away": {"teamId": b + 1, "totalPoints": pb},
                          "winner": "HOME" if pa > pb else "AWAY"})
            mid += 1
            return (a, b) if pa > pb else (b, a)
        w1, l1 = game(reg + 1, seeds[0], seeds[3], "WINNERS_BRACKET")
        w2, l2 = game(reg + 1, seeds[1], seeds[2], "WINNERS_BRACKET")
        game(reg + 1, seeds[4], seeds[5], "LOSERS_CONSOLATION_LADDER")
        champ, runner = game(reg + 2, w1, w2, "WINNERS_BRACKET")
        third, fourth = game(reg + 2, l1, l2, "WINNERS_CONSOLATION_LADDER")
        final_order = [champ, runner, third, fourth] + seeds[4:]
        teams = []
        for t in range(n):
            w, l, ti, pf, pa = scores[t]
            teams.append({
                "id": t + 1, "abbrev": f"T{t + 1}", "primaryOwner": swid(t), "owners": [swid(t)],
                "name": f"{rng.choice(TEAM_WORDS)} {rng.choice(TEAM_WORDS)} {t + 1}",
                "rankCalculatedFinal": final_order.index(t) + 1, "playoffSeed": seeds.index(t) + 1,
                "record": {"overall": {"wins": w, "losses": l, "ties": ti,
                                       "pointsFor": round(pf, 2), "pointsAgainst": round(pa, 2)}},
            })
        league = {"id": 1, "seasonId": season, "members": members, "teams": teams,
                  "settings": {"name": "Sample League", "draftSettings": {"type": "SNAKE"},
                               "scheduleSettings": {"matchupPeriodCount": reg, "playoffTeamCount": po}},
                  "status": {"isActive": False, "currentMatchupPeriod": reg + 2,
                             "finalScoringPeriod": 17, "latestScoringPeriod": 18,
                             "previousSeasons": list(range(first, season))}}
        pool = players[:]
        rng.shuffle(pool)
        picks = []
        for rd in range(1, 16):
            order = list(range(n)) if rd % 2 else list(range(n))[::-1]
            for i, t in enumerate(order):
                pl = pool.pop()
                picks.append({"overallPickNumber": (rd - 1) * n + i + 1, "roundId": rd,
                              "roundPickNumber": i + 1, "teamId": t + 1, "playerId": pl["id"], "keeper": False})
        txs = []
        roster = {t: [p["playerId"] for p in picks if p["teamId"] == t + 1] for t in range(n)}
        trade_weeks = {}
        for wk in sorted(rng.randint(2, 12) for _ in range(rng.randint(2, 6))):  # week order, so replay is valid
            a, b = rng.sample(range(n), 2)
            pa_, pb_ = rng.choice(roster[a]), rng.choice(roster[b])
            trade_weeks.setdefault(wk, []).append((a, b, pa_, pb_))
            roster[a].remove(pa_); roster[b].remove(pb_)
            roster[a].append(pb_); roster[b].append(pa_)
        roster = {t: [p["playerId"] for p in picks if p["teamId"] == t + 1] for t in range(n)}
        rosters = {}
        for wk in range(1, 18):
            for a, b, pa_, pb_ in trade_weeks.get(wk, []):
                roster[a].remove(pa_); roster[b].remove(pb_)
                roster[a].append(pb_); roster[b].append(pa_)
            rosters[wk] = {t + 1: list(ps) for t, ps in roster.items()}
        for k in range(40):
            t = rng.randrange(n)
            add, drop = rng.sample(players, 2)
            wv = rng.random() < 0.5
            txs.append({"id": f"mv{season}{k}", "type": "WAIVER" if wv else "FREEAGENT", "status": "EXECUTED",
                        "teamId": t + 1, "bidAmount": rng.randint(0, 30) if wv else 0,
                        "processDate": 1_600_000_000_000 + (season - 2020) * 31_536_000_000 + k * 86_400_000 * 3,
                        "items": [{"type": "ADD", "playerId": add["id"], "fromTeamId": 0, "toTeamId": t + 1},
                                  {"type": "DROP", "playerId": drop["id"], "fromTeamId": t + 1, "toTeamId": 0}]})
        plist = [{"player": dict(p, stats=[{"seasonId": season, "statSourceId": 0, "statSplitTypeId": 0,
                                            "appliedTotal": round(max(0, rng.gauss(120, 70)), 1)}])}
                 for p in players]
        files = {"league": league, "matchups": {"schedule": sched}, "draft": {"draftDetail": {"picks": picks}},
                 "transactions": txs, "communication": None, "players": plist,
                 "rosters": rosters}
        for name, obj in files.items():
            (sd / f"{name}.json").write_text(json.dumps(obj), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "raw_sample")
    ap.add_argument("--seasons", default="2016-2025")
    a = ap.parse_args(argv)
    lo, hi = (int(x) for x in a.seasons.split("-"))
    make(a.out, lo, hi)
    print(f"Sample data written to {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
