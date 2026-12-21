import { lineChart, divergingBars, divergingFill } from "./charts.js";

const FILES = ["meta", "alltime", "awards", "seasons", "h2h", "records", "transactions", "drafts"];
const D = {};
const app = document.getElementById("app");

// ---------- helpers ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const f1 = (v) => (v == null ? "–" : Number(v).toFixed(1));
const f2 = (v) => (v == null ? "–" : Number(v).toFixed(2));
const pct = (v) => (v == null ? "–" : v.toFixed(3).replace(/^0/, ""));
const sgn = (v) => (v == null ? "–" : (v > 0 ? "+" : "") + Number(v).toFixed(1));
const rec = (r) => `${r.w}-${r.l}${r.t ? "-" + r.t : ""}`;
const ord = (n) => (n == null ? "–" : n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th"));
let OWN = {};
const name = (id) => OWN[id]?.name ?? "Unknown";
const initials = (n) => n.split(/\s+/).filter(Boolean).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
const titles = (id) => D.awards.filter((a) => a.champion === id).length;
const chip = (id, { cups = true } = {}) => {
  const t = cups ? titles(id) : 0;
  return `<a class="chip" href="#/owner/${id}"><span class="mono" aria-hidden="true">${esc(initials(name(id)))}</span>` +
    `<span class="nm">${esc(name(id))}</span>${t ? `<span class="cup" title="${t} title${t > 1 ? "s" : ""}">${t > 3 ? "🏆×" + t : "🏆".repeat(t)}</span>` : ""}</a>`;
};
const bracketTag = (b) => (b === "WINNERS" ? '<span class="tag po">Playoffs</span>' : b === "CONSOLATION" ? '<span class="tag">Consolation</span>' : "");
const seasonOpts = (cur, path) => `<label class="row"><span class="muted">Season</span>
  <select onchange="location.hash='${path}/'+this.value">${[...D.meta.seasons].reverse()
    .map((s) => `<option ${s == cur ? "selected" : ""}>${s}</option>`).join("")}</select></label>`;

/** Sortable table. cols: [{key, label, l (left-align), fmt(row) -> html, sort(row) -> value, first}] */
function table(rows, cols, { sortKey, desc = true, id = "t" + Math.random().toString(36).slice(2) } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "table-wrap";
  let key = sortKey, dir = desc ? -1 : 1;
  const draw = () => {
    const c = cols.find((c) => c.key === key);
    const val = c?.sort || ((r) => r[key]);
    const sorted = key ? [...rows].sort((a, b) => {
      const x = val(a), y = val(b);
      return (x == null) - (y == null) || (x < y ? -dir : x > y ? dir : 0);
    }) : rows;
    wrap.innerHTML = `<table id="${id}"><thead><tr>${cols.map((c) =>
      `<th class="${c.l ? "l" : ""}" ${c.key === key ? `aria-sort="${dir < 0 ? "descending" : "ascending"}"` : ""}>` +
      (c.nosort ? c.label : `<button data-k="${c.key}">${c.label}</button>`) + "</th>").join("")}</tr></thead>
      <tbody>${sorted.map((r) => `<tr>${cols.map((c) =>
        `<td class="${c.l ? "l" : ""} ${c.first ? "first" : ""} ${c.cls ? c.cls(r) : ""}">${c.fmt ? c.fmt(r) : esc(r[c.key])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    wrap.querySelectorAll("th button").forEach((b) => b.addEventListener("click", () => {
      if (key === b.dataset.k) dir = -dir; else { key = b.dataset.k; dir = -1; }
      draw();
      wrap.querySelector(`button[data-k="${key}"]`).focus();
    }));
  };
  draw();
  return wrap;
}

function mount(html) {
  app.innerHTML = html;
  return (sel) => app.querySelector(sel);
}

// ---------- pages ----------
function home() {
  const cur = D.meta.current_season;
  const done = new Set(D.awards.map((a) => a.season));
  const plates = [...D.awards].reverse().map((a, i) =>
    `<a class="plate" style="--i:${i}" href="#/season/${a.season}"><div class="yr">${a.season}</div>` +
    `<div class="who">${esc(name(a.champion))}</div><div class="tm">${esc(a.champion_team)}</div></a>`);
  if (!done.has(cur)) plates.unshift(`<a class="plate empty" href="#/season/${cur}"><div class="yr">${cur}</div><div class="who">In progress</div><div class="tm">Week ${D.seasons[cur]?.current_week ?? ""}</div></a>`);
  const $ = mount(`
    <h1>${esc(D.meta.league_name || "League history")}</h1>
    <p class="muted">${D.meta.seasons.length} seasons, ${D.meta.seasons[0]}–${D.meta.seasons.at(-1)}. Every champion, every game, every trade.</p>
    <section class="trophy" aria-label="Champions"><div class="trophy-base">${plates.join("")}</div></section>
    <h2>All-time standings</h2>
    <p class="muted">Regular season games only, except the playoff columns. Select a column to sort.</p>
    <div id="tbl"></div>`);
  $("#tbl").appendChild(table(D.alltime, [
    { key: "owner", label: "Owner", l: 1, first: 1, fmt: (r) => chip(r.owner), sort: (r) => name(r.owner).toLowerCase() },
    { key: "seasons", label: "Yrs" },
    { key: "w", label: "W-L-T", fmt: rec, sort: (r) => r.w },
    { key: "pct", label: "Win %", fmt: (r) => pct(r.pct) },
    { key: "pf", label: "PF", fmt: (r) => f1(r.pf) },
    { key: "pa", label: "PA", fmt: (r) => f1(r.pa) },
    { key: "ppg", label: "PF/g", fmt: (r) => f1(r.ppg) },
    { key: "papg", label: "PA/g", fmt: (r) => f1(r.papg) },
    { key: "po_apps", label: "Playoffs" },
    { key: "po_w", label: "PO W-L", fmt: (r) => `${r.po_w}-${r.po_l}` },
    { key: "titles", label: "Titles", fmt: (r) => r.titles || "–" },
    { key: "runner_ups", label: "2nd", fmt: (r) => r.runner_ups || "–" },
    { key: "lasts", label: "Last", fmt: (r) => r.lasts || "–" },
    { key: "avg_finish", label: "Avg finish", fmt: (r) => f1(r.avg_finish) },
    { key: "luck", label: "Luck", fmt: (r) => sgn(r.luck), cls: (r) => (r.luck > 0 ? "w" : r.luck < 0 ? "lo" : "") },
  ], { sortKey: "w" }));
}

function season(yr) {
  yr = +yr || D.meta.current_season;
  const s = D.seasons[yr];
  if (!s) return mount(`<p class="empty-state">No data for ${esc(yr)}. Pick another season.</p>${seasonOpts(yr, "#/season")}`);
  const a = s.awards;
  const weeks = {};
  for (const g of s.games) (weeks[g.week] ||= []).push(g);
  const trades = D.transactions.trades.filter((t) => t.season === yr);
  const $ = mount(`
    <div class="row" style="justify-content:space-between"><h1>${yr} season</h1>${seasonOpts(yr, "#/season")}</div>
    ${a ? `<ul class="stats">
      <li><b>${esc(name(a.champion))}</b><span>Champion</span></li>
      ${a.runner_up ? `<li><b>${esc(name(a.runner_up))}</b><span>Runner-up</span></li>` : ""}
      <li><b>${esc(name(a.top_pf))}</b><span>Most points (${f1(a.top_pf_pts)})</span></li>
      <li><b>${esc(name(a.last))}</b><span>Last place</span></li></ul>`
      : `<p class="muted">In progress: week ${s.current_week ?? "?"} of ${s.reg_weeks} regular-season weeks.</p>`}
    <h2>Standings</h2><div id="st"></div>
    <p class="muted">All-play is the record a team would have had playing everyone every week. Luck is actual wins minus all-play expected wins.</p>
    <h2>Results by week</h2>
    <div class="controls"><a href="#/drafts/${yr}">${yr} draft</a> <span class="muted">|</span> <a href="#/trades/${yr}">${yr} trades (${trades.length})</a></div>
    <div id="wk"></div>`);
  $("#st").appendChild(table(s.standings, [
    { key: "rank", label: s.complete ? "Finish" : "#", fmt: (r) => (s.complete ? ord(r.rank) : s.standings.indexOf(r) + 1), sort: (r) => r.rank },
    { key: "team", label: "Team", l: 1, fmt: (r) => `${esc(r.team)}<div>${chip(r.owner, { cups: false })}</div>` },
    { key: "w", label: "W-L-T", fmt: rec, sort: (r) => r.pct },
    { key: "pf", label: "PF", fmt: (r) => f1(r.pf) },
    { key: "pa", label: "PA", fmt: (r) => f1(r.pa) },
    { key: "seed", label: "Seed", fmt: (r) => r.seed ?? "–" },
    { key: "all_play", label: "All-play", fmt: (r) => `${r.all_play[0]}-${r.all_play[1]}`, sort: (r) => r.exp_w },
    { key: "luck", label: "Luck", fmt: (r) => sgn(r.luck), cls: (r) => (r.luck > 0 ? "w" : r.luck < 0 ? "lo" : "") },
  ], { sortKey: "rank", desc: false }));
  $("#wk").innerHTML = Object.entries(weeks).sort((a, b) => b[0] - a[0]).map(([w, gs]) => `
    <h3>Week ${w} ${bracketTag(gs.find((g) => g.bracket !== "REG")?.bracket)}</h3>
    <div class="table-wrap"><table><tbody>${gs.map((g) => `<tr>
      <td class="l">${chip(g.owner, { cups: false })} <div class="muted">${esc(g.team)}</div></td>
      <td class="w">${f2(g.pf)}</td><td>${f2(g.pa)}</td>
      <td class="l">${chip(g.opp, { cups: false })} <div class="muted">${esc(g.opp_team)}</div></td>
      <td>${g.bracket === "CONSOLATION" ? bracketTag(g.bracket) : ""}</td></tr>`).join("")}</tbody></table></div>`).join("")
    || '<p class="empty-state">No games played yet.</p>';
}

function owners() {
  mount(`<h1>Owners</h1><div class="rec-grid">${D.alltime.map((a) => `
    <div class="panel">${chip(a.owner)}
      <ul class="stats"><li><b>${rec(a)}</b><span>${a.seasons} seasons</span></li>
      <li><b>${a.titles}</b><span>Titles</span></li><li><b>${f1(a.ppg)}</b><span>Points per game</span></li></ul></div>`).join("")}</div>`);
}

function owner(id) {
  const a = D.alltime.find((x) => x.owner === id);
  if (!a) return mount('<p class="empty-state">That owner isn\'t in the league history. <a href="#/owners">See all owners</a>.</p>');
  const vs = Object.entries(D.h2h.matrix[id] || {}).map(([opp, c]) => ({ opp, ...c, pct: (c.w + c.t / 2) / Math.max(1, c.w + c.l + c.t) }));
  const trades = D.transactions.trades.filter((t) => t.sides.some((s) => s.owner === id));
  const champs = D.awards.filter((x) => x.champion === id).map((x) => x.season);
  const bw = a.best_week, ww = a.worst_week;
  const $ = mount(`
    <div class="row"><span class="mono lg" aria-hidden="true">${esc(initials(name(id)))}</span><h1 style="margin:0">${esc(name(id))}</h1></div>
    <ul class="stats">
      <li><b>${rec(a)}</b><span>Regular season (${pct(a.pct)})</span></li>
      <li><b>${a.po_w}-${a.po_l}</b><span>Playoffs, ${a.po_apps} trips</span></li>
      <li><b>${a.titles}</b><span>${champs.length ? "Titles: " + champs.join(", ") : "Titles"}</span></li>
      <li><b>${f1(a.ppg)}</b><span>Points per game</span></li>
      <li><b>${sgn(a.luck)}</b><span>Career luck (wins)</span></li>
    </ul>
    <div class="split">
      <section><h2>Points per game by season</h2><div class="panel" id="ch"></div></section>
      <section><h2>Best and worst weeks</h2><div class="panel">
        ${bw ? `<p><b class="w">${f2(bw.pf)}</b> in ${bw.season} week ${bw.week} vs ${esc(name(bw.opp))} ${bracketTag(bw.bracket)}</p>` : ""}
        ${ww ? `<p><b class="lo">${f2(ww.pf)}</b> in ${ww.season} week ${ww.week} vs ${esc(name(ww.opp))} ${bracketTag(ww.bracket)}</p>` : ""}
      </div></section>
    </div>
    <h2>Season by season</h2><div id="ss"></div>
    <h2>Against each owner</h2><div id="vs"></div>
    <h2>Trades (${trades.length})</h2><div id="tr"></div>`);
  const bs = [...a.by_season].sort((x, y) => x.season - y.season);
  lineChart($("#ch"), [
    { name: "Scored", points: bs.map((s) => ({ x: s.season, y: s.ppg })) },
    { name: "Allowed", points: bs.map((s) => ({ x: s.season, y: s.pa / Math.max(1, s.w + s.l + s.t) })) },
  ]);
  $("#ss").appendChild(table(bs, [
    { key: "season", label: "Season", l: 1, fmt: (r) => `<a href="#/season/${r.season}">${r.season}</a>` },
    { key: "team", label: "Team", l: 1 },
    { key: "w", label: "W-L-T", fmt: rec },
    { key: "pf", label: "PF", fmt: (r) => f1(r.pf) },
    { key: "pa", label: "PA", fmt: (r) => f1(r.pa) },
    { key: "rank", label: "Finish", fmt: (r) => (r.rank === 1 ? "🏆 1st" : ord(r.rank)) },
    { key: "luck", label: "Luck", fmt: (r) => sgn(r.luck) },
  ], { sortKey: "season" }));
  $("#vs").appendChild(table(vs, [
    { key: "opp", label: "Opponent", l: 1, first: 1, fmt: (r) => chip(r.opp, { cups: false }), sort: (r) => name(r.opp) },
    { key: "pct", label: "Record", fmt: rec, sort: (r) => r.pct },
    { key: "po_w", label: "Playoffs", fmt: (r) => (r.po_w + r.po_l ? `${r.po_w}-${r.po_l}` : "–") },
    { key: "pf", label: "PF", fmt: (r) => f1(r.pf) },
    { key: "pa", label: "PA", fmt: (r) => f1(r.pa) },
    { key: "x", label: "", nosort: 1, fmt: (r) => `<a href="#/h2h/${[id, r.opp].sort().join("|")}">Games</a>` },
  ], { sortKey: "pct" }));
  $("#tr").innerHTML = trades.map(tradeCard).join("") || '<p class="muted">No trades.</p>';
}

function h2h(pair) {
  const ids = D.alltime.map((a) => a.owner);
  const M = D.h2h.matrix;
  const cell = (a, b) => {
    if (a === b) return '<td class="self" aria-label="Same owner"></td>';
    const c = M[a]?.[b];
    if (!c || !(c.w + c.l + c.t + c.po_w + c.po_l)) return '<td class="muted">–</td>';
    const share = (c.w + c.po_w + c.t / 2) / (c.w + c.l + c.t + c.po_w + c.po_l);
    const key = [a, b].sort().join("|");
    return `<td class="cell" tabindex="0" data-pair="${key}" style="background:${divergingFill(share)}"
      title="${esc(name(a))} vs ${esc(name(b))}: ${rec(c)} regular season, ${c.po_w}-${c.po_l} playoffs">${rec(c)}${c.po_w + c.po_l ? `<div class="muted" style="font-weight:400;font-size:.8em">${c.po_w}-${c.po_l} PO</div>` : ""}</td>`;
  };
  const $ = mount(`
    <h1>Head-to-head</h1>
    <p class="muted">Each row's record against each column. Regular season on top, playoffs underneath. Select a cell to see every game.</p>
    <div class="legend"><span><i class="sw" style="background:${divergingFill(1)}"></i>Row owner wins more</span>
      <span><i class="sw" style="background:${divergingFill(0.5)}"></i>Even</span>
      <span><i class="sw" style="background:${divergingFill(0)}"></i>Row owner loses more</span></div>
    <div class="table-wrap h2h"><table><thead><tr><th class="l">vs</th>${ids.map((b) => `<th class="rot"><span>${esc(name(b))}</span></th>`).join("")}</tr></thead>
    <tbody>${ids.map((a) => `<tr><td class="l first">${chip(a, { cups: false })}</td>${ids.map((b) => cell(a, b)).join("")}</tr>`).join("")}</tbody></table></div>
    <section id="meet"></section>`);
  const show = (key) => {
    const [a, b] = key.split("|");
    const games = (D.h2h.meetings[key] || []).slice().sort((x, y) => y.season - x.season || y.week - x.week);
    const c = M[a]?.[b] || { w: 0, l: 0, t: 0 };
    $("#meet").innerHTML = `<h2>${esc(name(a))} vs ${esc(name(b))}</h2><p>${esc(name(a))} leads ${rec(c)}${c.po_w + c.po_l ? `, ${c.po_w}-${c.po_l} in the playoffs` : ""}.</p>
      <div class="table-wrap"><table><thead><tr><th class="l">Season</th><th>Week</th><th class="l">${esc(name(a))}</th><th></th><th></th><th class="l">${esc(name(b))}</th></tr></thead>
      <tbody>${games.map((g) => `<tr><td class="l">${g.season}</td><td>${g.week} ${bracketTag(g.bracket)}</td><td class="l">${esc(g.team)}</td>
        <td class="${g.result === "W" ? "w" : ""}">${f2(g.pf)}</td><td class="${g.result === "L" ? "w" : ""}">${f2(g.pa)}</td><td class="l">${esc(g.opp_team)}</td></tr>`).join("")}</tbody></table></div>`;
    history.replaceState(null, "", `#/h2h/${key}`);
  };
  app.querySelectorAll("td.cell").forEach((td) => {
    td.addEventListener("click", () => { show(td.dataset.pair); $("#meet").scrollIntoView({ behavior: "smooth" }); });
    td.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); td.click(); } });
  });
  if (pair) show(decodeURIComponent(pair));
}

function records() {
  const R = D.records;
  const gameLi = (g, big, ctx) => `<li><span>${chip(g.owner, { cups: false })}<span class="ctx">${ctx(g)}</span></span><span class="big">${big}</span></li>`;
  const gctx = (g) => `${g.season} wk ${g.week} vs ${esc(name(g.opp))}${g.bracket === "WINNERS" ? ", playoffs" : ""}`;
  const sctx = (r) => `${r.season}, ${rec(r)}`;
  const panel = (title, items, fn) => `<div class="panel rec"><h3>${title}</h3><ol>${items.map(fn).join("")}</ol></div>`;
  const streak = (s) => `<li><span>${chip(s.owner, { cups: false })}<span class="ctx">${s.from[0]} wk ${s.from[1]} to ${s.to[0]} wk ${s.to[1]}${s.active ? ", still going" : ""}</span></span><span class="big">${s.len}</span></li>`;
  const $ = mount(`
    <h1>Record book</h1>
    <div class="rec-grid">
      ${panel("Highest score", R.high_score, (g) => gameLi(g, f2(g.pf), gctx))}
      ${panel("Lowest score", R.low_score, (g) => gameLi(g, f2(g.pf), gctx))}
      ${panel("Biggest blowout", R.blowouts, (g) => gameLi(g, "+" + f2(g.margin), (x) => `${gctx(x)}, ${f1(x.pf)}–${f1(x.pa)}`))}
      ${panel("Closest win", R.closest, (g) => gameLi(g, "+" + f2(g.margin), (x) => `${gctx(x)}, ${f1(x.pf)}–${f1(x.pa)}`))}
      ${panel("Highest combined score", R.high_combined, (g) => gameLi(g, f2(g.total), (x) => `${gctx(x)}, ${f1(x.pf)}–${f1(x.pa)}`))}
      ${panel("Best season, points per game", R.best_season_ppg, (r) => gameLi(r, f1(r.ppg), sctx))}
      ${panel("Worst season, points per game", R.worst_season_ppg, (r) => gameLi(r, f1(r.ppg), sctx))}
      ${panel("Best record", R.best_record, (r) => gameLi(r, rec(r), (x) => `${x.season}, ${f1(x.pf)} PF`))}
      ${panel("Worst record", R.worst_record, (r) => gameLi(r, rec(r), (x) => `${x.season}, ${f1(x.pf)} PF`))}
      ${panel("Longest winning streak", R.streaks.W, streak)}
      ${panel("Longest losing streak", R.streaks.L, streak)}
      ${panel("Luckiest season", R.luckiest, (r) => gameLi(r, sgn(r.luck), sctx))}
      ${panel("Unluckiest season", R.unluckiest, (r) => gameLi(r, sgn(r.luck), sctx))}
    </div>
    <h2>Career luck</h2>
    <p class="muted">Wins above or below what each owner's weekly scores would have earned against the whole league. Right of the line means the schedule helped.</p>
    <div class="panel" id="luck"></div>
    <h2>Season awards</h2><div id="aw"></div>`);
  const luck = [...D.alltime].sort((a, b) => b.luck - a.luck);
  divergingBars($("#luck"), luck.map((a) => ({
    label: name(a.owner), value: a.luck,
    html: `<b>${esc(name(a.owner))}</b><div>${rec(a)} actual, ${f1(a.exp_w)} expected wins</div>`,
  })));
  $("#aw").appendChild(table([...D.awards].reverse(), [
    { key: "season", label: "Season", l: 1, fmt: (r) => `<a href="#/season/${r.season}">${r.season}</a>` },
    { key: "champion", label: "Champion", l: 1, fmt: (r) => chip(r.champion, { cups: false }), sort: (r) => name(r.champion) },
    { key: "runner_up", label: "Runner-up", l: 1, fmt: (r) => (r.runner_up ? chip(r.runner_up, { cups: false }) : "–"), sort: (r) => name(r.runner_up) },
    { key: "top_pf", label: "Most points", l: 1, fmt: (r) => `${chip(r.top_pf, { cups: false })} <span class="muted">${f1(r.top_pf_pts)}</span>`, sort: (r) => r.top_pf_pts },
    { key: "last", label: "Last place", l: 1, fmt: (r) => chip(r.last, { cups: false }), sort: (r) => name(r.last) },
  ], { sortKey: "season" }));
}

function tradeCard(t) {
  const pl = (p) => `<li><span class="pos">${esc(p.pos)}</span>${esc(p.name)}${p.season_pts != null ? ` <span class="muted">${f1(p.season_pts)} pts</span>` : ""}</li>`;
  return `<article class="trade"><header>${t.date ? esc(new Date(t.date + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })) + ", " : t.week != null ? `Week ${t.week}, ` : ""}<a href="#/season/${t.season}">${t.season} season</a></header><div class="sides">${t.sides.map((s) =>
    `<div>${chip(s.owner, { cups: false })} <span class="muted">received</span><ul>${s.received.map(pl).join("") || "<li class=muted>Nothing</li>"}</ul></div>`).join("")}</div></article>`;
}

function trades(yr) {
  const $ = mount(`<h1>Trades</h1>
    <div class="controls">
      <select id="fs" aria-label="Season"><option value="">All seasons</option>${[...D.meta.seasons].reverse().map((s) => `<option ${s == yr ? "selected" : ""}>${s}</option>`).join("")}</select>
      <select id="fo" aria-label="Owner"><option value="">All owners</option>${D.meta.owners.map((o) => `<option value="${o.id}">${esc(o.name)}</option>`).join("")}</select>
      <input id="fp" type="search" placeholder="Find a player" aria-label="Find a player">
      <span id="cnt" class="muted"></span>
    </div><div id="list"></div>`);
  const draw = () => {
    const s = +$("#fs").value || null, o = $("#fo").value, q = $("#fp").value.trim().toLowerCase();
    const list = D.transactions.trades.filter((t) => (!s || t.season === s) && (!o || t.sides.some((x) => x.owner === o)) &&
      (!q || t.sides.some((x) => x.received.some((p) => p.name.toLowerCase().includes(q)))));
    $("#cnt").textContent = `${list.length} trade${list.length === 1 ? "" : "s"}`;
    $("#list").innerHTML = list.map(tradeCard).join("") || '<p class="empty-state">No trades match. Clear a filter to see more.</p>';
  };
  ["#fs", "#fo"].forEach((k) => $(k).addEventListener("change", draw));
  $("#fp").addEventListener("input", draw);
  draw();
}

function moves(yr) {
  yr = +yr || D.meta.current_season;
  const sum = D.transactions.summary.filter((r) => r.season === yr);
  const mv = D.transactions.moves.filter((m) => m.season === yr && m.type === "ADD");
  const counts = {};
  for (const m of mv) counts[m.player.name] = (counts[m.player.name] || 0) + 1;
  const hot = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const $ = mount(`<div class="row" style="justify-content:space-between"><h1>Waivers and free agents</h1>${seasonOpts(yr, "#/moves")}</div>
    <h2>Activity by owner</h2><div id="sum"></div>
    <div class="split"><section><h2>Most added players</h2><div class="panel rec"><ol>${hot.map(([n, c]) => `<li><span>${esc(n)}</span><span class="big">${c}</span></li>`).join("") || "<p class=muted>No pickups recorded.</p>"}</ol></div></section>
    <section><h2>Biggest waiver bids</h2><div class="panel rec"><ol>${mv.filter((m) => m.bid).sort((a, b) => b.bid - a.bid).slice(0, 10).map((m) =>
      `<li><span>${esc(m.player.name)}<span class="ctx">${esc(name(m.owner))}, ${m.date ?? ""}</span></span><span class="big">$${m.bid}</span></li>`).join("") || "<p class=muted>No bids recorded.</p>"}</ol></div></section></div>
    <h2>Every pickup</h2><div id="all"></div>`);
  $("#sum").appendChild(table(sum, [
    { key: "owner", label: "Owner", l: 1, first: 1, fmt: (r) => chip(r.owner, { cups: false }), sort: (r) => name(r.owner) },
    { key: "adds", label: "Adds" }, { key: "waivers", label: "Waiver claims" }, { key: "fa", label: "Free agents" },
    { key: "drops", label: "Drops" }, { key: "trades", label: "Trades" }, { key: "faab", label: "FAAB spent", fmt: (r) => (r.faab ? "$" + r.faab : "–") },
  ], { sortKey: "adds" }));
  $("#all").appendChild(table(mv.slice().reverse(), [
    { key: "date", label: "Date", l: 1 },
    { key: "owner", label: "Owner", l: 1, fmt: (r) => chip(r.owner, { cups: false }), sort: (r) => name(r.owner) },
    { key: "player", label: "Player", l: 1, fmt: (r) => `<span class="pos">${esc(r.player.pos)}</span>${esc(r.player.name)}`, sort: (r) => r.player.name },
    { key: "kind", label: "How", l: 1, fmt: (r) => (r.kind === "WAIVER" ? "Waivers" : "Free agent") },
    { key: "bid", label: "Bid", fmt: (r) => (r.bid ? "$" + r.bid : "–") },
    { key: "pts", label: "Season pts", fmt: (r) => f1(r.player.season_pts), sort: (r) => r.player.season_pts },
  ], {}));
}

function drafts(yr) {
  yr = +yr || Math.max(...Object.keys(D.drafts).map(Number));
  const d = D.drafts[yr];
  if (!d) return mount(`<div class="row" style="justify-content:space-between"><h1>Drafts</h1>${seasonOpts(yr, "#/drafts")}</div><p class="empty-state">ESPN has no draft recorded for ${yr}.</p>`);
  const steal = new Set(d.steals.map((p) => p.overall)), bust = new Set(d.busts.map((p) => p.overall));
  const rounds = {};
  const order = [];
  for (const p of d.picks) {
    (rounds[p.round] ||= []).push(p);
    if (p.round === 1) order.push(p.owner);
  }
  const pickLi = (p) => `<li><span>${esc(p.player)} <span class="pos">${esc(p.pos)}</span><span class="ctx">${esc(name(p.owner))}, round ${p.round} pick ${p.pick}: drafted ${p.pos}${p.pos_drafted}, finished ${p.pos}${p.pos_finish}</span></span><span class="big">${p.value > 0 ? "+" : ""}${p.value}</span></li>`;
  const $ = mount(`<div class="row" style="justify-content:space-between"><h1>${yr} draft</h1>${seasonOpts(yr, "#/drafts")}</div>
    <p class="muted">Value compares where a player was taken at his position with where he finished in season points. Kickers and defenses are left out.</p>
    <div class="split"><section><h2>Best picks</h2><div class="panel rec"><ol>${d.steals.map(pickLi).join("") || "<p class=muted>Season points aren't available for this year.</p>"}</ol></div></section>
    <section><h2>Worst early picks</h2><div class="panel rec"><ol>${d.busts.map(pickLi).join("") || "<p class=muted>Season points aren't available for this year.</p>"}</ol></div></section></div>
    <h2>Draft board</h2>
    <div class="legend"><span><i class="sw" style="background:color-mix(in srgb, var(--pos) 30%, transparent)"></i>Best picks</span><span><i class="sw" style="background:color-mix(in srgb, var(--neg) 30%, transparent)"></i>Worst early picks</span></div>
    <div class="table-wrap draft-grid"><table><thead><tr><th class="l">Rd</th>${order.map((o) => `<th class="l">${esc(name(o))}</th>`).join("")}</tr></thead><tbody>
    ${Object.entries(rounds).map(([r, ps]) => {
      const byOwner = Object.fromEntries(ps.map((p) => [p.owner, p]));
      return `<tr><td class="l first">${r}</td>${order.map((o) => {
        const p = byOwner[o];
        return p ? `<td class="l ${steal.has(p.overall) ? "steal" : bust.has(p.overall) ? "bust" : ""}" title="Pick ${p.overall}${p.pts != null ? ", " + f1(p.pts) + " pts" : ""}"><span class="pos">${esc(p.pos)}</span>${esc(p.player)}${p.keeper ? ' <span class="tag">Keeper</span>' : ""}${p.bid ? ` <span class="muted">$${p.bid}</span>` : ""}</td>` : "<td></td>";
      }).join("")}</tr>`;
    }).join("")}</tbody></table></div>`);
}

// ---------- router ----------
const ROUTES = { "": home, season, owners, owner, h2h, records, trades, moves, drafts };
function route() {
  const [, page = "", arg] = location.hash.split("/");
  (ROUTES[page] || home)(arg);
  const base = "#/" + (page === "owner" ? "owners" : page);
  document.querySelectorAll(".nav a").forEach((a) => a.toggleAttribute("aria-current", a.getAttribute("href") === (base === "#/" ? "#/" : base)));
  document.querySelectorAll(".nav a[aria-current]").forEach((a) => a.setAttribute("aria-current", "page"));
  document.title = `${D.meta.league_name || "League"} history`;
  if (!location.hash.startsWith("#/h2h/")) window.scrollTo(0, 0);
}

async function init() {
  try {
    const res = await Promise.all(FILES.map((f) => fetch(`data/${f}.json`, { cache: "no-cache" }).then((r) => {
      if (!r.ok) throw new Error(`data/${f}.json: ${r.status}`);
      return r.json();
    })));
    FILES.forEach((f, i) => (D[f] = res[i]));
  } catch (e) {
    app.innerHTML = `<div class="empty-state"><h2>League data isn't built yet</h2><p>Run <code>python -m ingest.build</code> to download it from ESPN, then reload this page.</p><p class="muted">${esc(e.message)}</p></div>`;
    return;
  }
  OWN = Object.fromEntries(D.meta.owners.map((o) => [o.id, o]));
  document.getElementById("brand").textContent = D.meta.league_name || "League History";
  document.getElementById("foot").textContent = `Data from ESPN, updated ${new Date(D.meta.generated).toLocaleString()}.`;
  addEventListener("hashchange", route);
  route();
}
init();
