// Shared helpers for every page: DOM building, API calls, formatting, colors, nav.

// Lead status colors: dark-surface steps validated for CVD separation and 3:1 contrast.
// "dead" is a deliberate neutral and is always shown with a text label.
const COLORS = { new: "#e76624", contacted: "#338ced", interested: "#0aac23", dead: "#6b7280" };
const OUTCOME_LABELS = {
  no_answer: "No answer", voicemail: "Left voicemail", spoke_manager: "Spoke to manager",
  spoke_owner: "Spoke to owner", wrong_number: "Wrong number", not_interested: "Not interested",
};
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "style" && typeof v === "object") Object.assign(node.style, v);
    else if (k.startsWith("data-") || k.startsWith("aria-")) node.setAttribute(k, v);
    else node[k] = v;
  }
  for (const c of children) if (c != null && c !== false) node.append(c);
  return node;
}

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}
function jsonBody(method, body) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

function title(p) { return p.park_name || p.company || p.owner_name || `Lead ${p.id}`; }
function fmtNum(n) { return n == null ? "–" : Number(n).toLocaleString(); }
function fmtDate(iso) {
  if (!iso) return "";
  const d = iso.length === 10 ? new Date(iso + "T00:00:00") : new Date(iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
function fmtAgo(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)}d ago`;
  return fmtDate(iso);
}
function todayISO() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}
function addDaysISO(n) {
  const d = new Date(); d.setDate(d.getDate() + n);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function statusChip(status) {
  const chip = el("span", { className: "chip", textContent: status });
  chip.style.setProperty("--c", COLORS[status] || COLORS.new);
  return chip;
}

function describeActivity(a) {
  if (a.kind === "call") return `Call: ${OUTCOME_LABELS[a.outcome] || a.outcome}`;
  if (a.kind === "status") return `Status ${a.from_status} → ${a.to_status}`;
  if (a.kind === "note") return "Notes updated";
  return a.kind;
}

function fillSelect(sel, allLabel, values) {
  const current = sel.value;
  sel.replaceChildren(el("option", { value: "", textContent: allLabel }),
    ...values.map((v) => el("option", { value: v, textContent: v })));
  sel.value = values.includes(current) ? current : "";
}

function renderNav() {
  const here = location.pathname;
  const links = [["/", "Map"], ["/leads", "Leads"], ["/analytics", "Analytics"]];
  const nav = el("nav", { className: "topnav" },
    el("span", { className: "brand", textContent: "MHP Prospector" }),
    ...links.map(([href, label]) => el("a", { href, textContent: label, className: here === href ? "active" : "" })));
  document.body.prepend(nav);
}
renderNav();
