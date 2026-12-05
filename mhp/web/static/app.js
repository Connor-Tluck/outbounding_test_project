// MHP Prospector front end. Plain JS with no build step.
// The 3D view uses Google Maps JS API's Map3DElement (photorealistic 3D tiles).

const COLORS = { new: "#f59e0b", contacted: "#3b82f6", interested: "#22c55e", dead: "#6b7280" };
const $ = (id) => document.getElementById(id);

const state = {
  cfg: null, data: null, selected: null, placing: false,
  map: null, maps3d: null, PinElement: null, markers: new Map(), filterTimer: null,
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

// ---------- Google Maps loading ----------
function loadGoogleMaps(key) {
  return new Promise((resolve, reject) => {
    window.__mapsReady = resolve;
    window.gm_authFailure = () => banner(
      "Google rejected the Maps API key. Check that <b>Maps JavaScript API</b> is enabled " +
      "and that the key allows <code>http://localhost:8000/*</code>.");
    const s = document.createElement("script");
    s.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(key)}` +
            `&v=beta&loading=async&callback=__mapsReady`;
    s.onerror = () => reject(new Error("Could not load Google Maps"));
    document.head.append(s);
  });
}

async function initMap() {
  if (!state.cfg.googleMapsApiKey) {
    banner("No map yet. Set <code>GOOGLE_MAPS_API_KEY</code> in <code>.env</code> and restart " +
           "<code>mhp serve</code>. The lead list and editing still work without it.");
    return;
  }
  try {
    await loadGoogleMaps(state.cfg.googleMapsApiKey);
    state.maps3d = await google.maps.importLibrary("maps3d");
    ({ PinElement: state.PinElement } = await google.maps.importLibrary("marker"));
  } catch (e) {
    banner(`Map failed to load: ${e.message}`);
    return;
  }
  const { Map3DElement, MapMode } = state.maps3d;
  state.map = new Map3DElement({
    center: { lat: 39.5, lng: -98.35, altitude: 0 }, range: 5_000_000, tilt: 0, heading: 0,
    mode: MapMode ? MapMode.HYBRID : "HYBRID",
  });
  state.map.addEventListener("gmp-click", onMapClick);
  $("map").replaceWith(state.map);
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
  const { Marker3DInteractiveElement } = state.maps3d;
  for (const m of state.markers.values()) m.remove();
  state.markers.clear();
  for (const f of state.data.features) {
    const p = f.properties;
    const [lng, lat] = f.geometry.coordinates;
    const marker = new Marker3DInteractiveElement({
      position: { lat, lng, altitude: 25 }, altitudeMode: "RELATIVE_TO_GROUND", extruded: true,
    });
    marker.append(new state.PinElement({
      background: COLORS[p.status], borderColor: "#111", glyphColor: "#111",
      scale: p.id === state.selected?.id ? 1.4 : 1,
    }));
    marker.addEventListener("gmp-click", () => select(p.id, { fly: false }));
    state.map.append(marker);
    state.markers.set(p.id, marker);
  }
}

function fitToLeads() {
  if (!state.map || !state.data.features.length) return;
  const pts = state.data.features.map((f) => f.geometry.coordinates);
  const lngs = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const [minLng, maxLng, minLat, maxLat] = [Math.min(...lngs), Math.max(...lngs), Math.min(...lats), Math.max(...lats)];
  const center = { lat: (minLat + maxLat) / 2, lng: (minLng + maxLng) / 2, altitude: 0 };
  const spanKm = Math.max((maxLat - minLat) * 111, (maxLng - minLng) * 111 * Math.cos(center.lat * Math.PI / 180));
  const range = Math.min(Math.max(spanKm * 1800, 3000), 8_000_000);
  state.map.flyCameraTo({ endCamera: { center, range, tilt: 0, heading: 0 }, durationMillis: 1500 });
}

function flyTo(p) {
  if (!state.map || p.lat == null) return;
  state.map.flyCameraTo({
    endCamera: { center: { lat: p.lat, lng: p.lng, altitude: 0 }, range: 700, tilt: 60, heading: 0 },
    durationMillis: 2000,
  });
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
  if (!state.placing || !state.selected || !e.position) return;
  const { lat, lng } = e.position;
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
