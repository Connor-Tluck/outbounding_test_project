// Engagement analytics: KPI tiles, pipeline, outcomes, calls per day, follow-ups, activity, by state.

const SVGNS = "http://www.w3.org/2000/svg";
const CONNECTED = "#338ced";      // series 1 (blue), validated on the dark surface
const NOT_CONNECTED = "#4b5563";  // neutral "rest of the total"; always labeled in the legend
const BAR = "#338ced";            // single-series bars

const an = { days: 30, state: "", data: null };

function svg(tag, attrs = {}, ...children) {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  for (const c of children) if (c) n.append(c);
  return n;
}

// ---------- tooltip ----------
function showTip(evt, lines) {
  const t = $("tooltip");
  t.replaceChildren(...lines.map(([label, value, color]) => el("div", { className: "tip-row" },
    color ? el("span", { className: "tip-swatch", style: { background: color } }) : null,
    el("span", { className: "tip-label", textContent: label }),
    value != null ? el("span", { className: "tip-value", textContent: value }) : null)));
  t.hidden = false;
  const pad = 14, w = t.offsetWidth, h = t.offsetHeight;
  let x = evt.clientX + pad, y = evt.clientY - h - pad;
  if (x + w > innerWidth - 8) x = evt.clientX - w - pad;
  if (y < 8) y = evt.clientY + pad;
  t.style.left = `${x}px`;
  t.style.top = `${y}px`;
}
function hideTip() { $("tooltip").hidden = true; }

// ---------- KPI tiles ----------
function delta(now, prev) {
  if (!prev && !now) return null;
  if (!prev) return { text: "new this period", cls: "" };
  const pct = Math.round(((now - prev) / prev) * 100);
  return { text: `${pct >= 0 ? "▲" : "▼"} ${Math.abs(pct)}% vs prior ${an.days}d`, cls: pct >= 0 ? "up" : "down" };
}

function renderKpis(k) {
  const tiles = [
    ["Total leads", fmtNum(k.total), `${fmtNum(k.with_phone)} with a phone number`],
    ["Worked", fmtNum(k.worked), `${k.worked_pct}% of all leads`],
    ["Interested", fmtNum(k.interested), k.worked ? `${Math.round((100 * k.interested) / k.worked)}% of worked leads` : "none worked yet"],
    ["Calls", fmtNum(k.calls), delta(k.calls, k.calls_prev)],
    ["Connect rate", k.connect_rate == null ? "–" : `${k.connect_rate}%`, `${fmtNum(k.connects)} conversations`],
    ["Follow-ups due", fmtNum(k.follow_ups_due), k.follow_ups_due ? el("a", { href: "/leads?follow_up=due", textContent: "Work them →" }) : "all caught up"],
  ];
  $("kpis").replaceChildren(...tiles.map(([label, value, sub]) => {
    const subNode = sub && typeof sub === "object" && "text" in sub
      ? el("span", { className: `delta ${sub.cls}`, textContent: sub.text }) : sub;
    return el("div", { className: "kpi" },
      el("div", { className: "kpi-label", textContent: label }),
      el("div", { className: "kpi-value", textContent: value }),
      el("div", { className: "kpi-sub muted small" }, subNode || ""));
  }));
}

// ---------- horizontal bars (pipeline, outcomes) ----------
function hbars(container, rows, { colorOf, labelOf, total, onClick, capitalize = false }) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  container.replaceChildren(...rows.map((r) => {
    const pct = total ? Math.round((100 * r.count) / total) : 0;
    const fill = el("div", { className: "hbar-fill" + (r.count ? " nonzero" : ""), style: { width: `${(100 * r.count) / max}%`, background: colorOf(r) } });
    const row = el("div", { className: "hbar" + (onClick ? " clickable" : "") },
      el("div", { className: "hbar-label" + (capitalize ? " capitalize" : "") },
        el("span", { className: "dot", style: { "--c": colorOf(r) } }), labelOf(r)),
      el("div", { className: "hbar-track" }, fill),
      el("div", { className: "hbar-value", textContent: `${fmtNum(r.count)}` },
        el("span", { className: "muted small", textContent: total ? ` ${pct}%` : "" })));
    row.querySelector(".dot").style.setProperty("--c", colorOf(r));
    row.onmousemove = (e) => showTip(e, [[labelOf(r), `${fmtNum(r.count)} (${pct}%)`, colorOf(r)]]);
    row.onmouseleave = hideTip;
    if (onClick) row.onclick = () => onClick(r);
    return row;
  }));
}

// ---------- calls per day: stacked columns ----------
function renderCallsChart(days) {
  const box = $("calls-chart");
  const W = Math.max(320, box.clientWidth), H = 220;
  const m = { t: 12, r: 8, b: 28, l: 36 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const max = Math.max(4, ...days.map((d) => d.calls));
  const nice = niceMax(max);
  const y = (v) => m.t + ih - (v / nice) * ih;
  const step = iw / days.length;
  const bw = Math.max(2, step - 2);  // 2px surface gap between adjacent columns

  const root = svg("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `Calls per day over the last ${days.length} days` });
  // recessive grid + y labels
  for (let i = 0; i <= 4; i++) {
    const v = (nice / 4) * i, yy = y(v);
    root.append(svg("line", { x1: m.l, x2: W - m.r, y1: yy, y2: yy, class: "grid" }));
    root.append(svg("text", { x: m.l - 6, y: yy + 4, class: "axis", "text-anchor": "end" }, document.createTextNode(fmtNum(v))));
  }
  const labelEvery = Math.ceil(days.length / 8);
  days.forEach((d, i) => {
    const x = m.l + i * step + 1;
    const connectsH = ih * (d.connects / nice);
    const otherH = ih * ((d.calls - d.connects) / nice);
    const g = svg("g", {});
    // Connected sits on the baseline; the remainder stacks above it with a 2px surface gap.
    if (connectsH > 0) g.append(roundedTop(x, y(d.connects), bw, connectsH, CONNECTED, otherH === 0));
    if (otherH > 0) g.append(roundedTop(x, y(d.calls), bw, otherH, NOT_CONNECTED, true, connectsH > 0 ? 2 : 0));
    // hit target: full column height, wider than the mark
    const hit = svg("rect", { x: m.l + i * step, y: m.t, width: step, height: ih, fill: "transparent" });
    hit.addEventListener("mousemove", (e) => {
      g.classList.add("hover");
      showTip(e, [[fmtDate(d.date), null], ["Calls", fmtNum(d.calls)], ["Reached someone", fmtNum(d.connects), CONNECTED],
        ["No conversation", fmtNum(d.calls - d.connects), NOT_CONNECTED]]);
    });
    hit.addEventListener("mouseleave", () => { g.classList.remove("hover"); hideTip(); });
    root.append(g, hit);
    const isLast = i === days.length - 1;
    if ((i % labelEvery === 0 && days.length - 1 - i >= labelEvery / 2) || isLast) {
      root.append(svg("text", { x: x + bw / 2, y: H - 8, class: "axis", "text-anchor": "middle" },
        document.createTextNode(fmtDate(d.date))));
    }
  });
  root.append(svg("line", { x1: m.l, x2: W - m.r, y1: y(0), y2: y(0), class: "baseline" }));
  box.replaceChildren(root);
  if (!days.some((d) => d.calls)) {
    box.append(el("div", { className: "chart-empty muted", textContent: "No calls logged in this period yet. Log calls from a lead's panel on the Map or Leads page." }));
  }
}

// Bar segment with a 4px rounded data-end. `gap` trims its bottom so a 2px surface gap separates it from the segment below.
function roundedTop(x, yTop, w, h, color, rounded, gap = 0) {
  const r = rounded ? Math.min(4, w / 2, h) : 0;
  const hh = Math.max(0, h - gap);
  const d = `M${x},${yTop + hh} V${yTop + r} Q${x},${yTop} ${x + r},${yTop} H${x + w - r} Q${x + w},${yTop} ${x + w},${yTop + r} V${yTop + hh} Z`;
  return svg("path", { d, fill: color });
}

function niceMax(v) {
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const k of [1, 2, 2.5, 5, 10]) if (k * p >= v) return k * p;
  return 10 * p;
}

function renderCallsTable(days) {
  const rows = days.filter((d) => d.calls);
  $("calls-table").replaceChildren(rows.length ? el("table", { className: "mini" },
    el("thead", {}, el("tr", {}, ...["Date", "Calls", "Reached someone", "No conversation"].map((h) => el("th", { textContent: h })))),
    el("tbody", {}, ...rows.map((d) => el("tr", {},
      el("td", { textContent: fmtDate(d.date) }), el("td", { textContent: fmtNum(d.calls) }),
      el("td", { textContent: fmtNum(d.connects) }), el("td", { textContent: fmtNum(d.calls - d.connects) })))))
    : el("p", { className: "muted small", textContent: "No calls in this period." }));
}

// ---------- lists ----------
function renderFollowups(items) {
  $("followups").replaceChildren(...(items.length ? items.map((f) => el("li", {},
    el("a", { href: `/?lead=${f.id}`, textContent: f.park_name || `Lead ${f.id}` }),
    el("span", { className: "muted small", textContent: ` · ${f.state || ""}` }),
    el("span", { className: "when " + (f.overdue ? "due" : ""), textContent: f.overdue ? `overdue · ${fmtDate(f.follow_up_on)}` : "today" })))
    : [el("li", { className: "muted small", textContent: "Nothing due. Set follow-up dates from a lead's panel." })]));
}

function renderRecent(items) {
  $("recent").replaceChildren(...(items.length ? items.map((a) => el("li", {},
    el("a", { href: `/?lead=${a.lead_id}`, textContent: a.park_name || `Lead ${a.lead_id}` }),
    el("span", { className: "muted", textContent: ` · ${describeActivity(a)}` }),
    el("span", { className: "when muted small", textContent: fmtAgo(a.at) })))
    : [el("li", { className: "muted small", textContent: "No activity yet." })]));
}

function renderStates(rows) {
  const top = rows.slice(0, 30);
  const head = ["State", "Leads", "Worked", "Worked %", "Interested", "Dead", `Calls (${an.days}d)`];
  $("states").replaceChildren(
    el("thead", {}, el("tr", {}, ...head.map((h) => el("th", { textContent: h })))),
    el("tbody", {}, ...top.map((r) => {
      const tr = el("tr", { className: "clickable" },
        el("td", { className: "cell-strong", textContent: r.state }),
        el("td", { textContent: fmtNum(r.leads) }),
        el("td", { textContent: fmtNum(r.worked) }),
        el("td", {}, el("div", { className: "inline-bar" },
          el("div", { className: "inline-bar-fill", style: { width: `${Math.min(100, r.worked_pct)}%` } }),
          el("span", { textContent: `${r.worked_pct}%` }))),
        el("td", { textContent: fmtNum(r.interested) }),
        el("td", { textContent: fmtNum(r.dead) }),
        el("td", { textContent: fmtNum(r.calls) }));
      tr.onclick = () => { $("state").value = r.state; an.state = r.state; load(); };
      return tr;
    })));
}

// ---------- load ----------
async function load() {
  const p = new URLSearchParams({ days: an.days });
  if (an.state) p.set("state", an.state);
  const d = await api(`/api/analytics?${p}`);
  an.data = d;
  $("window-label").textContent = `${fmtDate(d.window.start)} – ${fmtDate(d.window.end)}${an.state ? ` · ${an.state}` : " · all states"}`;
  renderKpis(d.kpis);
  const pipeTotal = d.pipeline.reduce((a, r) => a + r.count, 0);
  hbars($("pipeline"), d.pipeline, {
    colorOf: (r) => COLORS[r.status], labelOf: (r) => r.status, total: pipeTotal, capitalize: true,
    onClick: (r) => { location.href = `/leads?status=${r.status}${an.state ? `&state=${an.state}` : ""}`; },
  });
  const outTotal = d.outcomes.reduce((a, r) => a + r.count, 0);
  $("outcomes-sub").textContent = outTotal ? `${fmtNum(outTotal)} calls in the last ${an.days} days` : `No calls logged in the last ${an.days} days`;
  hbars($("outcomes"), d.outcomes, { colorOf: () => BAR, labelOf: (r) => OUTCOME_LABELS[r.outcome] || r.outcome, total: outTotal });
  renderCallsChart(d.calls_by_day);
  renderCallsTable(d.calls_by_day);
  renderFollowups(d.follow_ups);
  renderRecent(d.recent);
  renderStates(d.by_state);
}

async function main() {
  $("calls-legend").replaceChildren(
    el("span", { textContent: "Reached someone", style: { "--c": CONNECTED } }),
    el("span", { textContent: "No conversation", style: { "--c": NOT_CONNECTED } }));
  for (const s of $("calls-legend").children) s.style.setProperty("--c", s === $("calls-legend").firstChild ? CONNECTED : NOT_CONNECTED);
  const f = await api("/api/facets");
  fillSelect($("state"), "All states", f.states);
  $("state").onchange = () => { an.state = $("state").value; load(); };
  for (const b of document.querySelectorAll("#days button")) {
    b.onclick = () => {
      an.days = Number(b.dataset.days);
      for (const x of document.querySelectorAll("#days button")) x.classList.toggle("active", x === b);
      load();
    };
  }
  let resizeTimer;
  addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => an.data && renderCallsChart(an.data.calls_by_day), 150); });
  await load();
}

main().catch((e) => { $("window-label").textContent = `Failed to load: ${e.message}`; });
