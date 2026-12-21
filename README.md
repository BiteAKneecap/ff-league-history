# League history site

A record book for `Detroit's Year` ESPN fantasy football league. It covers standings, points for and against, head-to-head records, playoffs, the record book, luck, trades, waivers and drafts for every season on ESPN.

It has three parts:

1. **`ingest/`** is plain Python with no packages to install. It downloads league data from ESPN into `data/raw/`, builds a SQLite database at `data/league.db`, and writes JSON into `site/data/`.
2. **`site/`** is a static HTML, CSS and JavaScript page with no build step. It reads that JSON.
3. **`.github/workflows/update.yml`** rebuilds and redeploys the site to GitHub Pages every Tuesday during the season.

## One-time setup

### 1. Get your ESPN cookies
Our league is private, so ESPN only answers requests that carry a league member's login cookies.

1. Log into https://fantasy.espn.com in Chrome or Edge.
2. Press F12 to open DevTools, then go to **Application**, then **Cookies**, then `https://fantasy.espn.com`.
3. Copy the values of `espn_s2` (a long string) and `SWID` (looks like `{XXXXXXXX-...}`, braces included).
4. Copy `.env.example` to `.env` and paste the two values in.

`.env` is gitignored. Never commit it, because those cookies give access to your ESPN account. They last about a year. When the fetch fails with a 401 or 403, repeat these steps.

### 2. Run it locally (needs Python 3.10 or later)
```powershell
python -m ingest.build
```

```powershell
python -m http.server 8000 -d site
```
Then open http://localhost:8000.

The first run downloads every season, which takes a few minutes. Later runs only re-download the current season.

To try the site without ESPN, use `python -m ingest.build --sample`. It builds made-up data that has nothing to do with the real league.

### 3. Publish with GitHub Pages
1. Create a GitHub repo and push this folder to it.
2. In the repo, go to **Settings**, then **Secrets and variables**, then **Actions**. Add `ESPN_S2` and `ESPN_SWID`.
3. Go to **Settings**, then **Pages**, and set **Source** to **GitHub Actions**.
4. Go to **Actions**, then **Update league site**, then **Run workflow**. Tick **Re-download every season** the first time.

**Privacy.** A GitHub Pages site is public to anyone who has the link. The site only shows owners' first name and last initial. It never shows ESPN account ids or emails. Raw ESPN files stay out of git and live only in the Actions cache. If the league wants the site behind a login, host `site/` on Cloudflare Pages and turn on Cloudflare Access.

## Fixing owner names
Owners are tracked across seasons by their ESPN account, so a team rename doesn't split anyone's history. In the site's JSON each owner has a short id, and the owner page URL shows it (`#/owner/<id>`). To change how a name is shown, or to join two ESPN accounts that belong to one person, create `ingest/owners.json`:

```json
{
  "names": { "3f9a1c0b2d": "Alan" },
  "merge": { "old_account_id": "3f9a1c0b2d" }
}
```

Then run `python -m ingest.build --no-fetch`.

## Commands
| Command | What it does |
|---|---|
| `python -m ingest.build` | Fetch the current season and any missing ones, then rebuild everything |
| `python -m ingest.build --all` | Re-download every season |
| `python -m ingest.build --no-fetch` | Rebuild from the cached raw files only |
| `python -m ingest.fetch --season 2021` | Re-download one season |
| `python -m unittest discover -s ingest/tests -t .` | Run the tests |

## How stats are counted
- **W-L-T, PF and PA** count regular-season games only. The build checks these against ESPN's own standings.
- **Playoffs** means winners-bracket games. Consolation games are kept out of every record and of head-to-head totals.
- **All-play and luck.** Every week, each team is compared against every other team's score. Luck is actual wins minus the wins that all-play predicts.
- **Draft value** is where a player was taken at his position (say RB8) compared with where he finished in season points (say RB3). In that example the value is +5.

## How trades are found
ESPN's own trade records turned out to be incomplete. Most completed trades were missing, and the ones present were labelled canceled or pending. ESPN's activity feed is accurate, but it only covers the current season. So:

- **Current season:** trades come from the activity feed.
- **Past seasons:** trades are rebuilt from weekly rosters. A player who moved straight from one team to another, with no waiver or free-agent pickup that week, counts as traded.

Tested against ESPN, this matched all 9 trades in the 2026 activity feed exactly. Against ESPN's Transaction Counter, it matched every team in 2021 and 2025, and 10 to 12 of 14 teams in 2022 through 2024, with season totals within 4. The misses are mostly players who were traded and then dropped within the same week, which leaves no trace on the weekly rosters.

ESPN's data address changed in 2026 from `.../apps/fantasy/ffl/...` to `.../apis/v3/games/ffl/...`. If downloads start failing with 403 for every request, ESPN has probably moved it again. Open the league page, check which addresses it loads, and update `BASE` in `ingest/espn_client.py`.
