// Leads table: filter, sort, page, bulk-update, export, and open a lead's detail panel.

const COLUMNS = [
  // [key, label, sortable, render(row) -> Node|string]
  ["park_name", "Park", true, (r) => el("div", {},
    el("div", { className: "cell-strong", textContent: title(r) }),
    el("div", { className: "muted small", textContent: r.address || "" }))],
  ["phone", "Phone", true, (r) => r.phone
    ? el("a", { href: `tel:${r.phone}`, textContent: r.phone_display, onclick: (e) => e.stopPropagation(),
        className: r.dnc ? "strike" : "" })
    : el("span", { className: "muted", textContent: "–" })],
  ["state", "State", true, (r) => r.state || ""],
  ["county", "County", true, (r) => r.county || ""],
  ["size", "Size", true, (r) => r.size || ""],
  ["status", "Status", true, (r) => statusSelect(r)],
  ["call_count", "Calls", true, (r) => String(r.call_count || 0)],
  ["last_contacted_at", "Last contact", true, (r) => r.last_contacted_at ? fmtAgo(r.last_contacted_at) : el("span", { className: "muted", textContent: "never" })],
  ["follow_up_on", "Follow-up", true, (r) => r.follow_up_on
    ? el("span", { className: r.follow_up_on <= todayISO() ? "due" : "", textContent: fmtDate(r.follow_up_on) }) : ""],
  ["notes", "Notes", false, (r) => el("span", { className: "muted small clamp", textContent: r.notes || "" })],
  ["map", "", false, (r) => r.lat != null
    ? el("a", { href: `/?lead=${r.id}`, textContent: "Map", className: "small", onclick: (e) => e.stopPropagation() }) : ""],
];

const st = { page: 1, sort: "park_name", dir: "asc", rows: [], total: 0, selected: new Set(), openId: null, timer: null };

function params() {
  const p = new URLSearchParams();
  if ($("q").value.trim()) p.set("q", $("q").value.trim());
  for (const id of ["state", "county", "status", "size"]) if ($(id).value) p.set(id, $(id).value);
  if ($("has-phone").checked) p.set("has_phone", "true");
  if ($("never-called").checked) p.set("never_called", "true");
  if ($("due").checked) p.set("follow_up", "due");
  return p;
}

function statusSelect(r) {
  const sel = el("select", { className: "inline-status", onclick: (e) => e.stopPropagation() },
    ...LEAD_STATUSES.map((s) => el("option", { value: s, textContent: s })));
  sel.value = r.status;
  sel.style.setProperty("--c", COLORS[r.status]);
  sel.onchange = async () => {
    const updated = await api(`/api/leads/${r.id}`, jsonBody("PATCH", { status: sel.value }));
    upsertRow(updated);
  };
  return sel;
}

async function load() {
  const p = params();
  $("export").href = `/api/leads/export.csv?${p}`;
  p.set("page", st.page);
  p.set("page_size", $("page-size").value);
  p.set("sort", st.sort);
  p.set("dir", st.dir);
  const data = await api(`/api/leads/table?${p}`);
  st.rows = data.rows;
  st.total = data.total;
  renderHead();
  renderBody();
  const size = data.page_size;
  const from = data.total ? (data.page - 1) * size + 1 : 0;
  const to = Math.min(data.page * size, data.total);
  $("range").textContent = `${fmtNum(from)}–${fmtNum(to)} of ${fmtNum(data.total)}`;
  $("summary").textContent = `${fmtNum(data.total)} leads match`;
  $("prev").disabled = data.page <= 1;
  $("next").disabled = to >= data.total;
  syncQuickPills();
}

function renderHead() {
  const all = el("input", { type: "checkbox", title: "Select all on this page" });
  all.checked = st.rows.length > 0 && st.rows.every((r) => st.selected.has(r.id));
  all.onchange = () => {
    for (const r of st.rows) all.checked ? st.selected.add(r.id) : st.selected.delete(r.id);
    renderBody();
    renderBulk();
  };
  $("thead").replaceChildren(el("th", { className: "col-check" }, all), ...COLUMNS.map(([key, label, sortable]) => {
    const th = el("th", { textContent: label });
    if (sortable) {
      th.className = "sortable" + (st.sort === key ? ` sorted ${st.dir}` : "");
      th.onclick = () => {
        st.dir = st.sort === key && st.dir === "asc" ? "desc" : "asc";
        st.sort = key;
        st.page = 1;
        load();
      };
    }
    return th;
  }));
}

function renderBody() {
  if (!st.rows.length) {
    $("tbody").replaceChildren(el("tr", {}, el("td", { colSpan: COLUMNS.length + 1, className: "empty",
      textContent: "No leads match these filters." })));
    return;
  }
  $("tbody").replaceChildren(...st.rows.map((r) => {
    const cb = el("input", { type: "checkbox", checked: st.selected.has(r.id), onclick: (e) => e.stopPropagation() });
    cb.onchange = () => { cb.checked ? st.selected.add(r.id) : st.selected.delete(r.id); renderBulk(); renderHead(); };
    const tr = el("tr", { className: r.id === st.openId ? "open" : "" },
      el("td", { className: "col-check" }, cb),
      ...COLUMNS.map(([key, , , render]) => el("td", { className: `col-${key}` }, render(r))));
    tr.onclick = () => openLead(r);
    return tr;
  }));
}

function upsertRow(updated) {
  const i = st.rows.findIndex((r) => r.id === updated.id);
  if (i >= 0) st.rows[i] = updated;
  renderBody();
}

function openLead(r) {
  st.openId = r.id;
  renderBody();
  LeadDetail.open(r, {
    onUpdate: upsertRow,
    onClose: () => { st.openId = null; renderBody(); },
  });
}

function renderBulk() {
  const n = st.selected.size;
  $("bulkbar").hidden = n === 0;
  $("bulk-count").textContent = `${fmtNum(n)} selected`;
}

async function applyBulk() {
  const body = { ids: [...st.selected] };
  if ($("bulk-status").value) body.status = $("bulk-status").value;
  if ($("bulk-date").value) body.follow_up_on = $("bulk-date").value;
  if (!body.status && !body.follow_up_on) return;
  const res = await api("/api/leads/bulk", jsonBody("POST", body));
  $("bulk-count").textContent = `Updated ${fmtNum(res.updated)}`;
  st.selected.clear();
  $("bulk-status").value = "";
  $("bulk-date").value = "";
  await load();
  setTimeout(renderBulk, 1200);
}

// Quick pills are shortcuts that set the regular filters.
function applyQuick(kind) {
  $("status").value = "";
  $("never-called").checked = false;
  $("due").checked = false;
  if (kind === "due") $("due").checked = true;
  if (kind === "never") $("never-called").checked = true;
  if (kind === "interested" || kind === "contacted") $("status").value = kind;
  refilter(0);
}
function syncQuickPills() {
  const kind = $("due").checked ? "due" : $("never-called").checked ? "never"
    : ["interested", "contacted"].includes($("status").value) ? $("status").value : "";
  for (const b of document.querySelectorAll("[data-quick]")) b.classList.toggle("active", b.dataset.quick === kind);
}

function refilter(delay = 250) {
  clearTimeout(st.timer);
  st.timer = setTimeout(() => { st.page = 1; load(); }, delay);
}

async function loadFacets() {
  const f = await api(`/api/facets?${$("state").value ? `state=${$("state").value}` : ""}`);
  fillSelect($("state"), "All states", f.states);
  fillSelect($("county"), "All counties", f.counties);
}

async function main() {
  for (const sel of [$("status"), $("bulk-status")]) sel.append(...LEAD_STATUSES.map((s) => el("option", { value: s, textContent: s })));
  // Allow deep links like /leads?status=interested&state=TX
  const qs = new URLSearchParams(location.search);
  await loadFacets();
  for (const id of ["state", "status", "size"]) if (qs.get(id)) $(id).value = qs.get(id);
  if (qs.get("state")) await loadFacets();
  if (qs.get("county")) $("county").value = qs.get("county");
  if (qs.get("follow_up") === "due") $("due").checked = true;

  $("q").addEventListener("input", () => refilter());
  $("state").addEventListener("change", async () => { $("county").value = ""; await loadFacets(); refilter(0); });
  for (const id of ["county", "status", "size", "has-phone", "never-called", "due"]) $(id).addEventListener("change", () => refilter(0));
  $("page-size").onchange = () => { st.page = 1; load(); };
  $("prev").onclick = () => { st.page = Math.max(1, st.page - 1); load(); };
  $("next").onclick = () => { st.page += 1; load(); };
  $("bulk-apply").onclick = applyBulk;
  $("bulk-clear").onclick = () => { st.selected.clear(); renderBulk(); renderBody(); renderHead(); };
  for (const b of document.querySelectorAll("[data-quick]")) b.onclick = () => applyQuick(b.dataset.quick);
  await load();
  const openId = Number(qs.get("open"));
  if (openId) openLead(await api(`/api/leads/${openId}`));
}

main().catch((e) => { $("summary").textContent = `Failed to load: ${e.message}`; });
