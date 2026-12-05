// Map page. MapLibre GL with satellite imagery and 3D terrain; no API key required.
// Satellite: Esri World Imagery. Roads/labels: Esri reference overlays. Terrain: AWS open elevation tiles.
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
const state = { data: null, byId: new Map(), selectedId: null, placing: false, map: null, filterTimer: null };

function banner(html) { const b = $("banner"); b.innerHTML = html; b.hidden = !html; }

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
      "circle-stroke-color": "#e6e9ee", "circle-stroke-width": 2,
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
    paint: { "circle-color": statusColor, "circle-radius": 14, "circle-stroke-color": "#111", "circle-stroke-width": 4 },
  });

  map.on("click", "clusters", async (e) => {
    const f = e.features[0];
    const zoom = await map.getSource("leads").getClusterExpansionZoom(f.properties.cluster_id);
    map.easeTo({ center: f.geometry.coordinates, zoom: zoom + 0.5 });
  });
  map.on("click", "points", (e) => { if (!state.placing) select(e.features[0].properties.id, { fly: false }); });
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

function allLeads() { return [...state.data.features.map((f) => f.properties), ...state.data.unmapped]; }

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
  renderList();
  renderMap();
}

// ---------- sidebar ----------
function listItem(p) {
  const meta = [p.phone_display || "no phone", p.size ? `${p.size} park` : null, p.county ? `${p.county} Co.` : null];
  const li = el("li", { className: p.id === state.selectedId ? "active" : "" },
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
      `Showing ${LIST_CAP} of ${fmtNum(mapped.length)}. Filter by state, county or search to narrow, or use the Leads page.` }));
  }
  $("list").replaceChildren(...items);
  $("unmapped").replaceChildren(...state.data.unmapped.slice(0, LIST_CAP).map(listItem));
  $("unmapped-count").textContent = fmtNum(state.data.unmapped.length);
  $("counts").textContent = `${fmtNum(mapped.length)} on map · ${fmtNum(state.data.unmapped.length)} unmapped`;
}

// ---------- map ----------
function renderMap() {
  if (!state.map) return;
  state.map.getSource("leads").setData({ type: "FeatureCollection", features: state.data.features });
  highlightSelected();
}
function highlightSelected() {
  if (state.map) state.map.setFilter("selected", ["==", ["get", "id"], state.selectedId ?? -1]);
}
function fitToLeads() {
  if (!state.map || !state.data.features.length) return;
  let minLng = Infinity, minLat = Infinity, maxLng = -Infinity, maxLat = -Infinity;
  for (const f of state.data.features) {
    const [x, y] = f.geometry.coordinates;
    if (x < minLng) minLng = x; if (x > maxLng) maxLng = x;
    if (y < minLat) minLat = y; if (y > maxLat) maxLat = y;
  }
  state.map.fitBounds([[minLng, minLat], [maxLng, maxLat]], { padding: 80, maxZoom: 15, pitch: 0, bearing: 0, duration: 1500 });
}
function flyTo(p) {
  if (state.map && p.lat != null) state.map.flyTo({ center: [p.lng, p.lat], zoom: 17, pitch: 60, bearing: -20, duration: 2500 });
}

// ---------- selection ----------
function select(id, { fly }) {
  const p = state.byId.get(id);
  if (!p) return;
  state.selectedId = id;
  setPlacing(false);
  LeadDetail.open(p, {
    onUpdate: replaceLead,
    onClose: () => { state.selectedId = null; setPlacing(false); renderList(); highlightSelected(); },
    onPlace: state.map ? () => setPlacing(!state.placing) : null,
  });
  renderList();
  highlightSelected();
  if (fly) flyTo(p);
}

function setPlacing(on) {
  state.placing = on;
  document.body.classList.toggle("placing", on);
  if (on) banner("Click the map where this park is. Press Esc to cancel.");
  else if ($("banner").textContent.startsWith("Click the map")) banner("");
}

async function onMapClick(e) {
  if (!state.placing || !state.selectedId || !e.lngLat) return;
  setPlacing(false);
  const updated = await api(`/api/leads/${state.selectedId}`, jsonBody("PATCH", { lat: e.lngLat.lat, lng: e.lngLat.lng }));
  replaceLead(updated);
  LeadDetail.open(updated, { onUpdate: replaceLead, onPlace: () => setPlacing(!state.placing),
    onClose: () => { state.selectedId = null; renderList(); highlightSelected(); } });
}

// ---------- boot ----------
async function main() {
  $("status").append(...LEAD_STATUSES.map((s) => el("option", { value: s, textContent: s })));
  $("legend").replaceChildren(...LEAD_STATUSES.map((s) => {
    const span = el("span", { textContent: s });
    span.style.setProperty("--c", COLORS[s]);
    return span;
  }));
  const refilter = () => { clearTimeout(state.filterTimer); state.filterTimer = setTimeout(() => loadLeads({ fit: true }), 250); };
  $("q").addEventListener("input", refilter);
  $("state").addEventListener("change", () => { $("county").value = ""; refilter(); });
  for (const id of ["county", "status", "size", "has-phone"]) $(id).addEventListener("change", refilter);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setPlacing(false); });

  // Deep link from the Leads table: /?lead=123
  const deepLink = Number(new URLSearchParams(location.search).get("lead")) || null;

  await initMap();
  await loadLeads({ fit: !deepLink });
  if (deepLink) select(deepLink, { fly: true });
  if (!allLeads().length) {
    banner("No leads yet. In a terminal, run <code>mhp pull hifld --state TX</code> (any state works), then refresh.");
  }
}

main().catch((e) => banner(`Failed to start: ${e.message}`));
