// A process's place on a map of the regionalization layer: a click sets the coordinates, the dialog names the spatial
// unit there (its id in the universal layer, country, ecoregion, watershed …), and «Apply» stores them with the
// process (lca_wrench_lat, lca_wrench_lon). The map is drawn from the user's own loaded layer, so it needs no network.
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

export function placeHtml() {
  const p = S.place;
  const ready = S.st.regional?.layer?.ready;
  const head = `<div class="dlghead"><h2>${t('Ort auf der Karte: {name}', { name: esc(p.name) })}</h2><button class="iconbtn" data-act="dlg-close" aria-label="${t('Schliessen')}">×</button></div>`;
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
    ${coords}<div id="plInfo">${infoHtml()}</div>${buttons}`;
}

function infoHtml() {
  const p = S.place, u = p.unit;
  if (p.lat == null) return `<p class="muted" style="font-size:13px">${t('Noch kein Punkt gesetzt.')}</p>`;
  if (!u) return `<p class="muted" style="font-size:13px">${p.looking ? t('Suche die Einheit …') : t('An diesem Punkt liegt keine Einheit der Schicht.')}</p>`;
  const row = (k, v) => v ? `<tr><td class="muted">${k}</td><td>${v}</td></tr>` : '';
  const country = u.country ? `${esc(u.country)}${u.country_name ? ` <span class="muted">${esc(u.country_name)}</span>` : ''}` : '';
  const setLoc = u.country && u.country !== p.location
    ? `<label class="row" style="gap:6px;font-size:13.5px"><input type="checkbox" id="plSetLoc" ${p.setLoc ? 'checked' : ''}> ${t('Ort des Prozesses auf {code} setzen (jetzt {old})', { code: esc(u.country), old: esc(p.location || '–') })}</label>` : '';
  return `<table class="tbl" style="font-size:13px"><tbody>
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
    const fine = span(v)[0] < 20;
    p.drawn = v; $('plLand').removeAttribute('transform');
    $('plLand').innerHTML = m.countries.map(c => `<path d="${c.d}" fill="${color(c.code)}" fill-rule="evenodd" stroke="${fine ? 'rgb(0 0 0 / .18)' : 'none'}" stroke-width="0.6" vector-effect="non-scaling-stroke"><title>${esc(c.code)}</title></path>`).join('');
    drawPoint();
  } finally { $('plBusy')?.setAttribute('hidden', ''); }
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
    p.unit = r.unit; p.outline = r.outline || null;
  } finally { p.looking = false; }
  if ($('plInfo')) $('plInfo').innerHTML = infoHtml();
  drawPoint();
}

export async function setPoint(lat, lon) {
  const p = S.place;
  if (!(Math.abs(lat) <= 90 && Math.abs(lon) <= 180)) return;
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
