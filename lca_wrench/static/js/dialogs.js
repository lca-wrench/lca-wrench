// Modal dialogs: search picker, method picker, target chooser, new project / import.
'use strict';
import { S, $, api, esc, mKey, methodLabel, familyLabel, familySections, RES_SYMBOL, resolutionText, ensureResolution, isModelDb, spellingNote, unitGroups, compartments, nf, nMethods, t } from './core.js';
import { locList } from './views/daten.js';
import { placeHtml, mountPlace } from './place.js';

let onPick = null;
let onChoose = null;
let onConfirm = null;

// amountLabel: what the number next to the search is (default «Menge»; a factor when a flow is added to a method)
export function openPicker({ kind, title, hint, withAmount = true, amountLabel = null, pick }) {
  S.picker = { kind, title, hint, withAmount, amountLabel, q: '', loc: '', unit: '', comp: '', results: [], amount: 1 };
  S.mpicker = null; S.chooser = null; S.confirm = null; onPick = pick;
  renderDialog(); showDlg(); setTimeout(() => $('pkQ')?.focus(), 30);
  // the unit and compartment lists come from the data
  if (!S.sopts && S.st?.databases?.length) api('/api/search/options').then(o => { S.sopts = o; if (S.picker) { const q = $('pkQ')?.value; renderDialog(); if (q != null) $('pkQ').value = q; } }).catch(() => {});
}
export function openMethodPicker(selected, apply) {
  S.mpicker = { sel: new Set(selected.map(mKey)), q: '', open: new Set() };
  S.picker = null; S.chooser = null; S.confirm = null; onPick = apply;
  renderDialog(); showDlg(); setTimeout(() => $('mpQ')?.focus(), 30);
}
export function openChooser({ title, text, options, newLabel, newPlaceholder, choose }) {
  S.chooser = { title, text, options, newLabel, newPlaceholder };
  S.picker = null; S.mpicker = null; S.confirm = null; onChoose = choose;
  renderDialog(); showDlg();
}
// a question with one action; while the action runs the dialog says so and cannot be closed
// alt/altRun: an optional second choice (e.g. «open the original anyway» next to «make a test copy»)
let onAlt = null;
// danger: something is deleted for good; the red button, and the focus starts on "Cancel" (Enter does not delete)
// busy: what the dialog says while it runs (default: a copy that takes minutes); body: more below the question (lists)
export function openConfirm({ title, text, ok, run, alt, altRun, danger = false, busy = null, body = '' }) {
  S.confirm = { title, text, ok, alt, danger, busy, body, running: false };
  S.picker = S.mpicker = S.chooser = null; onConfirm = run; onAlt = altRun || null;
  renderDialog(); showDlg();
}
// run may return a function: it runs once the dialog is closed (e.g. another dialog with the result)
export async function confirmed() {
  if (!onConfirm || !S.confirm || S.confirm.running) return;
  S.confirm.running = true; renderDialog();
  let next;
  try { next = await onConfirm(); } finally { closeDialog(); }
  if (typeof next === 'function') await next();
}
// a message with one button that closes it
export function openInfo({ title, text, body = '' }) {
  S.confirm = { title, text, body, ok: t('Schliessen'), info: true, running: false };
  S.picker = S.mpicker = S.chooser = null; onConfirm = onAlt = null;
  renderDialog(); showDlg();
}
export async function confirmedAlt() {
  if (!onAlt || !S.confirm || S.confirm.running) return;
  S.confirm.running = true; renderDialog();
  try { await onAlt(); } finally { closeDialog(); }
}
export const picked = (item, amount) => onPick && onPick(item, amount);
export const chosen = (value, isNew) => onChoose && onChoose(value, isNew);
export const methodsApplied = () => onPick && onPick(S.st.methods.filter(m => S.mpicker.sel.has(mKey(m.id))).map(m => m.id));

// new project: empty, or with data (BAFU 2026, ecoinvent with an account or from files); while importing, its steps
export function openNewProject(np) {
  S.newp = np; S.picker = S.mpicker = S.chooser = S.confirm = null;
  renderDialog(); showDlg(); setTimeout(() => $('nprjName')?.focus(), 30);
}

// a process's place on the map of the regionalization layer (place.js); mode "move": the new place of a copy,
// "new": the place of a process not created yet (kept with its form)
export function openPlacePicker(a, mode = 'process') {
  const pl = a.place || {};
  S.place = { mode, id: a.id, name: a.name, location: a.location || '', lat: pl.lat ?? null, lon: pl.lon ?? null, had: pl.lat ?? null,
    setLoc: null, unit: null, outline: null, view: null, drawn: null, address: null, q: '', results: null };
  S.picker = S.mpicker = S.chooser = S.confirm = S.newp = null;
  renderDialog(); showDlg();
}

// open data for regionalized assessment (opendata.py): download on request, or the link for one to get by hand
export function openOpenData(cat) {
  S.odata = cat; S.picker = S.mpicker = S.chooser = S.confirm = S.newp = S.place = null;
  renderDialog(); showDlg();
}

// ecoinvent's methods as bw2io ships them, written into the open project (lcia_methods.py); the single-score families
// not yet in the project are ticked
const LCIA_DEFAULT = ['ReCiPe 2016 v1.03, endpoint (H)', 'Ecological Scarcity 2021', 'EPS 2020d'];
export function openLcia(cat) {
  const free = new Set(cat.families.filter(f => !f.state).map(f => f.family));
  S.lcia = { ...cat, sel: new Set(LCIA_DEFAULT.filter(f => free.has(f))), noLt: false, result: null, busy: false };
  S.picker = S.mpicker = S.chooser = S.confirm = S.newp = S.place = S.odata = null;
  renderDialog(); showDlg();
}

function showDlg() { const d = $('dlg'); if (!d.open) d.showModal(); }
export function closeDialog() { const d = $('dlg'); if (d.open) d.close(); d.removeAttribute('role'); S.picker = S.mpicker = S.chooser = S.confirm = S.newp = S.place = S.odata = S.lcia = null; onPick = onChoose = onConfirm = onAlt = null; }

export function renderDialog() {
  const body = $('dlgBody');
  if (S.picker) body.innerHTML = pickerHtml();
  else if (S.mpicker) body.innerHTML = methodHtml();
  else if (S.chooser) body.innerHTML = chooserHtml();
  else if (S.confirm) body.innerHTML = confirmHtml();
  else if (S.newp) body.innerHTML = newProjectHtml();
  else if (S.place) { body.innerHTML = placeHtml(); mountPlace(); }
  else if (S.odata) body.innerHTML = opendataHtml();
  else if (S.lcia) body.innerHTML = lciaHtml();
  // screen readers announce the dialog by its heading and, for a question, its text
  const d = $('dlg'), h = body.querySelector('h2'), p = body.querySelector('.dlgtext');
  if (h) { h.id = 'dlgTitle'; d.setAttribute('aria-labelledby', 'dlgTitle'); } else d.removeAttribute('aria-labelledby');
  if (p) { p.id = 'dlgText'; d.setAttribute('aria-describedby', 'dlgText'); } else d.removeAttribute('aria-describedby');
  if (S.confirm?.danger) d.setAttribute('role', 'alertdialog'); else d.removeAttribute('role');
}

const mb = n => { const v = n / 1048576; return (v >= 10 ? Math.round(v) : v.toFixed(1)) + ' MB'; };

function opendataHtml() {
  const c = S.odata, job = c.job?.state === 'läuft' ? c.job : null;
  const what = {
    layer: t('Die Einheiten der Welt (Länder, Einzugsgebiete, Ökoregionen …), die jede Tabelle nach räumlicher Einheit und die Karte brauchen.'),
    pm: t('Gesundheitsschäden durch Feinstaub (PM2.5, SO2, NOx, NH3) je Einheit der Schicht und Emissionshöhe: drei Methoden.'),
    landuse: t('Landnutzung und Biodiversität je Ökoregion: vier Methoden. Version 1.0.1 mit den korrigierten Faktoren der Umwandlung.'),
    glam: t('Jede Wirkungskategorie von GLAM mit Elementarflüssen: nach Land, wo GLAM regionalisiert (Versauerung, Eutrophierung, Feinstaub, Wasser, Landnutzung), sonst global.'),
    sitedata: t('LC-IMPACT 1.3 (Landnutzung, Versauerung, Eutrophierung, Feinstaub, Ozonbildung, Wasser, Toxizität nach Zone) und AWARE 2.0 je Einheit der Schicht, mit den Länderfaktoren der Methoden: 17 Methoden. Gelesen werden nur diese Spalten; die Zip-Datei enthält auch AWARE 1.2 und GLAM ohne angegebene Lizenz.'),
    aware: t('Wasserknappheit je Einzugsgebiet: die Methode AWARE 1.2; ihre Faktoren gelten auch für die Wassernutzung von EF 3.1.') };
  // a job of several ("Download all"): each of its sources loaded, failed, under way or waiting
  const failed = id => job?.failed?.find(f => f.id === id);
  const state = x => job && job.source === x.id
    ? `<progress max="${job.total}" value="${job.done}"></progress> ${esc(job.phase)}`
    : job?.finished?.includes(x.id) ? t('heruntergeladen und geladen')
      : failed(x.id) ? `<span class="plerr">${t('Fehlgeschlagen: {error}', { error: esc(failed(x.id).error) })}</span>`
        : job?.queue?.includes(x.id) ? t('wartet')
          : x.downloaded ? t('heruntergeladen und geladen am {date}', { date: esc(x.downloaded) })
            : x.loaded ? t('geladen (aus einer eigenen Datei)') : '';
  const rows = c.sources.map(x => `<div class="odrow"><div><b>${esc(x.title)}</b><br><span class="muted">${esc(x.cite)} · ${esc(x.licence)} · ${x.doi ? `<a href="https://doi.org/${esc(x.doi)}" target="_blank" rel="noopener">doi:${esc(x.doi)}</a>` : `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.url.replace(/^https:\/\//, ''))}</a>`} · ${mb(x.size)}${x.files.length > 1 ? ' · ' + t('{n} Dateien', { n: x.files.length }) : ''}</span>
      <br>${what[x.id] || ''}<div class="muted" style="font-size:13px">${state(x)}</div></div>
      <button class="btn small" data-act="odata-download" data-k="${esc(x.id)}" ${job ? 'disabled' : ''}>${x.loaded ? t('Erneut herunterladen') : t('Herunterladen und laden')}</button></div>`).join('');
  const missing = c.sources.filter(x => !x.loaded);
  const all = job?.queue
    ? `<div class="row" style="gap:8px;font-size:13.5px;margin:8px 0 0"><progress style="flex:0 0 160px" max="${job.all_total}" value="${job.all_done}"></progress><span>${t('Lädt {i} von {n}: {title}', { i: job.queue.indexOf(job.source) + 1, n: job.queue.length, title: esc(c.sources.find(x => x.id === job.source)?.title || job.source) })}</span></div>`
    : missing.length > 1 ? `<div class="row" style="justify-content:flex-end;margin:8px 0 0"><button class="btn small primary" data-act="odata-download-all" ${job ? 'disabled' : ''} title="${t('Lädt die noch fehlenden Daten der Reihe nach herunter, die Regionalisierungsschicht zuerst, und lädt jede wie einzeln. Was schon geladen ist, bleibt.')}">${t('Alle fehlenden herunterladen und laden ({size})', { size: mb(missing.reduce((a, x) => a + x.size, 0)) })}</button></div>` : '';
  const why = { unclear: t('Ob die Datei weitergegeben werden darf, ist nicht angegeben: von Hand herunterladen.'),
    'on-request': t('Auf Anfrage bei den Entwicklern von GLAM.') };
  const load = { glam: t('Laden mit «GLAM (Excel) …».'),
    regional: t('Laden im Ergebnis einer Methode zu Wasser, Landnutzung, Versauerung oder Eutrophierung: «Länderfaktoren aus der EF-3.1-Datei laden …».') };
  const manual = c.manual.map(x => `<div class="odrow"><div><b>${esc(x.title)}</b><br><span class="muted">${esc(x.cite)} · ${esc(x.file)}</span><br>${why[x.why] || ''} ${load[x.load] || ''}</div>
      <a class="btn small" href="${esc(x.url)}" target="_blank" rel="noopener">${t('Seite öffnen')}</a></div>`).join('');
  const err = c.job?.state === 'fehler' ? `<p class="plerr">${esc(c.job.error || '')}</p>` : '';
  return `<div class="dlghead"><h2>${t('Offene Daten für regionalisierte Bewertungen')}</h2>${closeBtn()}</div>
    <p class="muted" style="margin:0;font-size:13.5px">${t('LCA Wrench lädt diese Daten auf Wunsch von dort herunter, wo sie veröffentlicht sind, prüft jede Datei gegen Grösse und Prüfsumme und lädt sie wie eine selbst gewählte Datei. Gesendet wird nur die Anfrage nach der Datei. Die Methoden kommen ins offene Projekt, in andere mit «… in dieses Projekt übernehmen».')}</p>
    ${all}${err}<div class="reslist">${rows}</div>
    <div class="eyebrow" style="margin:12px 0 4px">${t('Von Hand holen')}</div><div class="reslist">${manual}</div>`;
}

const closeBtn = () => `<button class="iconbtn" data-act="dlg-close" aria-label="${t('Schliessen')}">×</button>`;

function lciaHtml() {
  const c = S.lcia;
  const pct = (a, b) => b ? Math.round(100 * a / b) + ' %' : '–';
  const row = f => {
    const other = f.state === 'other';
    const state = f.state === 'written' ? t('in diesem Projekt') : other ? t('schon im Projekt, aus einer anderen Quelle') : '';
    return `<div class="odrow" style="align-items:center"><label class="row" style="gap:8px;flex-wrap:nowrap;cursor:${other ? 'default' : 'pointer'}">
      <input type="checkbox" data-lcia="${esc(f.family)}" ${c.sel.has(f.family) ? 'checked' : ''} ${other || c.busy ? 'disabled' : ''}>
      <span><b>${esc(f.family)}</b> <span class="muted">· ${nMethods(f.methods)}${state ? ' · ' + state : ''}</span></span></label>
      ${f.state === 'written' ? `<button class="linkbtn" data-act="lcia-remove" data-k="${esc(f.family)}" ${c.busy ? 'disabled' : ''}>${t('entfernen')}</button>` : ''}</div>`;
  };
  const shown = c.families.filter(f => c.noLt || !f.no_lt || c.sel.has(f.family) || f.state === 'written');
  const single = shown.filter(f => f.single), rest = shown.filter(f => !f.single);
  const done = c.result ? Object.entries(c.result.families) : [];
  const result = done.length ? `<div class="reslist" style="margin:8px 0 0;font-size:13.5px">${done.map(([fam, r]) =>
    `<div>${t('{family}: {methods} geschrieben, {share} ihrer Faktoren mit einem Stofffluss dieses Projekts', { family: esc(fam), methods: nMethods(r.methods), share: pct(r.found, r.factors) })}${r.empty ? ' · ' + t('{n} ohne Stofffluss im Projekt', { n: nf(r.empty) }) : ''}</div>`).join('')}</div>` : '';
  return `<div class="dlghead"><h2>${t('Gängige Methoden ins Projekt holen')}</h2>${closeBtn()}</div>
    <p class="muted dlgtext" style="margin:0;font-size:13.5px">${t('Die Methoden, wie ecoinvent sie umsetzt (Version 3.9, mit Brightway installiert): ReCiPe 2016, ökologische Knappheit 2021 (UBP), EPS 2020d, IMPACT 2002+, CML, USEtox und weitere. LCA Wrench schreibt sie auf die Stoffflüsse dieses Projekts, auf die Liste von EF 3.1 (BAFU 2026) über die Zuordnung der Flüsse. Mit BAFU 2026 geprüft: ecoinvents EF 3.1 so übertragen ergibt in 12 von 16 Kategorien dasselbe wie EF 3.1 von sentier, bei der Toxizität 90 bis 97 % davon. Bei der Wassernutzung zählt ecoinvent das verdunstete Wasser; BAFU 2026 erfasst davon nur einen Teil.')}</p>
    ${result}
    <div class="eyebrow" style="margin:12px 0 4px">${t('Mit Einzelwert')}</div><div class="reslist">${single.map(row).join('')}</div>
    <div class="eyebrow" style="margin:12px 0 4px">${t('Weitere Methoden')}</div><div class="reslist">${rest.map(row).join('')}</div>
    <div class="row" style="justify-content:space-between;gap:8px;margin:12px 0 0;flex-wrap:wrap">
      <label class="row" style="gap:6px;font-size:13.5px"><input type="checkbox" id="lciaNoLt" ${c.noLt ? 'checked' : ''}> ${t('Auch die Varianten ohne Langzeitemissionen («no LT»)')}</label>
      <button class="btn primary" data-act="lcia-write" ${c.sel.size && !c.busy ? '' : 'disabled'}>${c.busy ? t('Schreibt …') : t('In dieses Projekt schreiben ({n})', { n: c.sel.size })}</button></div>`;
}

function pickerHtml() {
  const p = S.picker;
  const list = p.results.length ? spellingNote(p.results) + p.results.map((r, i) => `<button class="res" data-act="pk-pick" data-k="${i}"><span>${esc(r.name)}</span><span class="meta">${p.kind === 'flow' ? esc(r.categories) + ' · ' : esc(r.location) + (r.region ? ` <span class="chip">${t('statt {loc}', { loc: esc(r.region) })}</span>` : '') + ' · '}${esc(r.unit)}${isModelDb(r.database) ? ' · ' + t('Modell') : ''}${r.waste ? ` <span class="chip hot">${t('Abfallbehandlung: Menge negativ')}</span>` : ''}</span>${r.comment ? `<span class="rdesc" title="${esc(r.comment)}">${esc(r.comment)}</span>` : ''}</button>`).join('')
    : `<p class="empty">${p.q ? t('Kein Treffer. Versuch einen englischen Begriff.') : p.kind === 'flow' ? t('Suche nach einem Stoff, z.B. «carbon dioxide», «CO2», «PM2.5» oder «Lachgas». Tippfehler werden korrigiert.') : t('Suche nach einem Prozess, z.B. «steel», «electricity» oder «transport».')}</p>`;
  return `<div class="dlghead"><h2>${esc(p.title)}</h2>${closeBtn()}</div>
    ${p.hint ? `<p class="muted" style="font-size:13.5px">${p.hint}</p>` : ''}
    <form id="pkForm" class="row" style="gap:8px">
      <input type="search" id="pkQ" value="${esc(p.q)}" placeholder="${p.kind === 'flow' ? t('z.B. carbon dioxide') : t('z.B. steel')}" style="flex:1 1 220px" aria-label="${t('Suchen')}">
      ${p.kind === 'flow'
        ? `<select id="pkComp" aria-label="${t('Kompartiment')}"><option value="">${t('Alle Kompartimente')}</option>${Object.entries(compartments()).filter(([k]) => !S.sopts || (S.sopts.compartments || []).includes(k)).map(([k, l]) => `<option value="${k}" ${k === p.comp ? 'selected' : ''}>${l}</option>`).join('')}</select>`
        : `<input type="text" id="pkLoc" list="pkLocList" value="${esc(p.loc || '')}" placeholder="${t('Ort')}" style="width:130px" aria-label="${t('Ort')}" autocomplete="off">${locList('pkLocList')}`}
      <select id="pkUnit" aria-label="${t('Einheit')}"><option value="">${t('Alle Einheiten')}</option>${Object.entries(unitGroups()).filter(([k]) => !S.sopts || (p.kind === 'flow' ? S.sopts.flow_units || [] : S.sopts.units).includes(k)).map(([k, l]) => `<option value="${k}" ${k === p.unit ? 'selected' : ''}>${l}</option>`).join('')}</select>
      ${p.withAmount ? `<label class="f" style="flex-direction:row;align-items:center;gap:6px">${p.amountLabel ? esc(p.amountLabel) : t('Menge')}<input type="number" id="pkAmt" step="any" value="${p.amount}"></label>` : ''}
      <button class="btn primary" type="submit">${t('Suchen')}</button>
    </form>
    <div class="reslist pklist">${list}</div>`;
}

// the method picker again once the resolutions came, the filter field keeping its focus and caret
export function refreshPicker() {
  if (!S.mpicker) return;
  const pos = document.activeElement?.id === 'mpQ' ? document.activeElement.selectionStart : null;
  renderDialog();
  if (pos !== null) { const box = $('mpQ'); box?.focus(); box?.setSelectionRange(pos, pos); }
}

function methodHtml() {
  const mp = S.mpicker, shown = [];
  const q = mp.q.trim().toLowerCase();
  const fams = [...new Set(S.st.methods.map(m => m.family))].sort((a, b) => a === 'Werkbank' ? -1 : b === 'Werkbank' ? 1 : a.localeCompare(b));
  const group = f => {
    const ms = S.st.methods.filter(m => m.family === f && (!q || (m.family + ' ' + m.name).toLowerCase().includes(q)));
    if (!ms.length) return '';
    const nSel = ms.filter(m => mp.sel.has(mKey(m.id))).length;
    const open = q || mp.open.has(f) || f === 'Werkbank' || fams.length < 4;
    if (open) shown.push(...ms);
    return `<details class="mfam" ${open ? 'open' : ''} data-fam="${esc(f)}"><summary><span>${esc(familyLabel(f))}</span><span class="muted">${nSel}/${ms.length}</span>
      <button class="linkbtn" data-act="mp-all" data-k="${esc(f)}">${nSel === ms.length ? t('keine') : t('alle')}</button></summary>
      ${ms.map(m => `<label class="mrow"><input type="checkbox" data-mp='${esc(mKey(m.id))}' ${mp.sel.has(mKey(m.id)) ? 'checked' : ''}> <span>${esc(methodLabel(m))}</span> <span class="muted">${esc(m.unit)}</span>${S.res?.[mKey(m.id)] ? ` <span title="${esc(resolutionText(S.res[mKey(m.id)]))}">${RES_SYMBOL[S.res[mKey(m.id)].level]}</span>` : ''}</label>`).join('')}</details>`;
  };
  // standard methods, then those with a single score, the regionalized and the own ones as sections of their own
  const head = label => `<div class="eyebrow" style="margin:10px 0 4px">${esc(label)}</div>`, sections = familySections(fams);
  const groups = sections.length ? sections.map(([label, fs]) => head(label) + fs.map(group).join('')).join('') : fams.map(group).join('');
  ensureResolution(shown, refreshPicker);  // the symbols of the families shown open
  return `<div class="dlghead"><h2>${t('Wirkungsmethoden wählen')}</h2>${closeBtn()}</div>
    <input type="search" id="mpQ" value="${esc(mp.q)}" placeholder="${t('Filtern, z.B. climate, water')}" aria-label="${t('Methoden filtern')}">
    <div class="mlist">${groups || `<p class="empty">${t('Keine Methode passt.')}</p>`}</div>
    <div class="row" style="justify-content:space-between"><span class="muted">${t('{n} gewählt', { n: mp.sel.size })}</span><div class="row" style="gap:8px"><button class="btn" data-act="dlg-close">${t('Abbrechen')}</button><button class="btn primary" data-act="mp-apply">${t('Übernehmen')}</button></div></div>`;
}

function chooserHtml() {
  const c = S.chooser;
  return `<div class="dlghead"><h2>${esc(c.title)}</h2>${closeBtn()}</div>
    ${c.text ? `<p class="muted" style="font-size:14px">${c.text}</p>` : ''}
    ${c.options.length ? `<div class="reslist">${c.options.map(o => `<button class="res" data-act="ch-pick" data-k="${esc(o.value)}"><span>${esc(o.label)}</span>${o.meta ? `<span class="meta">${esc(o.meta)}</span>` : ''}</button>`).join('')}</div>` : ''}
    ${c.newLabel ? `<form id="chNewForm" class="row" style="gap:8px"><input type="text" id="chNew" required maxlength="120" placeholder="${esc(c.newPlaceholder || '')}" style="flex:1 1 220px" aria-label="${esc(c.newLabel)}"><button class="btn primary" type="submit">${esc(c.newLabel)}</button></form>` : ''}`;
}

function confirmHtml() {
  const c = S.confirm;
  return `<div class="dlghead"><h2>${esc(c.title)}</h2>${c.running ? '' : closeBtn()}</div>
    <p class="dlgtext" style="font-size:14px">${c.text}</p>${c.body || ''}
    ${c.running ? `<p class="busy" role="status">${c.busy || t('Läuft … das kann einige Minuten dauern. Bitte dieses Fenster offen lassen.')}</p>`
      : c.info ? `<div class="row" style="justify-content:flex-end"><button class="btn primary" data-act="dlg-close" autofocus>${esc(c.ok)}</button></div>`
      : `<div class="row" style="justify-content:flex-end;gap:8px"><button class="btn" data-act="dlg-close" ${c.danger ? 'autofocus' : ''}>${t('Abbrechen')}</button>${c.alt ? `<button class="btn" data-act="confirm-alt">${esc(c.alt)}</button>` : ''}<button class="btn ${c.danger ? 'danger' : 'primary'}" data-act="confirm-ok">${esc(c.ok)}</button></div>`}`;
}

function newProjectHtml() {
  const n = S.newp, o = n.opts;
  const title = n.add ? t('Datenbank zu «{name}» hinzufügen', { name: esc(n.target) })
    : n.target ? t('Daten in «{name}» importieren', { name: esc(n.target) }) : t('Neues Projekt');
  const j = n.job;
  if (j) {
    const running = j.state === 'läuft';
    return `<div class="dlghead"><h2>${title}</h2>${running ? '' : closeBtn()}</div>
      ${running ? `<p class="busy" role="status">${esc(j.phase)} <span class="num">${j.seconds} s</span></p>
        <p class="muted" style="font-size:13.5px">${['premise', 'premise-setup', 'exiobase', 'rex'].includes(j.source)
          ? t('Das läuft in einem eigenen Prozess. Du kannst dieses Fenster schliessen und weiterarbeiten; die neuen Datenbanken erscheinen, wenn es fertig ist. premise braucht 15 bis 60 Minuten, EXIOBASE 10 bis 30, REX 15 bis 40.')
          : t('Bitte dieses Fenster offen lassen. Solange der Import läuft, wartet LCA Wrench mit allem anderen. ecoinvent braucht 10 bis 30 Minuten.')}</p>
        ${['premise', 'premise-setup', 'exiobase', 'rex'].includes(j.source) ? `<div class="row" style="justify-content:flex-end"><button class="btn" data-act="dlg-close">${t('Im Hintergrund weiterlaufen lassen')}</button></div>` : ''}`
      : `<div class="warnbox" role="alert"><b>${t('Der Import ist fehlgeschlagen.')}</b><span>${esc(j.error)}</span></div>
        <p class="muted" style="font-size:13.5px">${t('Was der Import angelegt hatte, ist wieder entfernt. Die Datei lca-wrench.log im Ordner von LCA Wrench enthält die Einzelheiten.')}</p>
        <div class="row" style="justify-content:flex-end;gap:8px"><button class="btn" data-act="dlg-close">${t('Schliessen')}</button><button class="btn primary" data-act="np-back">${t('Zurück')}</button></div>`}`;
  }
  const src = (v, label, hint, ok = true) => `<label class="npsrc${ok ? '' : ' off'}"><input type="radio" name="nprjSrc" data-np="source" value="${v}" ${n.source === v ? 'checked' : ''} ${ok ? '' : 'disabled'}><span><b>${label}</b><span class="muted">${hint}</span></span></label>`;
  const ver = `<label class="f">${t('Version')}${n.versions ? `<select data-np="version">${n.versions.map(v => `<option ${v === n.version ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>`
    : `<input type="text" data-np="version" value="${esc(n.version)}" placeholder="3.10" style="width:90px">`}</label>`;
  const sm = `<label class="f">${t('Systemmodell')}<select data-np="system_model">${o.system_models.map(m => `<option value="${m}" ${m === n.system_model ? 'selected' : ''}>${m}</option>`).join('')}</select></label>`;
  let detail = '';
  if (n.source === 'ecoinvent-account') {
    detail = `<p class="muted" style="font-size:13.5px">${t('Mit dem eigenen Konto von ecoinvent.org, wie im Activity Browser. Benutzername und Passwort gehen nur an ecoinvent.')}${o.ecoinvent_login ? ' ' + t('Leer lassen, um die auf diesem Rechner gespeicherte Anmeldung von «{user}» zu nehmen.', { user: esc(o.ecoinvent_login) }) : ''}</p>
      <div class="row" style="gap:8px;align-items:flex-end;flex-wrap:wrap">
        <label class="f">${t('Benutzername')}<input type="text" data-np="username" value="${esc(n.username)}" autocomplete="username"></label>
        <label class="f">${t('Passwort')}<input type="password" data-np="password" value="${esc(n.password)}" autocomplete="current-password"></label>
        <button class="btn small" type="button" data-act="np-login">${t('Anmelden und Versionen zeigen')}</button></div>
      <div class="row" style="gap:8px;align-items:flex-end">${ver}${sm}</div>
      <label class="row" style="gap:6px;font-size:13.5px"><input type="checkbox" data-np="remember" ${n.remember ? 'checked' : ''}> ${t('Anmeldung auf diesem Rechner speichern (wie der Activity Browser)')}</label>`;
  } else if (n.source === 'ecoinvent-files') {
    detail = `<p class="muted" style="font-size:13.5px">${t('Die Dateien, die du von ecoinvent.org heruntergeladen hast. Pfad einfügen: im Finder die Datei wählen und ⌥⌘C, unter Windows Shift + Rechtsklick → «Als Pfad kopieren».')}</p>
      <label class="f">${t('ecoSpold02-Datei (.7z) oder ausgepackter Ordner')}<input type="text" data-np="lci_path" data-np-guess="1" value="${esc(n.lci_path)}" placeholder="ecoinvent 3.10_cutoff_ecoSpold02.7z"></label>
      <label class="f">${t('LCIA-Datei für die Wirkungsmethoden (.7z oder .xlsx, freiwillig)')}<input type="text" data-np="lcia_path" value="${esc(n.lcia_path)}" placeholder="ecoinvent 3.10_LCIA_implementation.7z"></label>
      <div class="row" style="gap:8px;align-items:flex-end">${ver}${sm}</div>`;
  } else if (n.source === 'premise') {
    detail = premiseHtml(n, o);
  } else if (n.source === 'exiobase') {
    detail = exiobaseHtml(n, o);
  } else if (n.source === 'rex') {
    detail = rexHtml(n, o);
  } else if (n.source === 'hestia') {
    detail = hestiaHtml(n, o);
  } else if (n.source === 'bafu2026') {
    detail = `<p class="muted" style="font-size:13.5px">${t('Die Ökoinventare der Bundesverwaltung (BAFU:2026, 11’947 Prozesse) mit den 25 Wirkungskategorien von EF 3.1, geladen mit sentier-brightway (ca. 36 MB von github.com, jede Datei mit Prüfsumme). Etwa eine Minute. Quelle: Ökoinventare der Bundesverwaltung, BAFU:2026.')}</p>`;
  }
  return `<div class="dlghead"><h2>${title}</h2>${closeBtn()}</div>
    <form id="nprjForm" style="display:flex;flex-direction:column;gap:12px">
      ${n.target ? '' : `<label class="f">${t('Name des Projekts')}<input type="text" id="nprjName" data-np="name" value="${esc(n.name)}" maxlength="100" required></label>`}
      <fieldset class="npsrcs"><legend class="eyebrow">${t('Inhalt')}</legend>
        ${n.target ? '' : src('empty', t('Leer'), t('Ein leeres Brightway-Projekt. Daten lassen sich später importieren.'))}
        ${src('bafu2026', t('BAFU 2026 mit EF 3.1'), t('Frei verfügbar, etwa eine Minute'), o.bafu2026)}
        ${src('ecoinvent-account', t('ecoinvent mit Konto'), t('Herunterladen mit deiner Anmeldung bei ecoinvent, 10 bis 30 Minuten'), o.ecoinvent)}
        ${src('ecoinvent-files', t('ecoinvent aus Dateien'), t('Von ecoinvent.org heruntergeladene Dateien, 10 bis 30 Minuten'), o.ecoinvent)}
        ${n.add ? src('premise', t('Zukunftsszenario mit premise'), t('ecoinvent des Projekts für ein Jahr und einen Klimapfad umgerechnet, 15 bis 60 Minuten'), true) : ''}
        ${n.add ? src('exiobase', t('EXIOBASE (Input-Output)'), t('Die Weltwirtschaft in 49 Regionen und 9800 Sektoren, in Euro, 10 bis 30 Minuten'), true) : ''}
        ${n.add ? src('rex', t('REX (aufgelöstes EXIOBASE)'), t('189 Länder, 163 Branchen und neun Indikatoren, 2006 bis 2015, in Euro; 4 bis 5 GB, 15 bis 40 Minuten'), o.rex) : ''}
        ${n.add ? src('hestia', t('HESTIA: Ackerkulturen nach Land'), o.hestia ? t('Aggregierte Daten von HESTIA auf BAFU 2026, aus einer vorbereiteten Datei; etwa eine Minute')
          : (o.hestia_links || []).length ? t('Aggregierte Daten von HESTIA, verknüpft mit {name}; etwa eine Minute', { name: esc(o.hestia_links.join(', ')) })
            : t('Braucht BAFU 2026 oder ein ecoinvent, mit dem LCA Wrench HESTIA verknüpfen kann'), !!o.hestia || !!(o.hestia_links || []).length) : ''}
      </fieldset>
      ${detail}
      <div class="row" style="justify-content:flex-end;gap:8px"><button class="btn" type="button" data-act="dlg-close">${t('Abbrechen')}</button>${n.source === 'premise' && !o.premise ? '' : `<button class="btn primary" type="submit">${n.source === 'empty' ? t('Anlegen') : n.source === 'premise' ? t('Szenarien rechnen') : t('Importieren')}</button>`}</div>
    </form>`;
}

// the pathway to start with: the current-policies one of SSP2 where there is one
function premisePathway(paths) {
  return ['SSP2-NPi', 'SSP2-M', 'SSP2-L'].find(p => paths.includes(p)) || paths[0] || '';
}

function premiseHtml(n, o) {
  const intro = `<p class="muted" style="font-size:13.5px">${t('premise rechnet eine ecoinvent-Datenbank des Projekts in die Zukunft um, entlang eines Szenarios eines integrierten Bewertungsmodells (IAM): Strommix und Kraftwerke, Stahl, Zement, Treibstoffe, Verkehr und mehr. Jedes Jahr wird eine eigene Datenbank; welche gerechnet wird, wählst du danach unter Start. Quelle: github.com/polca/premise.')}</p>`;
  if (!o.premise) {
    return `${intro}<div class="warnbox"><b>${t('premise ist noch nicht eingerichtet')}</b><span>${t('premise braucht ältere Versionen einiger Pakete als LCA Wrench und bekommt darum eine eigene Python-Umgebung neben der App (einmalig, etwa 1 GB, einige Minuten, aus dem Internet).')}</span></div>
      <div class="row"><button class="btn primary" type="button" data-act="np-premise-setup" ${o.premise_setup ? '' : 'disabled'}>${t('premise einrichten')}</button></div>`;
  }
  const c = o.premise, srcs = o.premise_sources || [];
  if (!srcs.length) return `${intro}<div class="warnbox"><b>${t('Kein ecoinvent im Projekt')}</b><span>${t('premise braucht eine ecoinvent-Datenbank (Version {v}, cut-off oder consequential) in diesem Projekt. Füge zuerst ecoinvent hinzu.', { v: esc((c.ei_versions || []).join(', ')) })}</span></div>`;
  const sel = (key, list, label, attrs = '') => `<label class="f">${label}<select data-np="${key}" ${attrs}>${list.map(v => `<option ${v === n[key] ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>`;
  const ok = srcs.filter(x => (c.ei_versions || []).includes(x.version));
  // only the pairs of model and pathway whose scenario file premise can get (null: archive not reachable, all of them)
  const av = o.premise_available;
  const models = av ? (c.models || []).filter(m => (av[m] || []).length) : (c.models || []);
  if (!models.includes(n.model)) n.model = models[0] || '';
  const paths = av ? (av[n.model] || []) : (c.pathways || []);
  if (!paths.includes(n.pathway)) n.pathway = premisePathway(paths);
  return `${intro}
    <div class="row" style="gap:8px;align-items:flex-end;flex-wrap:wrap">
      <label class="f">${t('Ausgangsdaten')}<select data-np="source_db">${srcs.map(x => `<option value="${esc(x.name)}" ${x.name === n.source_db ? 'selected' : ''} ${(c.ei_versions || []).includes(x.version) ? '' : 'disabled'}>${esc(x.name)}</option>`).join('')}</select></label>
      ${sel('model', models, t('Modell (IAM)'), 'data-np-render="1"')}${sel('pathway', paths, t('Pfad'))}
      <label class="f">${t('Jahre')}<input type="text" data-np="years" value="${esc(n.years)}" placeholder="2030, 2050" style="width:120px"></label>
    </div>
    <p class="muted" style="font-size:12.5px">${av ? t('Angeboten sind die Pfade, deren Szenariodaten es für das gewählte Modell im Archiv von premise {v} gibt.', { v: esc(c.version || '') })
      : t('Das Archiv der Szenariodaten bei Zenodo war nicht erreichbar. Nicht jeden Pfad gibt es für jedes Modell.')}</p>
    ${ok.length < srcs.length ? `<p class="muted" style="font-size:12.5px">${t('premise {v} verarbeitet ecoinvent {list}.', { v: esc(c.version || ''), list: esc((c.ei_versions || []).join(', ')) })}</p>` : ''}
    <label class="f">${t('Schlüssel für die Szenariodaten')}<input type="password" data-np="key" value="${esc(n.key)}" autocomplete="off" placeholder="${o.premise_key ? t('gespeichert, leer lassen') : ''}"></label>
    <p class="muted" style="font-size:12.5px">${t('Die Szenariodaten von premise sind verschlüsselt. Den Schlüssel geben die Autoren von premise kostenlos ab (siehe github.com/polca/premise, «Get a key»). Er geht nur an premise auf diesem Rechner.')}</p>
    <label class="row" style="gap:6px;font-size:13.5px"><input type="checkbox" data-np="remember" ${n.remember ? 'checked' : ''}> ${t('Schlüssel auf diesem Rechner speichern')}</label>`;
}

// a file chosen in the browser is for the kind of data it was chosen for: a table (EXIOBASE, REX) or HESTIA's file
export const uploadFits = n => !!n.upload && (n.upload.source === 'hestia') === (n.source === 'hestia');

// the EXIOBASE file chosen in the browser: copying (with progress), copied, or none
export function exioPick(n) {
  const u = uploadFits(n) ? n.upload : null;
  if (!u) return `<span class="muted">${t('Keine Datei gewählt')}</span>`;
  const mb = nf(Math.max(1, Math.round(u.size / 1048576)));
  return u.busy ? `<span class="muted">${t('Kopiere «{name}» ({mb} MB) … {p} %', { name: esc(u.name), mb, p: u.p || 0 })}</span>`
    : `<b>${esc(u.name)}</b> <span class="muted">· ${t('{mb} MB, bereit', { mb })}</span>`;
}

// a downloaded file: "Choose file …" (copied to the server, with progress) or its path typed in; folder: an unpacked
// folder will do too
function fileBlock(n, label, example, accept = '.zip', folder = true) {
  return `<div style="display:flex;flex-direction:column;gap:6px;font-size:12.5px;color:var(--muted)"><span>${label}</span>
        <div class="row" style="gap:10px;align-items:center;flex-wrap:wrap">
          <label class="btn small" style="cursor:pointer" title="${t('Ein Browser gibt den Pfad einer Datei nicht weiter: LCA Wrench kopiert sie in einen temporären Ordner und löscht die Kopie nach dem Import.')}">${t('Datei wählen …')}<input type="file" id="exioFile" accept="${accept}" hidden></label>
          <span id="exioPick" style="font-size:13px;color:var(--fg)">${exioPick(n)}</span>
        </div>
        <input type="text" data-np="path" value="${esc(n.path)}" aria-label="${folder ? t('Pfad der Datei oder des ausgepackten Ordners') : t('Pfad der Datei')}" placeholder="${t('oder den Pfad eingeben, z. B. {path}', { path: example })}">
        <span class="muted" style="font-size:12.5px">${folder ? t('Pfad einfügen: im Finder die Datei oder den Ordner wählen und ⌥⌘C, unter Windows Shift + Rechtsklick → «Als Pfad kopieren».') : t('Pfad einfügen: im Finder die Datei wählen und ⌥⌘C, unter Windows Shift + Rechtsklick → «Als Pfad kopieren».')}</span>
      </div>`;
}

const rex3 = n => n.rex_version === 'rex3';
const rexYears = (o, n = {}) => (rex3(n) ? o.rex3_years : o.rex_years) || [rex3(n) ? 2022 : 2015];
export const rexYear = (n, o) => { const ys = rexYears(o, n); return ys.includes(+n.rex_year) ? +n.rex_year : ys[ys.length - 1]; };
// the open LCI and social extension: REX3, the year it is made for (a file: the server checks its year)
export const rexExtension = (n, o) => rex3(n) && !!n.rex_ext && (n.exio_mode === 'file' || rexYear(n, o) === (o.rex_extension_year || 2022));

function rexHtml(n, o) {
  const local = n.exio_mode === 'file';
  const v3 = rex3(n);
  const extYear = o.rex_extension_year || 2022;
  const extOffered = v3 && (local || rexYear(n, o) === extYear);
  const ext = extOffered && !!n.rex_ext;
  const sizes = v3 ? o.rex3_sizes : o.rex_sizes;
  return `<p class="muted" style="font-size:13.5px">${t('REX (Cabernard & Pfister 2021) löst EXIOBASE in 189 Länder auf, mit neun Indikatoren je Sektor statt Emissionen: Materialentnahme, Klimawandel, Gesundheitsschäden durch Feinstaub, Wasserstress, Biodiversitätsverlust durch Landnutzung, Wertschöpfung, Arbeitskräfte, Blauwasserverbrauch und Landfläche. Die Tabelle ist zu gross, um sie wie EXIOBASE zu rechnen: der Import berechnet einmal den Fussabdruck jedes Sektors und speichert seine wichtigsten Inputs (je mindestens 1 % eines Fussabdrucks) und den Rest der Lieferkette als einen Wert je Indikator. Jeder Sektor ergibt so genau den Fussabdruck von REX. Der Import braucht etwa 3 GB Arbeitsspeicher und 11 GB freien Speicherplatz (6 GB mit einer heruntergeladenen Datei).')}</p>
    <div class="row" style="gap:14px;font-size:13.5px">
      <label class="row" style="gap:6px"><input type="radio" name="rexVersion" data-np="rex_version" data-np-render="1" value="rex1" ${v3 ? '' : 'checked'}> ${t('REX (2006 bis 2015)')}</label>
      <label class="row" style="gap:6px"><input type="radio" name="rexVersion" data-np="rex_version" data-np-render="1" value="rex3" ${v3 ? 'checked' : ''}> ${t('REX3 (1995 bis 2022)')}</label>
    </div>
    <div class="row" style="gap:14px;font-size:13.5px">
      <label class="row" style="gap:6px"><input type="radio" name="exioMode" data-np="exio_mode" data-np-render="1" value="download" ${local ? '' : 'checked'}> ${t('Herunterladen von Zenodo')}</label>
      <label class="row" style="gap:6px"><input type="radio" name="exioMode" data-np="exio_mode" data-np-render="1" value="file" ${local ? 'checked' : ''}> ${t('Heruntergeladene Datei oder Ordner')}</label>
    </div>
    ${local ? (v3 ? fileBlock(n, t('Datei REX3_2022.zip oder ausgepackter Ordner'), '~/Downloads/REX3_2022.zip') : fileBlock(n, t('Datei Year_2015_RMRIO.zip oder ausgepackter Ordner'), '~/Downloads/Year_2015_RMRIO.zip')) : ''}
    <div class="row" style="gap:8px;align-items:flex-end;flex-wrap:wrap">
      ${local ? '' : `<label class="f">${t('Jahr')}<select data-np="rex_year" data-np-render="1">${rexYears(o, n).slice().reverse().map(y => `<option value="${y}" ${y === rexYear(n, o) ? 'selected' : ''}>${y} · ${((sizes?.[y] || 0) / 1e9).toFixed(1)} GB</option>`).join('')}</select></label>`}
      ${ext ? '' : `<label class="f">${t('Wasser und Landfläche verknüpfen mit')}<select data-np="biosphere"><option value="" ${n.biosphere ? '' : 'selected'}>${t('nicht verknüpfen')}</option>${(o.biospheres || []).map(b => `<option ${b === n.biosphere ? 'selected' : ''}>${esc(b)}</option>`).join('')}</select></label>`}
      <label class="f">${t('Name der Datenbank (freiwillig)')}<input type="text" data-np="db_name" value="${esc(n.db_name)}" placeholder="${v3 ? 'REX3' : 'REX'}${local ? '' : ' ' + rexYear(n, o)}${ext ? ' LCI' : ''}"></label>
    </div>
    ${extOffered ? `<label class="row" style="gap:6px;font-size:13.5px;align-items:flex-start"><input type="checkbox" data-np="rex_ext" data-np-render="1" ${n.rex_ext ? 'checked' : ''}> <span>${t('Offene LCI- und Sozial-Erweiterung von REX3 {year}: 2’608 Stoffflüsse von EF 3.1 je Sektor (BAFU 2026 und HESTIA, verankert an REX3 und EXIOBASE) und soziale Indikatoren von ILOSTAT', { year: extYear })}</span></label>` : ''}
    ${ext ? `<p class="muted" style="font-size:12.5px">${t('Jeder Sektor trägt seine eigenen Stoffflüsse und die seiner Lieferkette, je Fluss: jede Methode auf EF 3.1 (auch mit Faktoren nach Ort, an der Stelle des Sektors) ergibt seinen ganzen Fussabdruck. Das sind etwa 71 Millionen Einträge: der Import braucht etwa 11 GB Arbeitsspeicher und 13 GB freien Speicherplatz, etwa 30 bis 60 Minuten; jede Rechnung mit REX3 braucht etwa 1,8 GB mehr Speicher. Dazu sieben soziale Indikatoren (Familie REX social (ILO)): Beschäftigte, tödliche und nicht tödliche Arbeitsunfälle, informelle Beschäftigung, Arbeitsstunden, Kinderarbeit und die risikogewichtete Beschäftigung (Social Risk Factor nach Zimdars et al. 2018 aus ILO-Daten). Die Klimaflüsse von REX zählen dann nicht in anderen Methoden, und Wasser und Fläche werden nicht verknüpft: die Erweiterung hat sie schon. Braucht BAFU 2026 im Projekt. Quelle: github.com/stephan-pfister/mrio-browser, CC BY-SA 4.0, weil EXIOBASE darin steckt; ILOSTAT, CC BY 4.0.')}</p>` : ''}
    ${ext ? `<label class="f">${t('Erweiterung aus einem Ordner lesen, statt sie herunterzuladen (freiwillig)')}<input type="text" data-np="rex_ext_path" value="${esc(n.rex_ext_path)}" placeholder="${t('Ordner public/ eines Checkouts, z. B. ~/mrio-browser/public')}"></label>` : ''}
    <p class="muted" style="font-size:12.5px">${t('Die Indikatoren sind Flüsse einer eigenen Datenbank, mit einer Methode je Indikator (Familie REX). Die Klimaflüsse zählen zudem in allen Methoden in kg CO2-eq mit 1, so rechnet ein Modell aus Prozessdaten und REX das ganze Klima. Blauwasser und Landfläche sind zudem Stoffflüsse der gewählten Datenbank (ecoinvent oder EF 3.1), der Rest der Lieferkette nach Herkunftsland: Methoden mit Faktoren nach Ort (AWARE, LC-IMPACT, GLAM, EF 3.1) bewerten sie dort, wo sie anfallen. Quelle: Cabernard & Pfister (2021), doi:10.1016/j.scitotenv.2020.142587; Daten doi:10.5281/zenodo.3993659, CC BY 4.0.')}${v3 ? ' ' + t('REX3: Daten doi:10.5281/zenodo.10354283, CC BY 4.0.') : ''}</p>`;
}

// HESTIA's crops on BAFU 2026, from a prepared file (hestia.py): offered when the project has BAFU 2026, or a background
// a shipped link table puts the file onto (the user's own ecoinvent): then a choice of what to link to. The file LCA
// Wrench publishes is downloaded (checked against its size and checksum), or a file of the user's own is chosen.
const HESTIA_VARIANT = { pef: () => t('Herunterladen: mit PEF-Regeln, für PEF- und EF-Studien'), original: () => t('Herunterladen: wie HESTIA berichtet (original)') };
const HESTIA_CAUTION = { pef: () => t('Von den Autoren mit PEF-Regeln vorbereitet: Pflanzenschutzmittel 90 % in den Boden, 9 % in die Luft, 1 % ins Süsswasser; keine Gutschrift für Kohlenstoff aus Landnutzungsänderung; Stickstoff ins Wasser nur als ausgewaschenes Nitrat. Kein offizieller EF-konformer Datensatz: BAFU 2026 darunter ist nicht EF-konform, eine PEF-Studie darauf braucht den üblichen Hinweis.'),
  original: () => t('Vorsicht, nicht PEF-konform: Kohlenstoffgewinne aus Landnutzungs- und Bewirtschaftungsänderung werden gutgeschrieben (44 von 367 Zyklen), und Stickstoff mit erodiertem Boden zählt als Gesamtstickstoff ins Süsswasser (169 Zyklen, bis Tausende kg N pro Zyklus); er kann die Meeres-Eutrophierung bestimmen. Für PEF- und EF-Studien die Fassung mit PEF-Regeln nehmen.') };

function hestiaHtml(n, o) {
  const links = o.hestia_links || [];
  // one choice: a published file (one per variant: PEF rules, or as HESTIA reports it) or a file of one's own
  const all = o.hestia_download || [];
  const pick = all.length ? (n.hestia_choice || 'pef') : 'file';
  const d = all.find(x => x.variant === pick), local = !d;
  const option = (value, title, note) => `<label class="row" style="gap:8px;align-items:flex-start"><input type="radio" name="hestiaChoice" data-np="hestia_choice" data-np-render="1" value="${esc(value)}" ${pick === value ? 'checked' : ''} style="margin-top:3px"><span>${title}${note ? `<br><span class="muted" style="font-size:12.5px">${note}</span>` : ''}</span></label>`;
  const how = all.length ? `<div style="display:flex;flex-direction:column;gap:8px;font-size:13.5px">
      ${all.map(x => option(x.variant, (HESTIA_VARIANT[x.variant] || (() => esc(x.name)))(), t('{mb} MB, Ausgabe {release}', { mb: (x.size / 1e6).toFixed(1), release: esc(x.release || '') }))).join('')}
      ${option('file', t('Eigene vorbereitete Datei'), '')}
    </div>` : '';
  const variants = d ? `<p class="muted" style="font-size:12.5px;${d.variant === 'original' ? 'color:var(--warn, #a15c00)' : ''}">${(HESTIA_CAUTION[d.variant] || (() => ''))()} <a href="${esc(d.code || '')}" target="_blank" rel="noopener">${t('So wurde sie gemacht (Skript der Autoren)')}</a></p>` : '';
  const file = local ? fileBlock(n, t('Vorbereitete Datei (….json.gz)'), '~/Downloads/hestia-2026-04-30.json.gz', '.gz,.json', false)
    : `<p class="muted" style="font-size:12.5px">${t('Die Datei {name}, von LCA Wrench mit einer Beschreibung veröffentlicht, wie sie gemacht ist; vor dem Lesen mit Grösse und Prüfsumme verglichen.', { name: esc(d.name) })} <a href="${esc(d.url)}" target="_blank" rel="noopener">${t('Seite öffnen')}</a></p>`;
  const choice = links.length ? `<label class="f">${t('Verknüpfen mit')}<select data-np="hestia_link">${o.hestia ? `<option value="" ${n.hestia_link ? '' : 'selected'}>${t('BAFU 2026, wie vorbereitet')}</option>` : ''}${links.map(l => `<option value="${esc(l)}" ${n.hestia_link === l ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
    <p class="muted" style="font-size:12.5px">${t('Mit ecoinvent setzt die Verknüpfungstabelle von LCA Wrench jeden Input auf den Datensatz deines ecoinvent für das Land oder die Region des HESTIA-Datensatzes und die Emissionen auf seine Stoffflüsse; Stoffe ohne Gegenstück fallen weg und werden gezählt. LCA Wrench liefert keine Daten von ecoinvent mit, nur die Codes der Verknüpfung. Bewässerungswasser zählt zu 60 % als verdunstet, 40 % fliessen zurück (Annahme): ecoinvent zählt als Wasserverbrauch, was verdunstet.')}</p>` : '';
  return `<p class="muted" style="font-size:13.5px">${t('HESTIA (Universität Oxford) veröffentlicht aggregierte Ökobilanzdaten der Landwirtschaft: Ackerkulturen und verarbeitete Produkte (Mehl, Öl, Schrot …) nach Land, mit den Emissionen auf dem Feld. Die vorbereitete Datei macht daraus eine Datenbank auf BAFU 2026: Dünger, Treibstoffe, Strom, Maschinen und Pflanzenschutzmittel kommen aus bafu-2026, die Emissionen sind Flüsse von EF 3.1, Kuppelprodukte sind ökonomisch alloziert. Sie zählt zu den Hintergrunddaten wie BAFU: in der Suche, in der automatischen Wahl, unter Start wieder entfernbar.')}</p>
    ${how}
    ${variants}
    ${file}
    ${choice}
    <p class="muted" style="font-size:12.5px">${t('Vor dem Schreiben prüft LCA Wrench jede Verknüpfung der Datei mit diesem Projekt; passt eine nicht, wird nichts geschrieben. Quelle: HESTIA, aggregierte Daten (s3://hestia-aggregated-data), CC BY 4.0; zitieren wie in der Registry of Open Data on AWS angegeben (registry.opendata.aws/hestia-aggregated-data).')}</p>`;
}

function exiobaseHtml(n, o) {
  const local = n.exio_mode === 'file';
  return `<p class="muted" style="font-size:13.5px">${t('EXIOBASE 3 beschreibt die Weltwirtschaft als Input-Output-Tabelle: etwa 200 Produkte in 49 Regionen, in Millionen Euro, mit Emissionen und Ressourcen. Gerechnet allein, oder kombiniert mit Prozessdaten (hybride Ökobilanz): ein Modell kauft dann zum Beispiel Dienstleistungen in Euro aus EXIOBASE. Die Tabelle ist dicht und braucht beim Rechnen etwa 1 GB Arbeitsspeicher.')}</p>
    <div class="row" style="gap:14px;font-size:13.5px">
      <label class="row" style="gap:6px"><input type="radio" name="exioMode" data-np="exio_mode" data-np-render="1" value="download" ${local ? '' : 'checked'}> ${t('Herunterladen von Zenodo (0.6 bis 1 GB)')}</label>
      <label class="row" style="gap:6px"><input type="radio" name="exioMode" data-np="exio_mode" data-np-render="1" value="file" ${local ? 'checked' : ''}> ${t('Heruntergeladene Datei oder Ordner')}</label>
    </div>
    ${local ? fileBlock(n, t('Datei IOT_….zip oder ausgepackter Ordner'), '~/Downloads/IOT_2022_pxp.zip')
      : `<div class="row" style="gap:8px;align-items:flex-end;flex-wrap:wrap">
        <label class="f">${t('Version')}<select data-np="exio_version">${(o.exiobase_versions || []).map(v => `<option ${v === n.exio_version ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>
        <label class="f">${t('Jahr')}<select data-np="exio_year">${(o.exiobase_years || []).slice().reverse().map(y => `<option ${String(y) === String(n.exio_year) ? 'selected' : ''}>${y}</option>`).join('')}</select></label>
        <label class="f">${t('Tabelle')}<select data-np="system"><option value="pxp" ${n.system === 'pxp' ? 'selected' : ''}>${t('Produkt × Produkt')}</option><option value="ixi" ${n.system === 'ixi' ? 'selected' : ''}>${t('Branche × Branche')}</option></select></label>
      </div>`}
    <div class="row" style="gap:8px;align-items:flex-end;flex-wrap:wrap">
      <label class="f">${t('Stoffflüsse verknüpfen mit')}<select data-np="biosphere">${(o.biospheres || []).map(b => `<option ${b === n.biosphere ? 'selected' : ''}>${esc(b)}</option>`).join('')}</select></label>
      <label class="f">${t('Name der Datenbank (freiwillig)')}<input type="text" data-np="db_name" value="${esc(n.db_name)}" placeholder="EXIOBASE 3.8.2 2022"></label>
    </div>
    <p class="muted" style="font-size:12.5px">${t('Emissionen werden nach Name und Kompartiment mit den Stoffflüssen verknüpft: mit denen von ecoinvent direkt, mit denen von EF 3.1 (BAFU 2026) über die Zuordnung ecoinvent ↔ EF 3.1. Zwei EXIOBASE-Flüsse (PFC und HFC, in CO2-Äquivalenten) zählen danach in allen Methoden in kg CO2-eq mit 1.')}</p>`;
}
