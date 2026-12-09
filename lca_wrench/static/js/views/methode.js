// Methode: the factors of the impact method chosen at the top. A method of the project is read-only and offers a
// copy; an own method (a copy, method_editor.py) is edited here: factors inline, flows and factors by location added
// or removed, name and unit, import and export of the factor list. Every change is a step of the undo history.
'use strict';
import { S, esc, sci, nf, api, explain, methodInfo, methodLabel, familyLabel, t } from '../core.js';
import { locale } from '../i18n.js';

export const ME_LIMIT = 400;

// the factor list of the current method, filtered (S.me.q), with the score of the product in the result (S.fu)
let asked = 0;
export async function loadMethode() {
  if (!S.method) return;
  const me = S.me = S.me || { q: '', limit: ME_LIMIT };
  const n = ++asked;
  const d = await api('/api/methods/factors', { method: S.method, q: me.q, limit: me.limit,
    fu: S.fu ? { id: S.fu.id, amount: S.fu.amount } : null });
  if (n !== asked) return;  // an answer for an older filter does not replace a newer one
  if (me.data && JSON.stringify(me.data.method) !== JSON.stringify(d.method)) { me.addLoc = null; me.renaming = false; me.report = null; }
  me.data = d;
}

const nameLabels = () => [t('Methode'), t('Kategorie'), t('Indikator')];

function headCard(d) {
  const me = S.me;
  const created = d.created ? new Date(d.created).toLocaleDateString(locale()) : '';
  const origin = d.own && d.origin ? `<p class="muted" style="font-size:13.5px;margin:0">${t('Kopie von «{name}»', { name: esc(d.origin.join(' · ')) })}${created ? ' · ' + t('angelegt am {date}', { date: esc(created) }) : ''}${d.origin_exists ? '' : ' · ' + t('das Original gibt es nicht mehr')}</p>` : '';
  const caution = d.caution ? `<div class="warnbox"><b>${d.caution.level === 'not_recommended' ? t('Nicht empfohlen') : t('Mit Vorsicht verwenden')}</b><span>${esc(d.caution.reason || '')}</span></div>` : '';
  const score = d.score && S.fu ? `<div class="row" style="align-items:flex-end;gap:14px"><div><span class="eyebrow">${t('Ergebnis für «{name}»', { name: esc(S.fu.name || '') })}</span>
      <div class="kpi" id="meScore"><span class="big">${sci(d.score.value)}</span><span class="u">${esc(d.unit_short)}</span></div></div>
      <button class="btn small" data-act="view" data-k="ergebnis">${t('Zum Ergebnis')}</button></div>` : '';
  const used = d.setups.length ? `<p class="muted" style="font-size:13.5px;margin:0">${t('Verwendet in den Rechnungen: {list}', { list: esc(d.setups.join(', ')) })}</p>` : '';
  const exp = `<span class="row" style="gap:6px"><span class="muted" style="font-size:13px">${t('Exportieren')}</span><button class="btn small" data-act="me-export" data-k="xlsx" title="${t('Die Faktoren als Excel-Datei im Format von bw2io (name, categories, amount) mit Datenbank und Code jedes Flusses')}">Excel</button><button class="btn small" data-act="me-export" data-k="csv">CSV</button></span>`;
  const actions = d.own
    ? `<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">
        <button class="btn small" data-act="me-rename" aria-expanded="${!!me.renaming}">${t('Name und Einheit …')}</button>
        <label class="btn small" style="cursor:pointer" title="${t('CSV oder Excel mit den Spalten amount (oder factor) und code mit database, oder name mit categories; location für einen Faktor nach Ort. Was nicht passt, wird aufgelistet.')}">${t('Faktoren importieren …')}<input type="file" id="meFile" accept=".csv,.txt,.xlsx" hidden></label>
        <select id="meMode" aria-label="${t('Art des Imports')}"><option value="replace" ${me.mode !== 'update' ? 'selected' : ''}>${t('Import ersetzt alle Faktoren')}</option><option value="update" ${me.mode === 'update' ? 'selected' : ''}>${t('Import ändert und ergänzt nur')}</option></select>
        ${exp}
        <button class="btn small danger" data-act="me-delete" style="margin-left:auto">${t('Methode löschen')}</button></div>`
    : `<div class="row" style="gap:8px;flex-wrap:wrap;align-items:center"><button class="btn primary" data-act="me-copy">${t('Zum Bearbeiten kopieren')}</button>
        <span class="muted" style="font-size:13.5px">${t('Diese Methode gehört zu den Daten des Projekts und bleibt, wie sie ist. Die Kopie ist eine eigene Methode, die sich hier bearbeiten lässt.')}</span>${exp}</div>`;
  const parts = d.method.length < 3 ? [...d.method, ''] : d.method;
  const rename = d.own && me.renaming ? `<form id="meRenameForm" class="row" style="gap:10px;align-items:flex-end;flex-wrap:wrap">
      ${parts.map((p, i) => `<label class="f">${nameLabels()[i] || t('Teil {n}', { n: i + 1 })}<input type="text" data-mname="${i}" value="${esc(p)}" style="width:${i ? 240 : 180}px"${i < 2 ? ' required' : ''}></label>`).join('')}
      <label class="f">${t('Einheit')}<input type="text" id="meUnit" value="${esc(d.unit)}" style="width:150px"></label>
      <button class="btn small primary" type="submit">${t('Speichern')}</button><button class="btn small" type="button" data-act="me-rename-cancel">${t('Abbrechen')}</button></form>` : '';
  return `<section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="justify-content:space-between;align-items:flex-end;gap:12px">
      <div style="min-width:0"><span class="eyebrow">${t('Wirkungsmethode')} · ${esc(familyLabel(d.family))}</span>
        <h2>${esc(methodLabel({ ...methodInfo(d.method), family: d.method[0], name: d.name }))}</h2></div>
      <div class="row" style="gap:6px"><span class="chip">${t('Einheit')}: ${esc(d.unit || '–')}</span>${d.own ? `<span class="chip acc">${t('eigene Methode')}</span>` : `<span class="chip">🔒 ${t('schreibgeschützt')}</span>`}</div>
    </div>
    ${origin}${caution}${used}${score}${actions}${rename}${reportBox()}
  </section>`;
}

// what an import took over, and the lines of the file that matched no flow
function reportBox() {
  const r = S.me.report;
  if (!r) return '';
  const why = { none: t('kein Stofffluss dieses Projekts'), several: t('mehrere Stoffflüsse passen'), number: t('keine Zahl als Faktor') };
  const rows = r.unmatched.map(x => `<tr><td class="num">${x.line}</td><td>${esc(x.name || x.code)}</td><td class="muted">${esc(x.categories)}</td><td>${why[x.reason] || esc(x.reason)}</td></tr>`).join('');
  return `<div class="${r.unmatched_count ? 'warnbox' : 'row muted'}" style="flex-direction:column;gap:6px" id="meReport">
    <span>${t('Import: {n} von {k} Zeilen übernommen; die Methode hat jetzt {rows} Faktoren.', { n: nf(r.matched), k: nf(r.lines), rows: nf(r.rows) })}${r.unmatched_count ? ' ' + t('{n} Zeilen passten nicht:', { n: nf(r.unmatched_count) }) : ''}
      <button class="linkbtn" data-act="me-report-close">${t('Schliessen')}</button></span>
    ${rows ? `<div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Zeile')}</th><th>${t('Stofffluss')}</th><th>${t('Kompartiment')}</th><th>${t('Grund')}</th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}
  </div>`;
}

function factorRows(d) {
  const me = S.me, own = d.own;
  return d.rows.map((r, i) => {
    const loc = r.location === null ? `<span class="muted">${t('normal')}</span>` : esc(r.location_label);
    const unc = r.uncertain ? ` <span class="chip" title="${t('Mit Unsicherheit. Eine Änderung ersetzt sie durch die eingegebene Zahl.')}">±</span>` : '';
    const factor = own ? `<input type="number" step="any" data-mf="${i}" value="${+r.factor.toPrecision(12)}" aria-label="${t('Faktor von {name}', { name: esc(r.name) })}${r.location === null ? '' : ' · ' + esc(r.location_label)}">${unc}`
      : `<span class="num">${sci(r.factor)}</span>${unc}`;
    const acts = !own ? '' : `<td class="nw">${r.location === null ? `<button class="linkbtn" data-act="me-loc" data-k="${i}" title="${t('Einen Faktor für ein Land oder eine Region hinzufügen')}">${t('+ Ort')}</button> ` : ''}<button class="iconbtn" data-act="me-del-row" data-k="${i}" aria-label="${r.location === null ? t('{name} aus der Methode entfernen', { name: esc(r.name) }) : t('Faktor für {loc} entfernen', { loc: esc(r.location_label) })}" title="${r.location === null ? t('Fluss entfernen, mit seinen Faktoren nach Ort') : t('Faktor für {loc} entfernen', { loc: esc(r.location_label) })}">×</button></td>`;
    const row = `<tr${r.location === null ? '' : ' class="sub"'}><td>${esc(r.name)}${r.missing ? ` <span class="chip hot">${t('Fluss fehlt im Projekt')}</span>` : ''}</td><td class="muted">${esc(r.categories)}</td><td class="muted">${esc(r.unit)}</td><td>${loc}</td><td class="nw">${factor}</td>${acts}</tr>`;
    const form = own && me.addLoc === i ? `<tr class="sub"><td colspan="3">${t('Faktor für einen Ort von «{name}»', { name: esc(r.name) })}</td>
      <td><input type="text" id="meLocCode" placeholder="${t('z.B. CH')}" style="width:110px" aria-label="${t('Ort')}"></td>
      <td><input type="number" step="any" id="meLocVal" value="${+r.factor.toPrecision(12)}" aria-label="${t('Faktor')}"></td>
      <td class="nw"><button class="btn small primary" data-act="me-loc-save">${t('Hinzufügen')}</button> <button class="iconbtn" data-act="me-loc-cancel" aria-label="${t('Abbrechen')}">×</button></td></tr>` : '';
    return row + form;
  }).join('');
}

export function vMethode() {
  const d = S.me?.data;
  if (!d) return `<p class="busy">${t('Lädt …')}</p>`;
  const me = S.me, rest = d.matched - d.offset - d.rows.length;
  return `${explain(d.own
    ? t('Eine <b>eigene Methode</b>: Jede Zahl lässt sich direkt ändern, jede Änderung ist sofort gerechnet und ein Schritt, der sich rückgängig machen lässt. «+ Stofffluss» fügt einen Fluss hinzu, «+ Ort» einen Faktor für ein Land, der für die Prozesse dort gilt. Rechnungen, die die Methode verwenden, rechnen gleich mit.')
    : t('Die <b>Faktoren</b> der gewählten Methode: pro Einheit eines Stoffflusses, mit Kompartiment, Einheit und Ort. Zum Ändern eine Kopie anlegen.'))}
  ${headCard(d)}
  <section class="card" style="display:flex;flex-direction:column;gap:10px">
    <div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap"><h3>${t('Faktoren · {n} Flüsse, {k} nach Ort', { n: nf(d.flows), k: nf(d.by_location) })}</h3>
      <div class="row" style="gap:8px"><input type="search" id="meQ" value="${esc(me.q)}" placeholder="${t('Filtern, z.B. carbon dioxide, CH')}" aria-label="${t('Faktoren filtern')}" style="width:260px;max-width:100%">
        ${d.own ? `<button class="btn small primary" data-act="me-add-flow">${t('+ Stofffluss')}</button>` : ''}</div></div>
    <div class="tblwrap"><table class="tbl" id="meTbl"><thead><tr><th>${t('Stofffluss')}</th><th>${t('Kompartiment')}</th><th>${t('Einheit')}</th><th>${t('Ort')}</th><th>${t('Faktor')} <span class="muted">(${esc(d.unit_short)} ${t('pro Einheit')})</span></th>${d.own ? '<th></th>' : ''}</tr></thead>
      <tbody>${factorRows(d) || `<tr><td colspan="6" class="empty">${t('Kein Faktor passt zum Filter.')}</td></tr>`}</tbody></table></div>
    ${rest > 0 ? `<div class="row" style="gap:10px"><span class="muted" style="font-size:13px">${t('{n} weitere. Filtere oder exportiere die Liste.', { n: nf(rest) })}</span><button class="btn small" data-act="me-more">${t('Weitere anzeigen')}</button></div>` : ''}
  </section>`;
}
