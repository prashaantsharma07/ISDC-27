// Shared by pilot.html and mission.html: live data link, link-status bar, helpers.
const FT = 3.28084;
const $ = (id) => document.getElementById(id);
const fmt = (v, d = 1, dash = "--") => (v === null || v === undefined || Number.isNaN(v)) ? dash : Number(v).toFixed(d);

function connectEvents(onData) {
  // Server-Sent Events with automatic reconnect; flags the screen if the local server stops.
  let es = null, last = Date.now();
  function open() {
    if (es) es.close();
    es = new EventSource("/events?hz=15");
    es.onmessage = (e) => { last = Date.now(); try { onData(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    es.onerror = () => { es.close(); setTimeout(open, 1000); };
  }
  open();
  setInterval(() => {
    const stale = Date.now() - last > 3000;
    document.body.classList.toggle("stale", stale);
    const b = $("srvwarn"); if (b) b.style.display = stale ? "block" : "none";
    if (Date.now() - last > 6000) open();
  }, 1000);
}

function renderLinks(el, d) {
  // One pill per laptop plus telemetry and each camera feed.
  const L = d.links, s = d.state;
  const pills = [];
  for (const r of ["pilot", "mission", "front", "down"]) {
    const x = L[r] || {};
    const up = x.self || x.up;
    const hc = (x.health || {}).check;
    const tip = ((x.health || {}).check_text || "").replace(/["<>]/g, "");
    pills.push(`<span class="pill ${up ? (hc ? "warn" : "ok") : "bad"}" title="${tip}">${r.toUpperCase()} ${x.self ? "(this)" : up ? (x.rtt_ms != null ? x.rtt_ms + "ms" : "up") : "DOWN"}${up && hc ? " CHECK!" + hc : ""}</span>`);
  }
  const tl = s && s.telem_age != null && s.telem_age < 3;
  pills.push(`<span class="pill ${tl ? "ok" : "bad"}">TELEM ${tl ? "OK" : "LOST"}</span>`);
  if (s && s.radio) {
    const q = Math.min(s.radio.rssi, s.radio.remrssi);
    pills.push(`<span class="pill ${q > 90 ? "ok" : q > 60 ? "warn" : "bad"}">RSSI ${s.radio.rssi}/${s.radio.remrssi}</span>`);
  }
  for (const r of ["front", "down"]) {
    const h = (L[r] || {}).health || {};
    const up = (L[r] || {}).up || (L[r] || {}).self;
    let cls = "bad", txt = "NO DATA";
    if (up && h.feed) {
      txt = h.feed + (h.fps ? " " + h.fps + "fps" : "") + (h.compute ? (/CPU|not installed/.test(h.compute) ? " CPU" : " GPU") : "")
          + (h.check ? " CHECK!" + h.check : "");
      cls = h.feed === "LIVE" ? "ok" : h.feed === "RESTARTING" || h.feed === "NO SIGNAL" ? "bad" : "warn";
    }
    pills.push(`<span class="pill ${cls}" title="${((h.compute || "") + (h.check_text ? " | " + h.check_text : "")).replace(/["<>]/g, "")}">${r.toUpperCase()} CAM ${txt}</span>`);
  }
  el.innerHTML = pills.join("");
}

function altClass(m) {
  if (m == null) return "";
  const ft = m * FT;
  return ft >= 25 ? "alt-bad" : ft >= 22 ? "alt-warn" : "alt-ok";
}

function makeMap(cfg) {
  const map = L.map("map", { zoomControl: true, attributionControl: false, maxZoom: cfg.max_zoom || 21 });
  L.tileLayer("/tiles/{z}/{x}/{y}.png", { maxZoom: cfg.max_zoom || 21, maxNativeZoom: 19 }).addTo(map);
  map.setView([12.9716, 77.5946], 4);
  return map;
}

function droneIcon(yaw) {
  return L.divIcon({ className: "", iconSize: [26, 26], iconAnchor: [13, 13],
    html: `<div class="drone-icon" style="transform:rotate(${yaw || 0}deg)">&#9650;</div>` });
}
const homeIcon = L.divIcon({ className: "home-icon", iconSize: [24, 24], iconAnchor: [12, 12], html: "H" });
function markerIcon(label) {
  const w = Math.max(22, 8 * String(label).length + 8);
  return L.divIcon({ className: "mk-icon", iconSize: [w, 20], iconAnchor: [w / 2, 10], html: label });
}

function syncMarkers(map, layer, list, onClick) {
  // Rebuild the marker layer only when the list changed.
  const key = JSON.stringify(list.map(m => [m.id, m.lat, m.lon, m.label]));
  if (layer._key === key) return;
  layer._key = key;
  layer.clearLayers();
  for (const m of list) {
    const mk = L.marker([m.lat, m.lon], { icon: markerIcon(m.label) }).addTo(layer);
    if (onClick) mk.on("click", () => onClick(m));
    mk.bindTooltip(`${m.label}<br>${m.lat.toFixed(6)}, ${m.lon.toFixed(6)}`);
  }
}

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  return r.json();
}

function camWatch(img, urlFn, healthFn) {
  // Keep an MJPEG <img> alive: reload if it errors or if the camera laptop restarted.
  let lastUrl = "", lastLoad = 0, lastStarted = null;
  const load = () => { const u = urlFn(); if (u) img.src = u + "?r=" + Date.now(); else img.removeAttribute("src"); };
  img.onerror = () => { setTimeout(load, 1000); };
  img.onload = () => { lastLoad = Date.now(); };
  setInterval(() => {
    const u = urlFn();
    const h = healthFn() || {};
    if (u !== lastUrl || (h.started && h.started !== lastStarted)) {
      lastUrl = u; lastStarted = h.started;
      load();
    }
  }, 1500);
}
