"""Minimal ESPN fantasy football API client (standard library only).

Private leagues need the espn_s2 and SWID cookies of a league member.
Seasons from 2018 on live under /seasons/{year}/...; older seasons are only
served by /leagueHistory/{id}?seasonId={year}, which wraps the league in a list.
"""
from __future__ import annotations

import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl"
HISTORY_CUTOFF = 2018  # seasons before this use the leagueHistory endpoint
ROOT = Path(__file__).resolve().parent.parent


class EspnAuthError(RuntimeError):
    pass


def load_env(path: Path | None = None) -> None:
    """Load KEY=VALUE lines from .env into os.environ (without overriding)."""
    for p in [path] if path else [ROOT / ".env", ROOT / "ingest" / ".env"]:
        if p and p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class EspnClient:
    def __init__(self, league_id: str, espn_s2: str, swid: str, delay: float = 0.4):
        if not espn_s2 or not swid:
            raise EspnAuthError(
                "ESPN_S2 and ESPN_SWID must be set (see .env.example). "
                "The league is private, so ESPN refuses anonymous requests."
            )
        self.league_id = league_id
        self.cookie = f"espn_s2={espn_s2}; SWID={swid}"
        self.delay = delay

    @classmethod
    def from_env(cls) -> "EspnClient":
        load_env()
        return cls(
            os.environ.get("LEAGUE_ID", "1152349767"),
            os.environ.get("ESPN_S2", ""),
            os.environ.get("ESPN_SWID", ""),
        )

    # -- low level -----------------------------------------------------------
    def _get(self, url: str, params: list[tuple[str, str]], fantasy_filter: dict | None = None):
        full = url + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {
            "Cookie": self.cookie,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "league-history-fetcher/1.0",
        }
        if fantasy_filter is not None:
            headers["x-fantasy-filter"] = json.dumps(fantasy_filter)
        last_err = None
        for attempt in range(4):
            req = urllib.request.Request(full, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    body = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    time.sleep(self.delay)
                    return json.loads(body)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise EspnAuthError(
                        f"ESPN returned {e.code} for {full}. The espn_s2/SWID cookies are "
                        "missing, wrong or expired: refresh them (see README)."
                    ) from e
                if e.code == 404:
                    return None
                last_err = e
            except (urllib.error.URLError, TimeoutError) as e:
                last_err = e
            time.sleep(2 ** attempt)
        raise RuntimeError(f"ESPN request failed after retries: {full}: {last_err}")

    def league(self, season: int, views: list[str], extra: dict | None = None,
               fantasy_filter: dict | None = None):
        params = [("view", v) for v in views]
        for k, v in (extra or {}).items():
            params.append((k, str(v)))
        if season >= HISTORY_CUTOFF:
            url = f"{BASE}/seasons/{season}/segments/0/leagues/{self.league_id}"
            return self._get(url, params, fantasy_filter)
        url = f"{BASE}/leagueHistory/{self.league_id}"
        data = self._get(url, [("seasonId", str(season))] + params, fantasy_filter)
        if isinstance(data, list):
            return data[0] if data else None
        return data

    def communication(self, season: int, limit: int = 2000):
        """League activity feed (trades, adds, drops). Works for older seasons too."""
        ff = {"topics": {"filterType": {"value": ["ACTIVITY_TRANSACTIONS"]},
                         "limit": limit, "limitPerMessageSet": {"value": 25},
                         "offset": 0, "sortMessageDate": {"sortPriority": 1, "sortAsc": False}}}
        if season >= HISTORY_CUTOFF:
            url = f"{BASE}/seasons/{season}/segments/0/leagues/{self.league_id}/communication/"
            return self._get(url, [("view", "kona_league_communication")], ff)
        return None  # not served for leagueHistory seasons
