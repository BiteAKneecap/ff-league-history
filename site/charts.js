// Small hand-rolled SVG charts. Colors come from CSS custom properties.
const NS = "http://www.w3.org/2000/svg";
const SERIES = {
  light: ["#257de0", "#f47230"],
  dark: ["#338ced", "#e76624"],
};
const dark = () => matchMedia("(prefers-color-scheme: dark)").matches;
export const seriesColor = (i) => (dark() ? SERIES.dark : SERIES.light)[i];

function el(tag, attrs = {}, parent) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
}

function niceTicks(lo, hi, count = 4) {
  const span = hi - lo || 1;
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) ticks.push(+v.toFixed(6));
  return ticks;
}

function tooltip(container) {
  const t = document.createElement("div");
  t.className = "tip";
  t.hidden = true;
  container.appendChild(t);
  return {
    show(html, x, y) { t.innerHTML = html; t.style.left = `${x}px`; t.style.top = `${y}px`; t.hidden = false; },
    hide() { t.hidden = true; },
  };
}

/**
 * Line chart: series = [{name, points:[{x, y, label}]}], shared x values.
 * Direct labels at line ends + legend above; crosshair tooltip.
 */
export function lineChart(container, series, { yLabel = "", fmt = (v) => v.toFixed(1) } = {}) {
  container.classList.add("chart");
  const W = 640, H = 260, m = { t: 12, r: 44, b: 28, l: 44 };
  const xs = [...new Set(series.flatMap((s) => s.points.map((p) => p.x)))].sort((a, b) => a - b);
  const ys = series.flatMap((s) => s.points.map((p) => p.y));
  if (!xs.length) { container.innerHTML = '<p class="empty-state">No games yet.</p>'; return; }
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = (hi - lo) * 0.12 || 10;
  const ticks = niceTicks(lo - pad, hi + pad);
  lo = Math.min(lo - pad, ticks[0]); hi = Math.max(hi + pad, ticks.at(-1));
  const X = (x) => m.l + (xs.length === 1 ? (W - m.l - m.r) / 2 : ((xs.indexOf(x)) / (xs.length - 1)) * (W - m.l - m.r));
  const Y = (y) => m.t + (1 - (y - lo) / (hi - lo)) * (H - m.t - m.b);

  const legend = document.createElement("div");
  legend.className = "legend";
  legend.innerHTML = series.map((s, i) => `<span><i class="sw" style="background:${seriesColor(i)}"></i>${s.name}</span>`).join("");
  container.appendChild(legend);

  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${series.map((s) => s.name).join(" and ")} by season` }, container);
  for (const t of ticks) {
    if (t < lo || t > hi) continue;
    el("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: "gridline" }, svg);
    el("text", { x: m.l - 6, y: Y(t) + 4, "text-anchor": "end" }, svg).textContent = t;
  }
  el("line", { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, class: "baseline" }, svg);
  const step = Math.ceil(xs.length / 10);
  xs.forEach((x, i) => {
    if (i % step && i !== xs.length - 1) return;
    el("text", { x: X(x), y: H - m.b + 18, "text-anchor": "middle" }, svg).textContent = `'${String(x).slice(-2)}`;
  });
  if (yLabel) el("text", { x: m.l, y: m.t - 2 }, svg).textContent = "";

  const ends = [];
  series.forEach((s, i) => {
    const c = seriesColor(i);
    const d = s.points.map((p, j) => `${j ? "L" : "M"}${X(p.x)},${Y(p.y)}`).join("");
    el("path", { d, fill: "none", stroke: c, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    for (const p of s.points) el("circle", { cx: X(p.x), cy: Y(p.y), r: 4, fill: c, stroke: "var(--surface)", "stroke-width": 2 }, svg);
    const last = s.points.at(-1);
    if (last) ends.push({ y: Y(last.y), x: X(last.x), text: s.name, c });
  });
  // direct end labels, nudged apart
  ends.sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 14) ends[i].y = ends[i - 1].y + 14;
  for (const e of ends) el("text", { x: e.x + 8, y: e.y + 4, class: "lbl" }, svg).textContent = e.text;

  const cross = el("line", { y1: m.t, y2: H - m.b, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" }, svg);
  const tip = tooltip(container);
  const hit = el("rect", { x: m.l - 10, y: 0, width: W - m.l - m.r + 20, height: H, fill: "transparent" }, svg);
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    let best = xs[0];
    for (const x of xs) if (Math.abs(X(x) - px) < Math.abs(X(best) - px)) best = x;
    cross.setAttribute("x1", X(best)); cross.setAttribute("x2", X(best)); cross.setAttribute("visibility", "visible");
    const rows = series.map((s, i) => {
      const p = s.points.find((q) => q.x === best);
      return p ? `<div><i class="sw" style="background:${seriesColor(i)}"></i>${s.name}: <b>${fmt(p.y)}</b></div>` : "";
    }).join("");
    const cr = container.getBoundingClientRect();
    tip.show(`<b>${best}</b>${rows}`, (X(best) / W) * r.width + (r.left - cr.left), (m.t / H) * r.height + (r.top - cr.top) + 30);
  };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerleave", () => { tip.hide(); cross.setAttribute("visibility", "hidden"); });
}

/** Horizontal diverging bars around zero: items = [{label, value, html}] */
export function divergingBars(container, items, { fmt = (v) => (v > 0 ? "+" : "") + v.toFixed(1) } = {}) {
  container.classList.add("chart");
  const rowH = 26, W = 640, labelW = 150, m = { t: 6, r: 48, b: 6 };
  const H = m.t + m.b + rowH * items.length;
  const max = Math.max(1, ...items.map((d) => Math.abs(d.value)));
  const x0 = labelW + (W - labelW - m.r) / 2;
  // leave room on each arm for the value label so the longest bar never runs into the names
  const sx = (v) => (v / max) * ((W - labelW - m.r) / 2 - 44);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Luck by owner" }, container);
  const tip = tooltip(container);
  items.forEach((d, i) => {
    const y = m.t + i * rowH;
    el("text", { x: labelW - 8, y: y + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, svg).textContent = d.label;
    const w = Math.abs(sx(d.value));
    const color = d.value >= 0 ? "var(--pos)" : "var(--neg)";
    // 4px rounded data end, square at the zero line
    const h = 14, by = y + (rowH - h) / 2, r = Math.min(4, w);
    const path = d.value >= 0
      ? `M${x0},${by} h${w - r} q${r},0 ${r},${r} v${h - 2 * r} q0,${r} ${-r},${r} h${-(w - r)} z`
      : `M${x0},${by} h${-(w - r)} q${-r},0 ${-r},${r} v${h - 2 * r} q0,${r} ${r},${r} h${w - r} z`;
    if (w > 0.5) el("path", { d: path, fill: color }, svg);
    el("text", { x: d.value >= 0 ? x0 + w + 6 : x0 - w - 6, y: y + rowH / 2 + 4, "text-anchor": d.value >= 0 ? "start" : "end" }, svg)
      .textContent = fmt(d.value);
    const hit = el("rect", { x: 0, y, width: W, height: rowH, fill: "transparent" }, svg);
    hit.addEventListener("pointermove", () => {
      const r = svg.getBoundingClientRect(), cr = container.getBoundingClientRect();
      tip.show(d.html || `${d.label}: ${fmt(d.value)}`, ((x0 + sx(d.value)) / W) * r.width + (r.left - cr.left),
        (y / H) * r.height + (r.top - cr.top));
    });
    hit.addEventListener("pointerleave", () => tip.hide());
  });
  el("line", { x1: x0, x2: x0, y1: 0, y2: H, class: "baseline" }, svg);
}

/** Background for a head-to-head cell by win share (0..1), gray at .5. */
export function divergingFill(share) {
  if (share == null) return "";
  const d = Math.abs(share - 0.5) * 2; // 0..1
  const pole = share >= 0.5 ? "var(--pos)" : "var(--neg)";
  return `color-mix(in srgb, ${pole} ${Math.round(12 + d * 48)}%, var(--mid))`;
}
