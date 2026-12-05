// MHP Prospector front end. Plain JS with no build step.
// The map is MapLibre GL with satellite imagery and 3D terrain; no API key required.

const COLORS = { new: "#f59e0b", contacted: "#3b82f6", interested: "#22c55e", dead: "#6b7280" };
const $ = (id) => document.getElementById(id);

const state = {
  cfg: null, data: null, selected: null, placing: false,
  map: null, markers: new Map(), filterTimer: null,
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

async function initMap() {
  if (!window.maplibregl) {
    banner("Map library failed to load. Check your internet connection and refresh.");
    return;
  }
  state.map = new maplibregl.Map({
    container: "map", style: MAP_STYLE, center: [-98.35, 39.5], zoom: 3.3,
    pitch: 0, maxPitch: 80, attributionControl: { compact: true },
  });
  state.map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  state.map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "bottom-right");
  state.map.on("click", onMapClick);
  new ResizeObserver(() => state.map.resize()).observe($("map-wrap"));
  await new Promise((resolve) => state.map.on("load", resolve));
  try { state.map.setProjection({ type: "globe" }); } catch (_) { /* older MapLibre: flat map */ }
  state.map.setTerrain({ source: "terrain", exaggeration: 1.5 });
}

// ---------- data ----------
async function loadLeads({ fit = false } = {}) {
  const params = new URLSearchParams();
  if ($("q").value.trim()) params.set("q", $("q").value.trim());
  if ($("state").value) params.set("state", $("state").value);
  if ($("status").value) params.set("status", $("status").value);
  state.data = await api(`/api/leads?${params}`);
  renderStatesFilter(state.data.states);
  renderList();
  renderMarkers();
  if (fit) fitToLeads();
}

function allLeads() {
  return [...state.data.features.map((f) => f.properties), ...state.data.unmapped];
}
function findLead(id) { return allLeads().find((p) => p.id === id); }

// ---------- sidebar ----------
function renderStatesFilter(states) {
  const sel = $("state");
  const current = sel.value;
  sel.replaceChildren(el("option", { value: "", textContent: "All states" }),
    ...states.map((s) => el("option", { value: s, textContent: s })));
  sel.value = current;
}

function listItem(p) {
  const li = el("li", { className: p.id === state.selected?.id ? "active" : "" },
    el("div", { className: "name dot", textContent: title(p) }),
    el("div", { className: "meta", textContent: [p.owner_name, p.phone_display].filter(Boolean).join(" · ") }),
    el("div", { className: "meta", textContent: p.address }));
  li.firstChild.style.setProperty("--c", COLORS[p.status]);
  li.onclick = () => select(p.id, { fly: true });
  return li;
}

function renderList() {
  const mapped = state.data.features.map((f) => f.properties);
  $("list").replaceChildren(...mapped.map(listItem));
  $("unmapped").replaceChildren(...state.data.unmapped.map(listItem));
  $("unmapped-count").textContent = state.data.unmapped.length;
  $("counts").textContent = `${mapped.length} on map · ${state.data.unmapped.length} unmapped`;
}

// ---------- markers ----------
function renderMarkers() {
  if (!state.map) return;
  for (const m of state.markers.values()) m.remove();
  state.markers.clear();
  for (const f of state.data.features) {
    const p = f.properties;
    const pin = el("div", { className: "pin" + (p.id === state.selected?.id ? " selected" : "") });
    pin.style.setProperty("--c", COLORS[p.status] || COLORS.new);
    const node = el("div", { className: "pin-wrap", title: title(p) }, pin);  // MapLibre owns node's transform
    node.addEventListener("click", (e) => { e.stopPropagation(); select(p.id, { fly: false }); });
    const marker = new maplibregl.Marker({ element: node, anchor: "bottom" })
      .setLngLat(f.geometry.coordinates).addTo(state.map);
    state.markers.set(p.id, marker);
  }
}

function fitToLeads() {
  if (!state.map || !state.data.features.length) return;
  const pts = state.data.features.map((f) => f.geometry.coordinates);
  const lngs = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const bounds = [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]];
  state.map.fitBounds(bounds, { padding: 80, maxZoom: 15, pitch: 0, bearing: 0, duration: 1500 });
}

function flyTo(p) {
  if (!state.map || p.lat == null) return;
  state.map.flyTo({ center: [p.lng, p.lat], zoom: 17, pitch: 60, bearing: -20, duration: 2500 });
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
    ["Geocode", p.geocode_status + (p.matched_address ? ` (${p.matched_address})` : "")],
    ["Source", p.source],
    ...Object.entries(p.extra || {}),
  ];
  $("d-fields").replaceChildren(...rows.filter(([, v]) => v).flatMap(([k, v]) =>
    [el("dt", { textContent: k }), el("dd", {}, v)]));

  const call = $("d-call");
  call.href = p.phone ? `tel:${p.phone}` : "#";
  call.textContent = p.phone ? `Call ${p.phone_display}` : "No phone number";
  call.classList.toggle("disabled", !p.phone || p.dnc);
  if (p.dnc) call.textContent = "On Do Not Call list";

  $("d-status").value = p.status;
  $("d-dnc").checked = p.dnc;
  $("d-notes").value = p.notes;
  $("d-saved").textContent = "";
  $("d-place").textContent = p.lat == null ? "Place on map" : "Move pin";
  $("d-place").disabled = !state.map;

  renderList();
  renderMarkers();
  if (fly) flyTo(p);
}

async function save(extra = {}) {
  const p = state.selected;
  if (!p) return;
  const body = { status: $("d-status").value, dnc: $("d-dnc").checked, notes: $("d-notes").value, ...extra };
  try {
    await api(`/api/leads/${p.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    await loadLeads();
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
  $("state").addEventListener("change", refilter);
  $("status").addEventListener("change", refilter);
  $("close").onclick = () => { $("detail").hidden = true; state.selected = null; setPlacing(false); renderList(); renderMarkers(); };
  $("d-save").onclick = () => save();
  $("d-status").onchange = () => save();
  $("d-dnc").onchange = () => save();
  $("d-place").onclick = () => setPlacing(!state.placing);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setPlacing(false); });

  await initMap();
  await loadLeads({ fit: true });
}

main().catch((e) => banner(`Failed to start: ${e.message}`));
