// A process's place on a map of the regionalization layer: a click or a search result sets the coordinates, the dialog
// names the spatial unit there (its id in the universal layer, country, ecoregion, watershed …) and, once the search at
// OpenStreetMap is allowed, the address there; «Apply» stores them with the process (lca_wrench_lat, lca_wrench_lon)
// or, when a model is copied to another location, with the copy. The map is drawn from the user's own loaded layer;
// only the search (the text typed, and the point for its address) goes to OpenStreetMap's Nominatim, once allowed.
'use strict';
import { S, $, api, esc, t } from './core.js';

const W = 960, H = 480;  // the map's pixels; the view keeps this 2:1 ratio (longitude and latitude in degrees)
const WORLD = [-180, -90, 180, 90];
let timer = null;

const span = v => [v[2] - v[0], v[3] - v[1]];
const clampView = ([w, s, e, n]) => {
  let dx = Math.min(360, Math.max(0.02, e - w)), dy = dx / 2;
  const cx = Math.min(180 - dx / 2, Math.max(-180 + dx / 2, (w + e) / 2)), cy = Math.min(90 - dy / 2, Math.max(-90 + dy / 2, (s + n) / 2));
  return [cx - dx / 2, cy - dy / 2, cx + dx / 2, cy + dy / 2];
};
const around = (lat, lon, dx) => clampView([lon - dx / 2, lat - dx / 4, lon + dx / 2, lat + dx / 4]);
const toPx = (lon, lat, v) => [(lon - v[0]) * W / (v[2] - v[0]), (v[3] - lat) * H / (v[3] - v[1])];
const color = code => { let h = 0; for (const c of code || '') h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h} 32% 78%)`; };
const fmt = x => (Math.round(x * 1e5) / 1e5).toString();

// a failed request (the server stopped, a refused search): said in the dialog, where a toast would be hidden behind it
function failed(e) {
  const el = $('plErr');
  if (el) { el.textContent = e?.message || String(e); el.hidden = false; } else console.error(e);
}
const failedNot = () => { const el = $('plErr'); if (el) el.hidden = true; };

// the search: by name, address or postcode at OpenStreetMap, once allowed
function searchHtml() {
  const p = S.place;
  if (!S.st.places?.online) {
    return `<div class="row" style="gap:8px;align-items:center;font-size:13px"><span class="muted">${t('Orte und Postleitzahlen suchen: Die Suche schickt den eingegebenen Text (und für die Adresse den Punkt) an OpenStreetMap (Nominatim). Sonst nichts.')}</span>
      <button class="btn small" data-act="pl-online">${t('Suche bei OpenStreetMap erlauben')}</button></div>`;
  }
  const res = p.results;
  const list = res == null ? '' : !res.length ? `<p class="muted" style="font-size:13px">${t('Kein Ort gefunden.')}</p>`
    : `<div class="reslist plres">${res.map((r, i) => `<button class="res" data-act="pl-result" data-k="${i}"><span>${esc(r.name)}</span><span class="meta">${esc([r.kind, r.postcode].filter(Boolean).join(' · '))}</span></button>`).join('')}</div>
      <p class="muted" style="font-size:11.5px;margin:0">${esc(p.attribution || '')}</p>`;
  return `<form id="plSearch" class="row" style="gap:8px"><input type="search" id="plQ" value="${esc(p.q || '')}" placeholder="${t('Ort, Adresse oder Postleitzahl, z.B. 8610 Uster')}" style="flex:1 1 240px" aria-label="${t('Ort suchen')}" autocomplete="off"><button class="btn" type="submit">${t('Suchen')}</button></form>${list}`;
}

export function placeHtml() {
  const p = S.place;
  const ready = S.st.regional?.layer?.ready;
  const title = p.mode === 'move' ? t('Neuer Ort für die Kopie: {name}', { name: esc(p.name) }) : t('Ort auf der Karte: {name}', { name: esc(p.name) });
  const head = `<div class="dlghead"><h2>${title}</h2><button class="iconbtn" data-act="dlg-close" aria-label="${t('Schliessen')}">×</button></div>
    <div id="plFind">${searchHtml()}</div>`;
  const coords = `<div class="row" style="gap:10px;align-items:flex-end;flex-wrap:wrap">
      <label class="f">${t('Breite')}<input type="number" id="plLat" step="any" min="-90" max="90" value="${p.lat ?? ''}" style="width:120px"></label>
      <label class="f">${t('Länge')}<input type="number" id="plLon" step="any" min="-180" max="180" value="${p.lon ?? ''}" style="width:120px"></label>
      <span class="muted" style="font-size:12.5px;padding-bottom:7px">WGS84</span></div>`;
  const buttons = `<div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap">
      <button class="btn" data-act="pl-clear" ${p.lat == null && p.had == null ? 'disabled' : ''}>${t('Koordinaten entfernen')}</button>
      <div class="row" style="gap:8px"><button class="btn" data-act="dlg-close">${t('Abbrechen')}</button><button class="btn primary" data-act="pl-apply">${t('Übernehmen')}</button></div></div>`;
  if (!ready) {
    return `${head}<p class="muted" style="font-size:13.5px">${t('Die Karte zeigt die Einheiten der Regionalisierungsschicht. Lade sie über einem Ergebnis mit «Schicht laden …»; ohne sie lassen sich die Koordinaten hier eintippen.')}</p>${coords}${buttons}`;
  }
  return `${head}
    <p class="muted" style="font-size:13px">${t('Klick setzt den Punkt. Mausrad oder + und − zoomen, Ziehen verschiebt die Karte.')}</p>
    <div class="plmap" id="plMap"><svg id="plSvg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${t('Karte')}"><g id="plLand"></g><g id="plSel"></g><g id="plMark"></g></svg>
      <div class="plzoom"><button class="iconbtn" data-act="pl-zoom" data-k="in" aria-label="${t('Hineinzoomen')}">+</button><button class="iconbtn" data-act="pl-zoom" data-k="out" aria-label="${t('Herauszoomen')}">−</button><button class="iconbtn" data-act="pl-zoom" data-k="world" aria-label="${t('Ganze Welt')}">⌂</button></div>
      <span class="plbusy muted" id="plBusy" hidden>${t('Lädt …')}</span></div>
    <p class="plerr" id="plErr" role="alert" hidden></p>
    ${coords}<div id="plInfo">${infoHtml()}</div>${buttons}`;
}

function infoHtml() {
  const p = S.place, u = p.unit;
  if (p.lat == null) return `<p class="muted" style="font-size:13px">${t('Noch kein Punkt gesetzt.')}</p>`;
  if (!u) return p.lost ? '' : `<p class="muted" style="font-size:13px">${p.looking ? t('Suche die Einheit …') : t('An diesem Punkt liegt keine Einheit der Schicht.')}</p>`;
  const row = (k, v) => v ? `<tr><td class="muted">${k}</td><td>${v}</td></tr>` : '';
  const country = u.country ? `${esc(u.country)}${u.country_name ? ` <span class="muted">${esc(u.country_name)}</span>` : ''}` : '';
  const setLoc = u.country && u.country !== p.location && p.mode !== 'move'
    ? `<label class="row" style="gap:6px;font-size:13.5px"><input type="checkbox" id="plSetLoc" ${p.setLoc ? 'checked' : ''}> ${t('Ort des Prozesses auf {code} setzen (jetzt {old})', { code: esc(u.country), old: esc(p.location || '–') })}</label>` : '';
  const a = p.address;
  const address = a ? esc([a.place, a.postcode, a.county, a.state].filter(Boolean).join(', ')) : '';
  return `<table class="tbl" style="font-size:13px"><tbody>
      ${row(t('Adresse (OpenStreetMap)'), address)}
      ${row(t('Einheit (OBJECTID)'), `<b>${esc(u.unit)}</b> <span class="muted">${Math.round(u.area_km2).toLocaleString()} km²${u.urban ? ' · ' + t('städtisch') : ''}</span>`)}
      ${row(t('Land'), country)}
      ${row(t('Ökoregion'), u.ecoregion ? `${esc(u.ecoregion)} <span class="muted">${esc(u.ecoregion_name || '')}</span>` : '')}
      ${row(t('Einzugsgebiet (BAS34S_ID)'), u.watershed ? esc(u.watershed) : '')}
      ${row(t('Meeres-Ökoregion'), u.marine ? `${esc(u.marine)} <span class="muted">${esc(u.marine_name || '')}</span>` : '')}
      ${row(t('Fanggebiet (FAO)'), u.fishing ? `${esc(u.fishing)} <span class="muted">${esc(u.fishing_name || '')}</span>` : '')}
    </tbody></table>${setLoc}`;
}

// after the dialog is drawn: the first view, the map, the events
export async function mountPlace() {
  const p = S.place;
  if (!S.st.regional?.layer?.ready) return;
  if (!p.view) {
    p.view = WORLD;
    if (p.lat != null && p.lon != null) p.view = around(p.lat, p.lon, 6);
    else if (p.location) {
      const b = await api(`/api/regional/bounds?code=${encodeURIComponent(p.location)}`).catch(() => null);
      if (b?.bounds) { const [w, s, e, n] = b.bounds, dx = Math.max(e - w, 2 * (n - s)) * 1.15; p.view = around((s + n) / 2, (w + e) / 2, dx); }
    }
  }
  wire();
  await loadMap();
  if (p.lat != null && !p.unit) await locate();
  drawPoint();
}

async function loadMap() {
  const p = S.place, v = p.view;
  $('plBusy')?.removeAttribute('hidden');
  try {
    const m = await api(`/api/regional/map?west=${v[0]}&south=${v[1]}&east=${v[2]}&north=${v[3]}&width=${W}&height=${H}`);
    if (S.place !== p || p.view !== v || !$('plLand')) return;  // a newer view or a closed dialog
    failedNot();
    const fine = span(v)[0] < 20;
    p.drawn = v; $('plLand').removeAttribute('transform');
    $('plLand').innerHTML = m.countries.map(c => `<path d="${c.d}" fill="${color(c.code)}" fill-rule="evenodd" stroke="${fine ? 'rgb(0 0 0 / .18)' : 'none'}" stroke-width="0.6" vector-effect="non-scaling-stroke"><title>${esc(c.code)}</title></path>`).join('');
    drawPoint();
  } catch (e) { if (S.place === p) failed(e); } finally { $('plBusy')?.setAttribute('hidden', ''); }
}

const later = () => { clearTimeout(timer); timer = setTimeout(loadMap, 180); };

function drawPoint() {
  const p = S.place, v = p.view;
  if (!$('plMark')) return;
  if (p.drawn && p.drawn !== v) {  // the drawn map moved and scaled to the new view until the new one arrives
    const k = span(p.drawn)[0] / span(v)[0], [tx, ty] = toPx(p.drawn[0], p.drawn[3], v);
    $('plLand').setAttribute('transform', `translate(${tx} ${ty}) scale(${k})`);
  }
  $('plSel').innerHTML = (p.outline || []).map(ring => `<path d="M${ring.map(([x, y]) => toPx(x, y, v).map(n => n.toFixed(1)).join(' ')).join('L')}Z" fill="rgb(14 107 90 / .18)" stroke="var(--accent)" stroke-width="1.6" vector-effect="non-scaling-stroke"/>`).join('');
  if (p.lat == null) { $('plMark').innerHTML = ''; return; }
  const [x, y] = toPx(p.lon, p.lat, v);
  $('plMark').innerHTML = `<circle cx="${x}" cy="${y}" r="6" fill="var(--hot)" stroke="#fff" stroke-width="2"/>`;
}

async function locate() {
  const p = S.place;
  p.looking = true; p.unit = null; p.outline = null;
  if ($('plInfo')) $('plInfo').innerHTML = infoHtml();
  try {
    const r = await api(`/api/regional/unit?lat=${p.lat}&lon=${p.lon}&outline=true`);
    if (S.place !== p) return;
    failedNot(); p.lost = false;
    p.unit = r.unit; p.outline = r.outline || null;
    // where a click or the coordinates (not a search result) set the point: its address, once the search is allowed
    if (S.st.places?.online && !p.address) {
      const at = [p.lat, p.lon];
      const a = await api(`/api/places/reverse?lat=${p.lat}&lon=${p.lon}`).catch(() => null);
      if (S.place === p && p.lat === at[0] && p.lon === at[1]) p.address = a?.address || null;
    }
  } catch (e) { p.lost = true; if (S.place === p) failed(e); } finally { p.looking = false; }
  if ($('plInfo')) $('plInfo').innerHTML = infoHtml();
  // without a choice yet, set the location to the point's country where it was empty, global or another place
  if (p.unit?.country && p.setLoc == null) {
    p.setLoc = !p.location || ['GLO', 'RoW'].includes(p.location) || p.location !== p.unit.country;
    if ($('plSetLoc')) $('plSetLoc').checked = p.setLoc;
  }
  drawPoint();
}

export async function search(q) {
  const p = S.place;
  p.q = q;
  if (!q.trim()) { p.results = null; $('plFind').innerHTML = searchHtml(); return; }
  let r;
  try { r = await api(`/api/places/search?q=${encodeURIComponent(q)}`); } catch (e) { if (S.place === p) failed(e); return; }
  if (S.place !== p) return;
  failedNot();
  p.results = r.results; p.attribution = r.attribution;
  $('plFind').innerHTML = searchHtml();
}

export async function pickResult(i) {
  const p = S.place, r = p.results?.[+i];
  if (!r) return;
  p.address = { place: r.place, postcode: r.postcode, county: r.county, state: r.state, country: r.country };
  p.view = around(r.lat, r.lon, 0.6); later();
  await setPoint(r.lat, r.lon, true);
}

export async function allowOnline() {
  let r;
  try { r = await api('/api/places/online', { enabled: true }); } catch (e) { failed(e); return; }
  S.st.places = { online: r.online };
  if ($('plFind')) $('plFind').innerHTML = searchHtml();
  $('plQ')?.focus();
}

export async function setPoint(lat, lon, keepAddress = false) {
  const p = S.place;
  if (!(Math.abs(lat) <= 90 && Math.abs(lon) <= 180)) return;
  if (!keepAddress) p.address = null;
  p.lat = +fmt(lat); p.lon = +fmt(lon);
  if ($('plLat')) { $('plLat').value = p.lat; $('plLon').value = p.lon; }
  const v = p.view;
  if (v && (p.lon < v[0] || p.lon > v[2] || p.lat < v[1] || p.lat > v[3])) { p.view = around(p.lat, p.lon, span(v)[0]); later(); }
  drawPoint();
  if (S.st.regional?.layer?.ready) await locate();
}

export function zoom(k, cx, cy) {
  const p = S.place, v = p.view;
  if (k === 'world') p.view = WORLD;
  else {
    const f = k === 'in' ? 0.5 : 2, [dx, dy] = span(v);
    const x = cx ?? (p.lat != null && p.lon >= v[0] && p.lon <= v[2] ? p.lon : (v[0] + v[2]) / 2);
    const y = cy ?? (p.lat != null && p.lat >= v[1] && p.lat <= v[3] ? p.lat : (v[1] + v[3]) / 2);
    // the point under the cursor stays where it is
    const fx = (x - v[0]) / dx, fy = (v[3] - y) / dy;
    const ndx = dx * f, ndy = dy * f;
    p.view = clampView([x - fx * ndx, y - (1 - fy) * ndy, x - fx * ndx + ndx, y - (1 - fy) * ndy + ndy]);
  }
  drawPoint(); later();
}

function lonLat(e) {
  const svg = $('plSvg'), r = svg.getBoundingClientRect(), v = S.place.view;
  const fx = (e.clientX - r.left) / r.width, fy = (e.clientY - r.top) / r.height;
  return [v[0] + fx * (v[2] - v[0]), v[3] - fy * (v[3] - v[1])];
}

function wire() {
  const svg = $('plSvg');
  if (!svg || svg.dataset.wired) return;
  svg.dataset.wired = '1';
  let drag = null;
  svg.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY, view: S.place.view, moved: false }; svg.setPointerCapture(e.pointerId); });
  svg.addEventListener('pointermove', e => {
    if (!drag) return;
    const r = svg.getBoundingClientRect(), [dx, dy] = span(drag.view);
    const mx = (e.clientX - drag.x) / r.width * dx, my = (e.clientY - drag.y) / r.height * dy;
    if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) > 4) drag.moved = true;
    if (!drag.moved) return;
    S.place.view = clampView([drag.view[0] - mx, drag.view[1] + my, drag.view[2] - mx, drag.view[3] + my]);
    drawPoint();
  });
  svg.addEventListener('pointerup', e => {
    if (!drag) return;
    const d = drag; drag = null;
    if (d.moved) { later(); return; }
    const [lon, lat] = lonLat(e);
    setPoint(lat, lon);
  });
  svg.addEventListener('wheel', e => { e.preventDefault(); const [lon, lat] = lonLat(e); zoom(e.deltaY < 0 ? 'in' : 'out', lon, lat); }, { passive: false });
}
