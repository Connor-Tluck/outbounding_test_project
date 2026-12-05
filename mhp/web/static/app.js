// MHP Prospector front end. Plain JS with no build step.
// The map is MapLibre GL with satellite imagery and 3D terrain; no API key required.

const COLORS = { new: "#f59e0b", contacted: "#3b82f6", interested: "#22c55e", dead: "#6b7280" };
const $ = (id) => document.getElementById(id);

const state = {
  cfg: null, data: null, selected: null, placing: false,
  map: null, byId: new Map(), filterTimer: null,
};

// ---------- helpers ----------
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const c of children) if (c != null) node.append(c);
  return node;
}
function banner(html) { const b = $("banner"); b.innerHTML = html; b.hidden = !html; }
function title(p) { return p.park_name || p.company || p.owner_name || `Lead ${p.id}`; }
async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

// ---------- map (MapLibre GL, no API key) ----------
// Satellite imagery: Esri World Imagery. Roads and labels: Esri reference overlay.
// Terrain: AWS open elevation tiles (Terrarium encoding).
const MAP_STYLE = {
  version: 8,
  glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
  sources: {
    satellite: {
      type: "raster", tileSize: 256, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    },
    roads: {
      type: "raster", tileSize: 256, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}"],
    },
    labels: {
      type: "raster", tileSize: 256, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"],
    },
    terrain: {
      type: "raster-dem", tileSize: 256, maxzoom: 15, encoding: "terrarium",
      tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
      attribution: "Terrain: Mapzen / AWS Open Data",
    },
  },
  layers: [
    { id: "satellite", type: "raster", source: "satellite" },
    { id: "roads", type: "raster", source: "roads", paint: { "raster-opacity": 0.7 } },
    { id: "labels", type: "raster", source: "labels" },
  ],
  sky: { "sky-color": "#88b5e8", "horizon-color": "#d6e6f5", "sky-horizon-blend": 0.6, "atmosphere-blend": 0.8 },
};

const LIST_CAP = 300;  // the sidebar renders at most this many rows; the map shows everything

async function initMap() {
  if (!window.maplibregl) {
    banner("Map library failed to load. Check your internet connection and refresh.");
    return;
  }
  state.map = new maplibregl.Map({
    container: "map", style: MAP_STYLE, center: [-98.35, 39.5], zoom: 3.3,
    pitch: 0, maxPitch: 80, attributionControl: { compact: true },
  });
  const map = state.map;
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "bottom-right");
  new ResizeObserver(() => map.resize()).observe($("map-wrap"));
  await new Promise((resolve) => map.on("load", resolve));
  try { map.setProjection({ type: "globe" }); } catch (_) { /* older MapLibre: flat map */ }
  map.setTerrain({ source: "terrain", exaggeration: 1.5 });

  map.addSource("leads", {
    type: "geojson", data: { type: "FeatureCollection", features: [] },
    cluster: true, clusterMaxZoom: 10, clusterRadius: 45,
  });
  map.addLayer({
    id: "clusters", type: "circle", source: "leads", filter: ["has", "point_count"],
    paint: {
      "circle-color": "#1f2937", "circle-opacity": 0.85,
      "circle-stroke-color": "#f59e0b", "circle-stroke-width": 2,
      "circle-radius": ["step", ["get", "point_count"], 14, 25, 18, 100, 23, 500, 30],
    },
  });
  map.addLayer({
    id: "cluster-count", type: "symbol", source: "leads", filter: ["has", "point_count"],
    layout: { "text-field": "{point_count_abbreviated}", "text-font": ["Noto Sans Regular"], "text-size": 12 },
    paint: { "text-color": "#fff" },
  });
  const statusColor = ["match", ["get", "status"], ...Object.entries(COLORS).flat(), COLORS.new];
  map.addLayer({
    id: "points", type: "circle", source: "leads", filter: ["!", ["has", "point_count"]],
    paint: {
      "circle-color": statusColor,
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 4, 10, 7, 16, 10],
      "circle-stroke-color": "#fff", "circle-stroke-width": 1.5,
    },
  });
  map.addLayer({
    id: "selected", type: "circle", source: "leads", filter: ["==", ["get", "id"], -1],
    paint: {
      "circle-color": statusColor, "circle-radius": 14,
      "circle-stroke-color": "#111", "circle-stroke-width": 4,
    },
  });

  map.on("click", "clusters", async (e) => {
    const f = e.features[0];
    const zoom = await map.getSource("leads").getClusterExpansionZoom(f.properties.cluster_id);
    map.easeTo({ center: f.geometry.coordinates, zoom: zoom + 0.5 });
  });
  map.on("click", "points", (e) => {
    if (state.placing) return;
    select(e.features[0].properties.id, { fly: false });
  });
  for (const layer of ["clusters", "points"]) {
    map.on("mouseenter", layer, () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; });
  }
  map.on("click", onMapClick);
}

// ---------- data ----------
function filterParams() {
  const params = new URLSearchParams();
  if ($("q").value.trim()) params.set("q", $("q").value.trim());
  for (const id of ["state", "county", "status", "size"]) if ($(id).value) params.set(id, $(id).value);
  if ($("has-phone").checked) params.set("has_phone", "true");
  return params;
}

async function loadLeads({ fit = false } = {}) {
  state.data = await api(`/api/leads?${filterParams()}`);
  state.byId = new Map(allLeads().map((p) => [p.id, p]));
  fillSelect($("state"), "All states", state.data.states);
  fillSelect($("county"), "All counties", state.data.counties);
  renderList();
  renderMap();
  if (fit) fitToLeads();
}

function allLeads() {
  return [...state.data.features.map((f) => f.properties), ...state.data.unmapped];
}
function findLead(id) { return state.byId.get(id); }

// Swap in the server's updated copy of one lead without reloading everything.
function replaceLead(updated) {
  const feats = state.data.features;
  const i = feats.findIndex((f) => f.properties.id === updated.id);
  if (i >= 0) feats.splice(i, 1);
  state.data.unmapped = state.data.unmapped.filter((p) => p.id !== updated.id);
  if (updated.lat != null) {
    feats.push({ type: "Feature", geometry: { type: "Point", coordinates: [updated.lng, updated.lat] }, properties: updated });
  } else {
    state.data.unmapped.push(updated);
  }
  state.byId.set(updated.id, updated);
}

// ---------- sidebar ----------
function fillSelect(sel, allLabel, values) {
  const current = sel.value;
  sel.replaceChildren(el("option", { value: "", textContent: allLabel }),
    ...values.map((v) => el("option", { value: v, textContent: v })));
  sel.value = values.includes(current) ? current : "";
}

function listItem(p) {
  const meta = [p.phone_display || "no phone", p.size ? `${p.size} park` : null, p.county ? `${p.county} Co.` : null];
  const li = el("li", { className: p.id === state.selected?.id ? "active" : "" },
    el("div", { className: "name dot", textContent: title(p) }),
    el("div", { className: "meta", textContent: meta.filter(Boolean).join(" · ") }),
    el("div", { className: "meta", textContent: p.address }));
  li.firstChild.style.setProperty("--c", COLORS[p.status]);
  li.onclick = () => select(p.id, { fly: true });
  return li;
}

function renderList() {
  const mapped = state.data.features.map((f) => f.properties);
  const items = mapped.slice(0, LIST_CAP).map(listItem);
  if (mapped.length > LIST_CAP) {
    items.push(el("li", { className: "muted small", textContent:
      `Showing ${LIST_CAP} of ${mapped.length.toLocaleString()}. Filter by state, county or search to narrow.` }));
  }
  $("list").replaceChildren(...items);
  $("unmapped").replaceChildren(...state.data.unmapped.slice(0, LIST_CAP).map(listItem));
  $("unmapped-count").textContent = state.data.unmapped.length.toLocaleString();
  $("counts").textContent = `${mapped.length.toLocaleString()} on map · ${state.data.unmapped.length.toLocaleString()} unmapped`;
}

// ---------- map data ----------
function renderMap() {
  if (!state.map) return;
  state.map.getSource("leads").setData({ type: "FeatureCollection", features: state.data.features });
  highlightSelected();
}

function highlightSelected() {
  if (!state.map) return;
  state.map.setFilter("selected", ["==", ["get", "id"], state.selected?.id ?? -1]);
}

function fitToLeads() {
  if (!state.map || !state.data.features.length) return;
  const pts = state.data.features.map((f) => f.geometry.coordinates);
  let minLng = Infinity, minLat = Infinity, maxLng = -Infinity, maxLat = -Infinity;
  for (const [x, y] of pts) {
    if (x < minLng) minLng = x; if (x > maxLng) maxLng = x;
    if (y < minLat) minLat = y; if (y > maxLat) maxLat = y;
  }
  state.map.fitBounds([[minLng, minLat], [maxLng, maxLat]], { padding: 80, maxZoom: 15, pitch: 0, bearing: 0, duration: 1500 });
}

function flyTo(p) {
  if (!state.map || p.lat == null) return;
  state.map.flyTo({ center: [p.lng, p.lat], zoom: 17, pitch: 60, bearing: -20, duration: 2500 });
}

// ---------- owner research links ----------
function researchLinks(p) {
  const g = (q) => `https://www.google.com/search?q=${encodeURIComponent(q)}`;
  const place = [p.city, p.state].filter(Boolean).join(", ");
  const name = title(p);
  const links = [
    ["Google Maps (reviews, photos, phone)", `https://www.google.com/maps/search/${encodeURIComponent(`${name} ${p.address || place}`)}`],
    ["Search for the owner", g(`"${name}" ${place} owner`)],
  ];
  if (p.county && p.state) {
    links.push([`${p.county} County property records (owner of record)`, g(`${p.county} County ${p.state} property appraiser parcel search`)]);
  }
  if (p.state) {
    links.push([`${p.state} business filings (LLC, registered agent)`,
      `https://opencorporates.com/companies/us_${p.state.toLowerCase()}?q=${encodeURIComponent(name)}`]);
  }
  if (p.extra?.website) links.push(["Park website", p.extra.website.startsWith("http") ? p.extra.website : `https://${p.extra.website}`]);
  return links.map(([label, href]) => el("a", { href, textContent: label, target: "_blank", rel: "noopener" }));
}

// ---------- detail panel ----------
function select(id, { fly }) {
  const p = findLead(id);
  if (!p) return;
  state.selected = p;
  setPlacing(false);
  $("detail").hidden = false;
  $("d-title").textContent = title(p);
  $("d-sub").textContent = p.address || "No address";

  const rows = [
    ["Owner", p.owner_name], ["Company", p.company],
    ["Phone", p.phone ? el("a", { href: `tel:${p.phone}`, textContent: p.phone_display }) : null],
    ["Email", p.email ? el("a", { href: `mailto:${p.email}`, textContent: p.email }) : null],
    ["County", p.county], ["Size", p.size],
    ...Object.entries(p.extra || {}).filter(([k]) => k !== "website"),
    ["Location", p.geocode_status === "manual" ? "placed by hand" : p.geocode_status],
    ["Source", p.source],
  ];
  $("d-fields").replaceChildren(...rows.filter(([, v]) => v).flatMap(([k, v]) =>
    [el("dt", { textContent: k.replace(/_/g, " ") }), el("dd", {}, v)]));
  $("d-research").replaceChildren(...researchLinks(p));

  const call = $("d-call");
  call.href = p.phone ? `tel:${p.phone}` : "#";
  call.textContent = p.dnc ? "On Do Not Call list" : p.phone ? `Call ${p.phone_display}` : "No phone listed";
  call.classList.toggle("disabled", !p.phone || p.dnc);

  $("d-status").value = p.status;
  $("d-dnc").checked = p.dnc;
  $("d-notes").value = p.notes;
  $("d-saved").textContent = "";
  $("d-place").textContent = p.lat == null ? "Place on map" : "Move pin";
  $("d-place").disabled = !state.map;

  renderList();
  highlightSelected();
  if (fly) flyTo(p);
}

async function save(extra = {}) {
  const p = state.selected;
  if (!p) return;
  const body = { status: $("d-status").value, dnc: $("d-dnc").checked, notes: $("d-notes").value, ...extra };
  try {
    const updated = await api(`/api/leads/${p.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    replaceLead(updated);
    renderMap();
    select(p.id, { fly: false });
    $("d-saved").textContent = `Saved ${new Date().toLocaleTimeString()}`;
  } catch (e) {
    $("d-saved").textContent = `Save failed: ${e.message}`;
  }
}

function setPlacing(on) {
  state.placing = on;
  document.body.classList.toggle("placing", on);
  if (on) banner("Click the map where this park is. Press Esc to cancel.");
  else if ($("banner").textContent.startsWith("Click the map")) banner("");
}

function onMapClick(e) {
  if (!state.placing || !state.selected || !e.lngLat) return;
  const { lat, lng } = e.lngLat;
  setPlacing(false);
  save({ lat, lng });
}

// ---------- boot ----------
async function main() {
  state.cfg = await api("/api/config");
  $("status").append(...state.cfg.statuses.map((s) => el("option", { value: s, textContent: s })));
  $("d-status").append(...state.cfg.statuses.map((s) => el("option", { value: s, textContent: s })));
  $("legend").replaceChildren(...state.cfg.statuses.map((s) => {
    const span = el("span", { textContent: s });
    span.style.setProperty("--c", COLORS[s]);
    return span;
  }));

  const refilter = () => { clearTimeout(state.filterTimer); state.filterTimer = setTimeout(() => loadLeads({ fit: true }), 250); };
  $("q").addEventListener("input", refilter);
  $("state").addEventListener("change", () => { $("county").value = ""; refilter(); });
  for (const id of ["county", "status", "size", "has-phone"]) $(id).addEventListener("change", refilter);
  $("close").onclick = () => { $("detail").hidden = true; state.selected = null; setPlacing(false); renderList(); highlightSelected(); };
  $("d-save").onclick = () => save();
  $("d-status").onchange = () => save();
  $("d-dnc").onchange = () => save();
  $("d-place").onclick = () => setPlacing(!state.placing);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setPlacing(false); });

  await initMap();
  await loadLeads({ fit: true });
  if (!allLeads().length) {
    banner("No leads yet. In a terminal, run <code>mhp pull hifld --state TX</code> " +
           "(any state works), then refresh this page.");
  }
}

main().catch((e) => banner(`Failed to start: ${e.message}`));
