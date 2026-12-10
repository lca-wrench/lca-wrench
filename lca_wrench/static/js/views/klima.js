// Klima über Zeit: the greenhouse gases of a result in the year they happen, with the timing of the models' exchanges;
// radiative forcing per year, cumulative forcing and dynamic GWP, compared with the static result (climate_time.py).
'use strict';
import { S, esc, nf, sci, signedPct, explain, methodInfo, methodLabel, familyLabel, mKey, api, t } from '../core.js';

// the climate methods of the project in kg CO2-eq: the current method if it is one, else the recommended one
export const climateMethods = () => S.st.methods.filter(m => m.topic === 'climate' && /co2/i.test(m.unit || ''));
function pickDefault(ms) {
  const cur = ms.find(m => mKey(m.id) === mKey(S.method));
  if (cur) return cur;
  const gwp100 = m => /gwp\s?100/i.test(m.name) && !/fossil|biogenic|land use|luluc/i.test(m.name);
  return ms.find(m => m.family === 'Werkbank') || ms.find(gwp100) || ms[0];
}

const ctKey = c => JSON.stringify([S.fu.id, S.fu.amount, c.method, c.horizon, c.fixed, c.start, S.st.journal.length,
  S.st.changes.length, S.st.completion?.enabled, S.st.flowmap?.enabled]);
export async function loadClimate() {
  const c = S.ct, ms = climateMethods();
  if (!ms.length) return;
  if (!c.method || !ms.some(m => mKey(m.id) === mKey(c.method))) c.method = pickDefault(ms).id;
  if (!c.start) c.start = new Date().getFullYear();
  const k = ctKey(c);
  if ((c.res && c.res._key === k) || (c.error && c.errorKey === k)) return;
  c.error = null;
  try {
    const r = await api('/api/climate-time', { id: S.fu.id, amount: S.fu.amount, method: c.method, horizon: c.horizon, fixed: c.fixed, start_year: c.start });
    if (k !== ctKey(c)) return;  // another choice meanwhile: its own call shows it
    c.res = r; c.res._key = k;
  } catch (e) { c.res = null; c.error = e.message; c.errorKey = k; }
}

// ---------- charts: one value per year, the years along x ----------
const FAM = ['CO2', 'CH4', 'N2O', 'other'];
const famName = f => f === 'other' ? t('andere Gase') : f.replace('2', '₂').replace('4', '₄');
const W = 760, L = 78, R = 16, T = 26, B = 30, PH = 190;
function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw)), m = raw / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}
function yAxis(lo, hi) {
  if (!(hi > lo)) { lo = Math.min(lo, 0); hi = lo === 0 && hi === 0 ? 1 : Math.max(hi, 0) || Math.abs(lo); }
  const step = niceStep((hi - lo) / 4);
  lo = Math.floor(lo / step + 1e-9) * step; hi = Math.ceil(hi / step - 1e-9) * step;
  const ticks = []; for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  return { lo, hi, ticks };
}
// series [{fam, values}]; bars: stacked bars (positive and negative apart), else lines; total: a line over all
function timeChart({ x0, n, series, total, bars, unit, aria, end }) {
  const pw = W - L - R, H = T + PH + B, slot = pw / Math.max(n, 1);
  let lo = 0, hi = 0;
  for (let i = 0; i < n; i++) {
    if (bars) {
      let p = 0, q = 0; for (const s of series) { const v = s.values[i] || 0; if (v > 0) p += v; else q += v; }
      hi = Math.max(hi, p); lo = Math.min(lo, q);
    } else for (const v of [...series.map(s => s.values[i] || 0), total ? total[i] : 0]) { hi = Math.max(hi, v); lo = Math.min(lo, v); }
  }
  const ax = yAxis(lo, hi), Y = v => T + (ax.hi - v) / (ax.hi - ax.lo || 1) * PH, X = i => L + (i + 0.5) * slot;
  const grid = ax.ticks.map(v => `<line class="${v === 0 ? 'ct-zero' : 'ct-grid'}" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="m" x="${L - 8}" y="${Y(v) + 4}" text-anchor="end">${sci(v)}</text>`).join('');
  const xs = niceStep(Math.max(1, n / 8)), xt = [];
  for (let y = Math.ceil(x0 / xs) * xs; y < x0 + n; y += xs) xt.push(y);
  const xgrid = xt.map(y => `<text class="m" x="${X(y - x0)}" y="${H - B + 17}" text-anchor="middle">${y}</text>`).join('');
  let marks = '';
  if (bars) {
    const w = Math.max(1, slot * (n > 60 ? 1 : 0.8));
    for (let i = 0; i < n; i++) {
      let p = 0, q = 0;
      for (const s of series) {
        const v = s.values[i] || 0; if (!v) continue;
        const a = v > 0 ? p : q, b = a + v; if (v > 0) p = b; else q = b;
        marks += `<rect class="ct-f-${s.fam}" x="${(X(i) - w / 2).toFixed(2)}" y="${Math.min(Y(a), Y(b)).toFixed(2)}" width="${w.toFixed(2)}" height="${Math.max(0.5, Math.abs(Y(a) - Y(b))).toFixed(2)}"/>`;
      }
    }
  } else {
    const line = vals => 'M' + Array.from({ length: n }, (_, i) => `${X(i).toFixed(1)} ${Y(vals[i] || 0).toFixed(1)}`).join('L');
    marks = series.map(s => `<path class="ct-line ct-f-${s.fam}" d="${line(s.values)}"/>`).join('')
      + (total ? `<path class="ct-line ct-total" d="${line(total)}"/>` : '');
  }
  const endMark = end !== undefined && end > 0 && end < n ? `<line class="ct-end" x1="${L + end * slot}" x2="${L + end * slot}" y1="${T}" y2="${T + PH}"><title>${t('Endjahr {y}', { y: x0 + end })}</title></line>` : '';
  // hovering a year shows its numbers
  const sum = i => total ? total[i] : series.reduce((a, s) => a + (s.values[i] || 0), 0);
  const hits = Array.from({ length: n }, (_, i) => {
    const parts = series.filter(s => s.values[i]).map(s => `${famName(s.fam)}: ${sci(s.values[i])}`).join(' · ');
    return `<rect class="ct-hit" x="${(L + i * slot).toFixed(2)}" y="${T}" width="${slot.toFixed(2)}" height="${PH}"><title>${x0 + i}: ${sci(sum(i))} ${esc(unit)}${parts ? ` (${parts})` : ''}</title></rect>`;
  }).join('');
  return `<svg class="fit ctchart" style="max-width:${W}px" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">${grid}${xgrid}${marks}${endMark}${hits}<text class="m" x="${L - 8}" y="12" text-anchor="end">${esc(unit)}</text></svg>`;
}
const legend = (fams, total) => `<div class="row ctkey">${fams.map(f => `<span class="ct-f-${f}"><i></i>${famName(f)}</span>`).join('')}${total ? `<span class="ct-total"><i></i>${t('Summe')}</span>` : ''}</div>`;

// ---------- the tab ----------
export function tKlima() {
  const c = S.ct, r = c.res, ms = climateMethods();
  const intro = explain(t('<b>Klima über Zeit</b>: Die Treibhausgase bleiben in dem Jahr, in dem sie entstehen. Die eigenen Modelle verteilen sie mit den Zeitpunkten ihrer Flüsse (Spalte «Zeitpunkt» im Datenblatt, z.B. Nutzung über 20 Jahre, Entsorgung nach 50 Jahren); die Hintergrunddaten zählen im Jahr des Einkaufs. Daraus folgen der Strahlungsantrieb Jahr für Jahr (IPCC AR6, Paket dynamic_characterization) und das dynamische GWP: mit festem Endjahr zählen späte Emissionen weniger, mit dem Horizont pro Emission gleich viel wie statisch.'));
  if (!ms.length) return intro + `<p class="empty">${t('In diesem Projekt gibt es keine Klimamethode in kg CO2-eq.')}</p>`;
  const cur = ms.find(m => mKey(m.id) === mKey(c.method)) || pickDefault(ms);
  const controls = `<section class="card row" style="gap:12px;align-items:flex-end">
    <label class="f" style="flex:1 1 260px;min-width:0">${t('Klimamethode (statisch)')}<select id="ctM">${ms.map(m => `<option value="${esc(mKey(m.id))}" ${m === cur ? 'selected' : ''}>${esc(familyLabel(m.family))} · ${esc(methodLabel(m))}</option>`).join('')}</select></label>
    <label class="f">${t('Zeithorizont (Jahre)')}<input type="number" id="ctH" min="1" max="500" step="1" value="${c.horizon}" style="width:90px"></label>
    <label class="f" title="${t('Das Jahr des Einkaufs: hier beginnt die Zeitachse')}">${t('Startjahr')}<input type="number" id="ctY" min="1800" max="2500" step="1" value="${c.start || ''}" style="width:90px"></label>
    <div class="seg" role="group" aria-label="${t('Zeithorizont')}"><button data-act="ct-mode" data-k="fixed" aria-pressed="${c.fixed}" title="${t('Alle Emissionen zählen bis zum selben Endjahr (Startjahr + Horizont): spätere Emissionen wirken kürzer')}">${t('festes Endjahr')}</button><button data-act="ct-mode" data-k="emission" aria-pressed="${!c.fixed}" title="${t('Jede Emission zählt ihre eigenen Horizont-Jahre, wie das statische GWP')}">${t('pro Emission')}</button></div>
  </section>`;
  if (c.error) return intro + controls + `<div class="warnbox"><b>${t('Hinweis')}</b><span>${esc(c.error)}</span></div>`;
  if (!r) return intro + controls + `<p class="busy">${t('Rechne …')}</p>`;
  const u = esc(r.method_unit), co2 = 'kg CO2-eq';
  const delta = v => r.static ? `<span class="chip" title="${t('Unterschied zum statischen Ergebnis')}">${signedPct(v / r.static - 1)}</span>` : '';
  const kpi = (label, v, unit, extra = '', main = false) => `<div class="ctkpi${main ? ' main' : ''}"><span class="eyebrow">${label}</span><div class="kpi"><span class="big">${sci(v)}</span><span class="u">${unit}</span>${extra}</div></div>`;
  const kpis = `<div class="row ctkpis">
    ${kpi(t('Statisch · {m}', { m: esc(methodLabel(methodInfo(r.method))) }), r.static, u)}
    ${kpi(t('Dynamisch bis {y}', { y: r.start_year + r.horizon }), r.gwp_fixed, co2, delta(r.gwp_fixed), r.fixed)}
    ${kpi(t('Dynamisch, {h} Jahre pro Emission', { h: r.horizon }), r.gwp_emission, co2, delta(r.gwp_emission), !r.fixed)}</div>`;
  const facts = `<div class="row" style="gap:6px">${r.timed ? `<span class="chip acc">${r.timed === 1 ? t('1 Fluss mit Zeitpunkt') : t('{n} Flüsse mit Zeitpunkt', { n: nf(r.timed) })}</span>` : ''}<span class="chip">${t('Emissionen {a} bis {b}', { a: r.start_year, b: r.last_year })}</span><span class="chip" title="${t('Zeit für die Rechnung')}">${nf(r.seconds * 1000)} ms</span></div>`;
  const notes = [...r.notes];
  if (!r.timed) notes.unshift(t('Noch keine Zeitpunkte: alles geschieht im Startjahr. Zeitpunkte legst du im Datenblatt eines eigenen Modells fest, in der Spalte «Zeitpunkt».'));
  if (r.fixed && r.last_year >= r.start_year + r.horizon) notes.push(t('Emissionen ab {y} liegen nach dem Endjahr und zählen im dynamischen GWP mit festem Endjahr nicht.', { y: r.start_year + r.horizon }));
  const lost = { n: nf(r.uncovered_count), v: sci(r.static - r.covered), u };
  if (r.uncovered_count) notes.push(r.uncovered_count === 1 ? t('1 Fluss der Methode hat in IPCC AR6 keine Funktion über die Zeit und fehlt im dynamischen Ergebnis: {v} {u} des statischen Ergebnisses (Liste unten).', lost)
    : t('{n} Flüsse der Methode haben in IPCC AR6 keine Funktion über die Zeit und fehlen im dynamischen Ergebnis: {v} {u} des statischen Ergebnisses (Liste unten).', lost));
  const fams = FAM.filter(f => r.emissions[f].some(Boolean) || r.forcing[f].some(Boolean));
  const ser = obj => fams.map(f => ({ fam: f, values: obj[f] }));
  const charts = `<section class="card" style="display:flex;flex-direction:column;gap:10px">
      <h3>${t('Emissionen pro Jahr')}</h3><p class="muted" style="font-size:13px">${t('Mit den Faktoren der statischen Methode ({u}); die Summe aller Jahre ist das statische Ergebnis.', { u })}</p>
      <div class="gwrap">${timeChart({ x0: r.start_year, n: r.years, series: ser(r.emissions), bars: true, unit: r.method_unit, aria: t('Emissionen pro Jahr'), end: r.fixed ? r.horizon : undefined })}</div>${legend(fams, false)}
    </section>
    <section class="card" style="display:flex;flex-direction:column;gap:10px">
      <h3>${t('Strahlungsantrieb')}</h3><p class="muted" style="font-size:13px">${t('Zusätzlicher Strahlungsantrieb in jedem Jahr, im Mittel über das Jahr und die Erdoberfläche (W/m²).')}</p>
      <div class="gwrap">${timeChart({ x0: r.start_year, n: r.forcing_total.length, series: ser(r.forcing), total: fams.length > 1 ? r.forcing_total : null, unit: 'W/m²', aria: t('Strahlungsantrieb pro Jahr') })}</div>${legend(fams, fams.length > 1)}
    </section>
    <section class="card" style="display:flex;flex-direction:column;gap:10px">
      <h3>${t('Kumulierter Strahlungsantrieb')}</h3><p class="muted" style="font-size:13px">${t('Summe bis zu jedem Jahr (W·a/m²). Am Ende, geteilt durch das AGWP von 1 kg CO₂ ({a} W·a/m²), ergibt sie das dynamische GWP.', { a: sci(r.agwp_co2) })}</p>
      <div class="gwrap">${timeChart({ x0: r.start_year, n: r.cumulative.length, series: [], total: r.cumulative, unit: 'W·a/m²', aria: t('Kumulierter Strahlungsantrieb') })}</div>
    </section>`;
  const td = v => `<td class="num nw" style="text-align:right">${v}</td>`;
  const gases = `<section class="card" style="display:flex;flex-direction:column;gap:10px"><h3>${t('Nach Gas')}</h3>
    <div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Gas')}</th><th style="text-align:right">${t('Flüsse')}</th><th style="text-align:right">${t('Menge (kg)')}</th><th style="text-align:right">${t('Statisch')}<br><span class="muted" style="font-weight:400">${u}</span></th><th style="text-align:right" title="${t('Jede Emission mit ihren eigenen Horizont-Jahren: das GWP von IPCC AR6')}">${t('{h} Jahre pro Emission', { h: r.horizon })}<br><span class="muted" style="font-weight:400">${co2}</span></th><th style="text-align:right">${t('Bis {y}', { y: r.start_year + r.horizon })}<br><span class="muted" style="font-weight:400">${co2}</span></th></tr></thead>
    <tbody>${r.gases.map(g => `<tr><td><span class="ctdot ct-f-${g.family}"></span>${esc(g.name)}</td>${td(nf(g.flows))}${td(sci(g.amount))}${td(sci(g.static))}${td(sci(g.gwp))}${td(sci(g.dynamic))}</tr>`).join('') || `<tr><td colspan="6" class="muted">${t('Keine Treibhausgase.')}</td></tr>`}</tbody></table></div>
    ${r.uncovered.length ? `<details><summary class="muted" style="font-size:13.5px;cursor:pointer">${t('Ohne Funktion über die Zeit · {n}', { n: nf(r.uncovered_count) })}</summary><div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Stoff')}</th><th style="text-align:right">${t('Menge (kg)')}</th><th style="text-align:right">${t('Statisch')} (${u})</th></tr></thead><tbody>${r.uncovered.map(x => `<tr><td>${esc(x.name)} <span class="muted">${esc(x.categories)}</span></td>${td(sci(x.amount))}${td(sci(x.static))}</tr>`).join('')}</tbody></table></div></details>` : ''}
  </section>`;
  return intro + controls + `<section class="card" style="display:flex;flex-direction:column;gap:12px">${kpis}${facts}
    ${notes.length ? `<ul class="muted" style="font-size:13px;margin:0;padding-left:18px;display:flex;flex-direction:column;gap:4px">${notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}</section>` + charts + gases;
}
