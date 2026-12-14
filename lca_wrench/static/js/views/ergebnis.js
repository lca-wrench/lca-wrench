// Ergebnis: one product in depth. Contributions, Sankey, tree, inventory, profile.
'use strict';
import { S, esc, nf, sci, pct, U, explain, bars, methodInfo, methodLabel, familyLabel, familyOptions, categoryOptions, RES_SYMBOL, resolutionShort, resolutionText, resolutionOfSummary, mKey, api, noteUse, topicNames, t } from '../core.js';
import { treeSvg, sankeySvg } from '../charts.js';
import { loadCw, tCw } from './crosswalk.js';
import { climateMethods, loadClimate, tKlima } from './klima.js';
import { locale } from '../i18n.js';
import { makeScale, isHot, fill as mapFill, mix, clean, bbox, needsRing, HOT_STEPS, DECADES } from '../mapscale.js';

// the map of a result: the world in the 2:1 frame of the layer's map (place.js draws it the same way)
const MAP_W = 960, MAP_H = 480;

export const tabs = () => [['beitraege', t('Beiträge')], ['lieferkette', t('Lieferkette')], ['karte', t('Karte')], ['kategorien', t('Alle Kategorien')], ['einzelwert', t('Einzelwert')], ['klima', t('Klima über Zeit')], ['sankey', t('Sankey')], ['inventar', t('Inventar')], ['profil', t('Umweltprofil')], ['warum', t('Warum anders?')], ['versionen', t('Versionen')], ['crosswalk', t('Andere Datenbank')]];

export async function loadErgebnis() {
  if (!S.fu) return;
  // an answer counts only for the choice it was asked for: while a slow category is calculated another one may be
  // chosen, and the slow one's numbers must not appear under it (the call for the new choice loads those)
  const now = key(), base = { id: S.fu.id, amount: S.fu.amount, method: S.method };
  const ask = async (path, body) => { const r = await api(path, body); return now === key() ? r : null; };
  if (!S.calc || S.calc._key !== now) {
    const r = await ask('/api/calc', base); if (!r) return;
    S.calc = r; S.calc._key = now; S.fuVerify = null; noteUse('m', S.method); noteUse('db', r.database);
  }
  if (S.tab === 'sankey' && (!S.sankey || S.sankey._key !== now + S.skCut + S.skMax)) {
    const r = await ask('/api/sankey', { ...base, cutoff: S.skCut, max_nodes: S.skMax }); if (!r) return; S.sankey = r; S.sankey._key = now + S.skCut + S.skMax;
  }
  if (S.tab === 'lieferkette' && (!S.graph || S.graph._key !== now + gKey())) {
    // a step down the supply chain (S.gpath): the tree starts at that process, with its amount on the branch
    const at = S.gpath.at(-1), gk = gKey();
    const r = await ask('/api/graph', { ...base, cutoff: S.cutoff, depth: S.depth, ...(at ? { root: at.id, root_amount: at.amount } : {}) });
    if (!r || gk !== gKey()) return; S.graph = r; S.graph._key = now + gk;
  }
  if (S.tab === 'karte') {
    if (!S.rmap || S.rmap._key !== now) { const r = await ask('/api/map', base); if (!r) return; S.rmap = r; S.rmap._key = now; }
    const k = JSON.stringify(S.st.regional?.layer || null);  // the countries' shapes, once per layer
    if (S.st.regional?.layer?.ready && (!S.worldMap || S.worldMap._key !== k)) {
      S.worldMap = await api(`/api/regional/map?west=-180&south=-90&east=180&north=90&width=${MAP_W}&height=${MAP_H}`); S.worldMap._key = k;
    }
  }
  if (S.tab === 'warum' && (!S.why || S.why._key !== now)) { const r = await ask('/api/why', base); if (!r) return; S.why = r; S.why._key = now; }
  if (S.tab === 'kategorien') await loadCats();
  if (S.tab === 'einzelwert') await loadSS();
  if (S.tab === 'klima') await loadClimate();
  if (S.tab === 'versionen') await loadTargets();
  if (S.tab === 'crosswalk') await loadCw();
  if (S.tab === 'inventar' && (!S.inv || S.inv._key !== now)) {
    const r = await ask('/api/inventory', { ...base }); if (!r) return; S.inv = r; S.inv._key = now;
  }
}
// product i of the last calculation; method j of it, else the current method if the calculation has it, else its first.
// Another product chosen in the result (keep) keeps the category chosen there, in the calculation or not.
export function fuFromSetup(i, j, keep = false) {
  const res = S.setupRes, f = res.fus[i];
  if (j !== undefined) S.method = res.methods[j].id;
  else if (!keep && !res.methods.some(m => mKey(m.id) === mKey(S.method))) S.method = res.methods[0].id;
  S.fu = { id: f.id, amount: f.amount, name: f.name, location: f.location, unit: f.unit, database: f.database };
  resetErgebnis();
}
export const setupIndex = () => S.setupRes ? S.setupRes.fus.findIndex(f => String(f.id) === String(S.fu.id) && f.amount === S.fu.amount) : -1;

// all categories: family A (default: the family of the current method) and optionally B, side by side
export const families = () => [...new Set(S.st.methods.map(m => m.family))].sort((a, b) => a === 'Werkbank' ? -1 : b === 'Werkbank' ? 1 : a.localeCompare(b));
export async function loadCats() {
  const c = S.cats, fams = families();
  if (c.a !== '*' && !fams.includes(c.a)) c.a = methodInfo().family || fams[0];
  if (c.b && !fams.includes(c.b)) c.b = '';
  if (c.a !== '*' && c.topic && !S.st.methods.some(m => (m.family === c.a || m.family === c.b) && m.topic === c.topic)) c.topic = '';
  if (c.a === '*') { c.b = ''; if (!c.topic) c.topic = methodInfo().topic && methodInfo().topic !== 'other' ? methodInfo().topic : 'climate'; }
  const k = key() + c.a + '|' + c.b + '|' + (c.topic || '');
  if (!c.res || c.res._key !== k) {
    c.res = await api('/api/categories', { id: S.fu.id, amount: S.fu.amount, families: c.a === '*' ? ['*'] : [c.a, c.b].filter(Boolean), topic: c.topic || null }); c.res._key = k;
  }
}

const gKey = () => JSON.stringify([S.cutoff, S.depth, S.gpath.map(p => [p.id, p.amount])]);
const key = () => JSON.stringify([S.fu.id, S.fu.amount, S.method, S.st.journal.length, S.st.changes.length, S.st.completion?.enabled, S.st.flowmap?.enabled, S.st.regional?.enabled]);
export function resetErgebnis() { S.cats.res = null; S.calc = S.sankey = S.graph = S.inv = S.why = null; S.gsel = S.sksel = null; S.gpath = []; S.fuVerify = null; S.ver = { ...S.ver, res: null, detail: null, k: null, error: null }; S.cw = { ...S.cw, res: null, error: null, open: null, hits: null, trace: {} }; S.ss = { ...S.ss, res: null, error: null }; S.ct = { ...S.ct, res: null, error: null }; }

// a method its source marks (GLAM's beta, regional species loss …): said where its result is shown
function cautionNotice() {
  const c = methodInfo().caution;
  if (!c) return '';
  return `<div class="warnbox"><b>${c.level === 'not_recommended' ? t('Nicht empfohlen') : t('Mit Vorsicht verwenden')}</b><span>${esc(c.reason || '')}</span></div>`;
}

// what the method does not assess: inventory flows without a factor, and the switch for completed factors
function factorNotice(r) {
  const f = r.factors;
  const sw = f.completable ? `<label class="row" style="gap:6px;font-size:13.5px" title="${t('Die Methode hat für manche Stoffe nur einen Faktor auf dem Fluss ohne Subkompartiment. Ein Fluss ohne Faktor bekommt dann den Faktor des gleichnamigen Flusses ohne Subkompartiment im selben Kompartiment. Eigene Faktoren der Methode (auch 0) bleiben, Langzeit-Emissionen werden nie ergänzt. Gilt für alle Rechnungen.')}"><input type="checkbox" id="complChk" ${f.completion ? 'checked' : ''}> ${t('Fehlende Faktoren für Subkompartimente ergänzen ({n} in dieser Methode)', { n: nf(f.completable) })}</label>` : '';
  const g = r.regional || {};
  let rsw = g.available ? `<label class="row" style="gap:6px;font-size:13.5px" title="${t('Die Methode hat Faktoren, die vom Ort abhängen (Zeilen mit Ort oder Länderkopien von Flüssen). Ein Prozess bekommt den Faktor seines Orts, ein Teil eines Landes den des Landes, eine Region das Mittel ihrer Länder (nach Produktionsmenge der gleichen Datensätze dort, sonst nach der Produktion ihrer Branche laut EXIOBASE, sonst gleich gewichtet). GLO, RoW und unbekannte Orte behalten den normalen Faktor. Gilt für alle Rechnungen.')}"><input type="checkbox" id="regChk" ${g.enabled ? 'checked' : ''}> ${nUnits(g) ? t('Faktoren nach Ort anwenden ({k} Ort(e) und {u} räumliche Einheiten in dieser Methode)', { k: nf(g.locations), u: nf(nUnits(g)) }) : !g.locations && nClasses(g) ? t('Faktoren nach Gewässertyp anwenden ({n} in dieser Methode)', { n: nf(nClasses(g)) }) : t('Faktoren nach Ort anwenden ({k} Ort(e) in dieser Methode)', { k: nf(g.locations) })}</label>` : '';
  rsw += regFiles(g) + regLayer(g) + (g.available && nClasses(g) ? `<span class="muted" style="font-size:13px">${t('Ein Prozess eines Modells bekommt den Faktor seines Gewässertyps (im Datenblatt), sonst das Mittel von GLAM.')}</span>` : '');
  if (!f.uncharacterized && !sw && !rsw) return '';
  // loud only where it matters: the namesakes would add more than 0.1 % of the result. Most flows of an inventory
  // have no factor in any one method (a climate method assesses a few dozen of some thousand), which is normal.
  const loud = f.namesakes > 0 && Math.abs(f.estimate) > 1e-3 * Math.abs(r.score || 0);
  const est = loud ? ' ' + t('Würden sie gleich bewertet, kämen etwa {v} {u} dazu (Schätzung).', { v: sci(f.estimate), u: esc(r.method_unit) }) : '';
  const txt = !f.uncharacterized ? ''
    : loud ? `<b>${t('{k} von {n} Flüssen haben keinen Faktor; {s} tragen denselben Namen wie ein bewerteter Fluss.', { k: nf(f.uncharacterized), n: nf(f.flows), s: nf(f.namesakes) })}</b>${est}`
      : t('{k} von {n} Flüssen des Inventars haben in dieser Methode keinen Faktor.', { k: nf(f.uncharacterized), n: nf(f.flows) });
  const link = f.uncharacterized ? ` <button class="linkbtn" data-act="inv-filter" data-k="none">${t('Liste zeigen')}</button>` : '';
  return `<div id="factorNotice" class="${loud ? 'warnbox' : 'row muted'}" style="${loud ? 'flex-direction:column;gap:6px' : 'font-size:13.5px;justify-content:space-between'}"><span>${txt}${link}</span>${sw}${rsw}</div>`;
}

const nUnits = g => Object.values(g.units || {}).reduce((a, b) => a + b, 0);
const nClasses = g => Object.values(g.classes || {}).reduce((a, b) => a + b, 0);

// factors by spatial unit (watershed, ecoregion …) need the universal regionalization layer: load it, or the switch
// for processes' coordinates and a button to remove it
function regLayer(g) {
  const n = nUnits(g);
  if (!n) return '';
  const L = g.layer || {};
  const names = { watershed: t('Einzugsgebiete'), ecoregion: t('Ökoregionen'), marine: t('Meeres-Ökoregionen'), fishing: t('Fanggebiete'), unit: t('Einheiten der Schicht') };
  const levels = Object.keys(g.units).map(k => names[k] || k).join(', ');
  if (!L.ready) {
    const tip = t('Die Regionalisierungsschicht von Sonderegger, Pfister und Oberschelp (Mendeley Data, doi 10.17632/8zxc3kzwxj.2, CC BY 4.0) teilt die Welt in rund 50 000 Einheiten, jede in einem Land, einer Ökoregion, einem Einzugsgebiet usw. Wähle «Regionalization shapefile.zip» und «Description shapefile layer.xlsx» zusammen aus. LCA Wrench behält die Schicht auf diesem Computer; Lesen dauert etwa eine halbe Minute.');
    const missing = L.shapes ? t('Es fehlt noch «Description shapefile layer.xlsx».') : L.description ? t('Es fehlt noch das Shapefile (zip).') : '';
    return `<span class="row" style="gap:6px;font-size:13px">${t('{n} Faktoren nach räumlicher Einheit ({levels}) brauchen die Regionalisierungsschicht.', { n: nf(n), levels: esc(levels) })} ${missing} <label class="btn small" style="cursor:pointer" title="${tip}">${t('Schicht laden …')}<input type="file" id="layerFile" accept=".zip,.xlsx" multiple hidden></label></span>`;
  }
  const tip = t('Ein Prozess mit Koordinaten bekommt den Faktor der Einheit, in der er liegt. Ohne Koordinaten gilt das Flächenmittel über die Einheiten seines Landes. Ausgeschaltet zählt für alle Prozesse nur ihr Ort.');
  return `<span class="row" style="gap:6px;font-size:13px">${t('Faktoren nach räumlicher Einheit: {levels}', { levels: esc(levels) })} <label class="row" style="gap:4px" title="${tip}"><input type="checkbox" id="pointsChk" ${L.points ? 'checked' : ''}> ${t('Koordinaten der Prozesse verwenden')}</label><button class="linkbtn" data-act="layer-unload">${t('Schicht entfernen')}</button></span>`;
}

// the JRC's EF 3.1 workbook with factors by country: which loaded file this method uses, else a button to load one
function regFiles(g) {
  const used = g.files || [], loaded = g.loaded_files || [];
  if (used.length) {
    return used.map(x => `<span class="row" style="gap:6px;font-size:13px">${t('Länderfaktoren aus «{file}», geladen am {date}', { file: esc(x.file), date: esc(x.loaded) })}<button class="linkbtn" data-act="reg-unload" data-k="${esc(x.id)}">${t('entfernen')}</button></span>`).join('');
  }
  if (!g.loadable) return '';
  const tip = t('Die JRC veröffentlicht die Faktoren von EF 3.1 als Excel-Datei («EF-LCIAMethod_CF», im EF reference package 3.1). LCA Wrench liest daraus die Faktoren nach Land für Wassernutzung, Landnutzung, Versauerung und terrestrische Eutrophierung und behält sie auf diesem Computer. Sie gelten in allen Projekten für die EF-3.1-Methoden auf der EF-Flussliste und über die Flusszuordnung für die von ecoinvent. Lesen dauert etwa eine halbe Minute.');
  if (loaded.length) {
    return `<span class="muted" style="font-size:13px">${t('Die geladenen Länderfaktoren ({files}) passen nicht zu dieser Methode: Sie gelten für Methoden, deren Faktoren den Standardfaktoren der Datei entsprechen.', { files: esc(loaded.map(x => x.file).join(', ')) })} ${loaded.map(x => `<button class="linkbtn" data-act="reg-unload" data-k="${esc(x.id)}">${t('«{file}» entfernen', { file: esc(x.file) })}</button>`).join(' ')}</span>`;
  }
  return `<label class="btn small" style="cursor:pointer" title="${tip}">${t('Länderfaktoren aus der EF-3.1-Datei laden …')}<input type="file" id="regFile" accept=".xlsx" hidden></label>`;
}

// impact by the location of the processes that cause it; with factors by location, what they change and how found
function locTable(r) {
  const rows = r.by_location || [], g = r.regional || {}, u = esc(r.method_unit);
  const withReg = g.available && g.enabled;
  const max = Math.max(...rows.map(x => Math.abs(x.value)), 1e-300);
  const sign = v => v > 0 ? '+' : v < 0 ? '−' : '';
  const weighting = { volume: t('nach Produktionsmenge'), exiobase: t('nach Produktion der Branche laut EXIOBASE'), gdp: t('nach BIP'), equal: t('gleich gewichtet'), mixed: t('je nach Datensatz anders gewichtet') };
  const how = x => x.how === 'unit' ? t('Faktor der Einheit am Punkt') : x.how === 'own' ? t('Faktor des Orts')
    : x.how === 'country' ? t('Faktor des Landes') : x.how === 'area' ? t('Flächenmittel der Einheiten')
    : x.how === 'class' ? t('Faktor des Gewässertyps')
    : x.how === 'region' ? t('Mittel der Länder, {w}', { w: weighting[x.weighting] || weighting.equal })
      : x.kind === 'rest' || x.kind === 'global' ? t('normaler Faktor (Weltmittel)') : t('normaler Faktor');
  if (!rows.length) return `<p class="empty">${t('Kein Prozess trägt direkt zum Ergebnis bei.')}</p>`;
  return `<div class="tblwrap"><table class="tbl" id="locTbl"><thead><tr><th>${t('Ort')}</th><th style="text-align:right">${t('Wirkung')} (${u})</th><th>${t('Anteil')}</th>
    ${withReg ? `<th style="text-align:right" title="${t('Wirkung mit Faktoren nach Ort minus dieselben Flüsse mit den globalen Faktoren der Methode. Positiv: der Ort wiegt mehr als der Weltdurchschnitt; negativ: weniger.')}">${t('Effekt der Regionalisierung')}</th><th>${t('Faktor')}</th>` : ''}<th style="text-align:right">${t('Anzahl Prozesse')}</th></tr></thead><tbody>
    ${rows.map(x => `<tr><td><b>${esc(x.location || '–')}</b>${x.name ? ` <span class="muted">${esc(x.name)}</span>` : ''}</td>
      <td class="num nw" style="text-align:right">${sci(x.value)}</td>
      <td style="width:22%"><div class="share"><div class="t"><i class="${x.value < 0 ? 'neg' : r.score && x.value / r.score >= 0.25 ? 'hot' : ''}" style="width:${Math.abs(x.value) / max * 100}%"></i></div><span>${pct(r.score ? x.value / r.score : 0)}</span></div></td>
      ${withReg ? `<td class="num nw" style="text-align:right">${x.regional ? sign(x.regional) + sci(Math.abs(x.regional)) : ''}</td><td class="muted" style="font-size:13px">${how(x)}</td>` : ''}
      <td class="num" style="text-align:right">${nf(x.processes)}</td></tr>`).join('')}
  </tbody></table></div>`;
}

const busy = () => `<p class="busy">${t('Rechne …')}</p>`;

function needFu() {
  return `<section class="card" style="display:flex;flex-direction:column;gap:10px"><h2>${t('Noch nichts ausgewählt')}</h2><p class="muted">${t('Öffne einen Prozess im Datenblatt und klick auf «Ergebnis», oder öffne eine Zahl aus einer Rechnung.')}</p><div class="row"><button class="btn primary" data-act="view" data-k="daten">${t('Zu den Daten')}</button>${S.st.examples[0] ? `<button class="btn" data-act="calc-node" data-k="${S.st.examples[0].id}">${t('Beispiel: {name}', { name: esc(S.st.examples[0].name) })}</button>` : ''}</div></section>`;
}

export function vErgebnis() {
  if (!S.fu) return needFu();
  const r = S.calc;
  const v = S.fuVerify;
  const check = v === 'running' ? `<span class="busy">${t('Gegenprobe läuft …')}</span>`
    : v ? `<span class="check ${v.ok ? '' : 'bad'}" title="${t('Mit bw2calc nachgerechnet, relative Abweichung {d}', { d: v.max_rel.toExponential(1) })}">${v.ok ? t('Gegenprobe mit bw2calc stimmt') : t('Gegenprobe weicht ab')}</span>`
      : `<button class="btn small" data-act="verify-fu">${t('Gegenprobe mit bw2calc')}</button>`;
  const head = `<section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="align-items:flex-end">
      <div style="flex:1 1 300px;min-width:0"><span class="eyebrow">${t('Ergebnis für')}</span><h2>${esc(S.fu.name)} <span class="muted" style="font-size:15px">${esc(S.fu.location || '')}</span></h2></div>
      ${pickMethod()}
      <label class="f">${t('Menge')}<input type="number" id="fuAmt" step="any" min="0" value="${S.fu.amount}"></label><span class="muted" style="padding-bottom:7px">${esc(S.fu.unit)}</span>
    </div>
    ${r ? `<div class="row" style="justify-content:space-between;align-items:flex-end">
      <div><span class="eyebrow">${esc(methodLabel(methodInfo(r.method)))}</span><div class="kpi"><span class="big">${sci(r.score)}</span><span class="u">${esc(r.method_unit)}</span></div></div>
      <div class="row">${check}${resChip(r)}<span class="chip" title="${t('Zeit für Rechnung und Auswertung')}">${t('{ms} ms · {n} Produkte', { ms: nf(r.seconds * 1000), n: nf(r.matrix_size) })}</span>${r.factors.completed ? `<button class="chip acc" id="complChip" data-act="inv-filter" data-k="completed" title="${t('{n} Flüsse dieses Inventars haben keinen eigenen Faktor in der Methode und rechnen mit dem Faktor des gleichnamigen Flusses ohne Subkompartiment. Das sind {v} {u} des Ergebnisses. Klick zeigt die Liste.', { n: nf(r.factors.completed), v: sci(r.factors.completed_value), u: esc(r.method_unit) })}">${t('mit {n} ergänzten Faktoren', { n: nf(r.factors.completed) })}</button>` : ''}${r.regional?.enabled && r.regional.processes ? `<button class="chip acc" id="regChip" data-act="contrib-loc" title="${t('{n} Prozesse rechnen mit dem Faktor ihres Orts statt dem normalen Faktor. Das ändert das Ergebnis um {v} {u}. Klick zeigt das Ergebnis nach Ort.', { n: nf(r.regional.processes), v: (r.regional.effect > 0 ? '+' : '') + sci(r.regional.effect), u: esc(r.method_unit) })}">${t('mit Faktoren nach Ort')}</button>` : ''}${r.model ? `<span class="chip acc">${t('eigenes Modell, live')}</span>` : ''}${r.counterpart ? `<span class="chip hot" title="${esc(r.counterpart.name)} · ${esc(r.counterpart.location || '')}">${t('gerechnet als {db}', { db: esc(r.counterpart.database) })}</span>` : ''}${S.st.background && S.st.background.options.length > 1 ? `<span class="chip" title="${t('Hintergrunddaten dieser Rechnung (unter Start wählen)')}">${esc(r.background.join(' + '))}</span>` : ''}</div>
    </div>${cautionNotice()}${factorNotice(r)}` : busy()}
    ${setupIndex() >= 0 && S.setupRes.fus.length > 1 ? `<label class="f">${t('Produkt aus der Rechnung «{name}»', { name: esc(S.setup?.name || '') })}<select id="fuSetup">${S.setupRes.fus.map((f, i) => `<option value="${i}" ${i === setupIndex() ? 'selected' : ''}>${esc(f.name)} ${esc(f.location || '')} · ${nf(f.amount)} ${esc(f.unit || '')}</option>`).join('')}</select></label>` : ''}
    <div class="row"><button class="btn small" data-act="add-setup" data-k="${S.fu.id}">${t('Zur Rechnung')}</button><button class="btn small" data-act="add-cmp-fu">${t('Zum Vergleich')}</button><button class="btn small" data-act="fu-uncertainty" title="${t('Monte Carlo und was die Streuung treibt (Beitrag zur Varianz, Sobol): unter «Rechnen», für eine Rechnung mit diesem Produkt')}">${t('Unsicherheit')}</button><button class="btn small" data-act="open" data-k="${S.fu.id}" data-db="${esc(S.fu.database || '')}">${t('Datenblatt')}</button><button class="btn small" data-act="me-open" title="${t('Die Faktoren der Methode ansehen; eine Kopie lässt sich bearbeiten')}">${methodInfo().own ? t('Methode bearbeiten') : t('Faktoren der Methode')}</button>
      <span class="row" style="margin-left:auto;gap:6px"><span class="muted" style="font-size:13px">${t('Exportieren')}</span><button class="btn small" data-act="export-result" data-k="xlsx" title="${t('Ergebnis, Beiträge, alle Kategorien und Inventar als Excel-Datei')}">Excel</button><button class="btn small" data-act="export-result" data-k="csv" title="${t('Dasselbe als eine CSV-Tabelle')}">CSV</button></span></div>
  </section>
  <nav class="tabs" role="tablist" aria-label="${t('Auswertungen')}">${tabs().filter(([k]) => (k !== 'profil' || S.st.profile_family) && (k !== 'warum' || (S.st.is_copy && S.st.changes.length)) && (k !== 'versionen' || r && !r.model) && (k !== 'klima' || climateMethods().length)).map(([k, l]) => `<button role="tab" aria-selected="${S.tab === k}" data-act="tab" data-k="${k}">${l}</button>`).join('')}</nav>`;
  if (!r) return head;
  return head + ({ beitraege: tBeitraege, karte: tKarte, kategorien: tKategorien, einzelwert: tEinzelwert, klima: tKlima, sankey: tSankey, lieferkette: tTree, inventar: tInventar, profil: tProfil, warum: tWarum, versionen: tVersionen, crosswalk: tCw })[S.tab]();
}

// the method and its impact category, as in the head: another one runs the result again
function pickMethod() {
  const fams = families(), fam = methodInfo().family || fams[0];
  return `<label class="f rpick">${t('Methode')}<select id="resFam">${familyOptions(fams, fam)}</select></label>
      <label class="f rpick" title="${t('Auflösung der Faktoren: 🌐 global · 🏳 nach Land · 🗺 nach räumlicher Einheit (Regionalisierungsschicht)')}">${t('Wirkungskategorie')}<select id="resMeth">${categoryOptions(S.st.methods.filter(m => m.family === fam), S.method)}</select></label>`;
}

function tBeitraege() {
  const r = S.calc, mode = S.contrib;
  return `${explain(t('<b>Wo</b> entsteht die Wirkung? Nach Prozess: direkte Emissionen jedes Prozesses in der ganzen Lieferkette. Nach Stoff: welche Emissionen oder Ressourcen dahinterstecken. Nach Ort: an welchen Orten die Prozesse liegen, die ausstossen oder Ressourcen nutzen. Klick auf einen Prozess öffnet sein Datenblatt.'))}
  <section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="justify-content:space-between"><h3>${t('Wo entsteht die Wirkung?')}</h3>
      <div class="seg" role="group" aria-label="${t('Beiträge nach')}"><button data-act="contrib" data-k="act" aria-pressed="${mode === 'act'}">${t('nach Prozess')}</button><button data-act="contrib" data-k="flow" aria-pressed="${mode === 'flow'}">${t('nach Stoff')}</button><button data-act="contrib" data-k="loc" aria-pressed="${mode === 'loc'}">${t('nach Ort')}</button></div></div>
    ${mode === 'loc' ? locTable(r) : `<div class="bars">${mode === 'act' ? bars(r.by_activity, r.by_activity_rest, r.score, 'open') : bars(r.by_flow, r.by_flow_rest, r.score, null)}</div>`}
  </section>`;
}

// where the impact arises, on a map of the countries (the regionalization layer's): per country its activities and the
// points in it; a region spread over its countries with the weights of its factors, or listed apart (switch); global
// and rest of the world have no country and stand in the list (analysis.on_map)
// the options of the colour scale, kept in this browser (mapscale.js)
const mapOpts = () => S.mapOpts ||= clean((() => { try { return JSON.parse(localStorage.getItem('wb-map') || 'null'); } catch (_) { return null; } })());
const mapValues = m => {
  const val = { ...m.own };
  if (S.mapSpread !== false) for (const [c, v] of Object.entries(m.spread)) val[c] = (val[c] || 0) + v;
  return val;
};
const hotLabel = h => h ? t('ab {share} der Wirkung', { share: pct(h) }) : t('alle Länder');
const decLabel = d => d === 1 ? t('1 Zehnerpotenz') : t('{n} Zehnerpotenzen', { n: d });
// colour of each country, the legend and the hot spots, for the map as drawn and for repaintMap
function mapPaint(m, val) {
  const o = mapOpts(), sc = makeScale(Object.values(val), o), u = esc(S.calc.method_unit);
  const hot = v => isHot(v, m.score, o.hot), fillOf = v => mapFill(v, sc, hot(v));
  const ramp = sc.kind === 'rank'
    ? `<span class="classes">${Array.from({ length: sc.bounds.length + 1 }, (_, k) => `<span style="background:${mix(false, (k + 1) / (sc.bounds.length + 1))}" title="${t('{a} bis {b}', { a: sci(k ? sc.bounds[k - 1] : sc.lo), b: sci(k < sc.bounds.length ? sc.bounds[k] : sc.hi) })} ${u}"></span>`).join('')}</span>`
    : `<span class="ramp" style="background:linear-gradient(90deg,${mix(false, 0)},${mix(false, 1)})"></span>`;
  const lo = sc.kind === 'log' ? '≤ ' + sci(sc.lo) : sci(sc.lo);
  const vals = Object.values(val);
  const legend = sc.hi ? `<span class="num">${lo}</span>${ramp}<span class="num">${sci(sc.hi)} ${u}</span>`
    + (o.hot ? `<span class="swatch" style="background:${mapFill(1, sc, false)}"></span><span>${t('unter {share}', { share: pct(o.hot) })}</span>` : '')
    + (m.points.length ? `<span class="muted">· ${t('Punkte: Prozesse mit Koordinaten')}</span>` : '')
    + (vals.some(v => v < 0) ? `<span class="muted">· ${t('blau: Gutschrift')}</span>` : '') : '';
  const hits = vals.filter(hot), sum = hits.reduce((a, v) => a + v, 0);
  const note = o.hot && m.score ? (hits.length === 1 ? t('1 Land ab {share} der Wirkung, zusammen {total}.', { share: pct(o.hot), total: pct(sum / m.score) })
    : t('{n} Länder ab {share} der Wirkung, zusammen {total}.', { n: nf(hits.length), share: pct(o.hot), total: pct(sum / m.score) })) : '';
  // with a threshold, small hot spots get a ring: they would not be seen at this size
  const shapes = S.worldMap?.countries || [];
  const rings = o.hot ? shapes.filter(c => hot(val[c.code]) && needsRing(c._bb ??= bbox(c.d))).map(c => {
    const [x0, y0, x1, y1] = c._bb, v = val[c.code];
    return `<circle class="hotring${v < 0 ? ' neg' : ''}" cx="${(x0 + x1) / 2}" cy="${(y0 + y1) / 2}" r="${(Math.max(x1 - x0, y1 - y0) / 2 + 7).toFixed(1)}"><title>${esc(m.names[c.code] || c.code)}: ${sci(v)} ${u} (${pct(v / m.score)})</title></circle>`;
  }).join('') : '';
  return { fillOf, hot, legend, note, rings };
}
// the options changed by a slider: the countries recoloured in place, without drawing the map again
export function repaintMap() {
  const m = S.rmap; if (!m || !document.querySelector('.rmap')) return;
  const val = mapValues(m), p = mapPaint(m, val), o = mapOpts();
  document.querySelectorAll('.rmap path[data-c]').forEach(el => { const f = p.fillOf(val[el.dataset.c]); el.style.fill = f; el.style.stroke = f; });
  document.querySelectorAll('.rmap circle[data-v]').forEach(el => el.classList.toggle('faint', !p.hot(Number(el.dataset.v))));
  const set = (id, h) => { const el = document.getElementById(id); if (el) el.innerHTML = h; };
  set('mapLegend', p.legend); set('mapHotNote', p.note); set('mapRings', p.rings); set('mapDecOut', esc(decLabel(o.decades))); set('mapHotOut', esc(hotLabel(o.hot)));
}
export function setMapOpt(k, v) {
  S.mapOpts = clean({ ...mapOpts(), [k]: v });
  try { localStorage.setItem('wb-map', JSON.stringify(S.mapOpts)); } catch (_) { /* storage unavailable */ }
}

function tKarte() {
  const m = S.rmap, u = esc(S.calc.method_unit);
  if (!m) return `<p class="muted">${t('Lädt …')}</p>`;
  const spread = S.mapSpread !== false, val = mapValues(m), o = mapOpts(), paint = mapPaint(m, val);
  const share = v => m.score ? pct(v / m.score) : '';
  const tip = (label, v) => `<title>${esc(label)}${v ? `: ${sci(v)} ${u} (${share(v)})` : ''}</title>`;
  const pmax = Math.max(1e-300, ...m.points.map(p => Math.abs(p.value)));
  const dot = p => `<circle data-v="${p.value}" class="${paint.hot(p.value) ? '' : 'faint'}" cx="${((p.lon + 180) * MAP_W / 360).toFixed(1)}" cy="${((90 - p.lat) * MAP_H / 180).toFixed(1)}" r="${(3 + 7 * Math.sqrt(Math.abs(p.value) / pmax)).toFixed(1)}" style="fill:var(${p.value < 0 ? '--neg' : '--fg'})">${tip(p.name, p.value)}</circle>`;
  const ready = S.st.regional?.layer?.ready, shapes = ready && S.worldMap?.countries;
  const ctl = `<div class="row mapctl">
      <span>${t('Farbskala')}</span>
      <div class="seg" role="group" aria-label="${t('Farbskala')}" title="${t('Wie stark ein Land gefärbt ist. Logarithmisch: jede Zehnerpotenz eine Stufe, so sind auch kleine Beiträge zu sehen. Linear: im Verhältnis zum grössten Land, nur die grossen fallen auf. Nach Rang: fünf Stufen mit je gleich vielen Ländern.')}">${[['log', t('logarithmisch')], ['lin', t('linear')], ['rank', t('nach Rang')]].map(([k, l]) => `<button data-act="mapscale" data-k="${k}" aria-pressed="${o.scale === k}">${l}</button>`).join('')}</div>
      ${o.scale === 'log' ? `<label class="row" title="${t('Wie weit die Farbe unter das grösste Land reicht; was kleiner ist, bekommt die hellste Stufe. Weniger Zehnerpotenzen heben die grössten Länder hervor, mehr zeigen auch die kleinen.')}">${t('Spannweite')} <input type="range" id="mapDec" min="${DECADES.min}" max="${DECADES.max}" step="1" value="${o.decades}" aria-label="${t('Spannweite')}"> <output id="mapDecOut" class="nw">${esc(decLabel(o.decades))}</output></label>` : ''}
      <label class="row" title="${t('Länder unter diesem Anteil an der Wirkung bleiben grau, so stechen die Hot Spots hervor; Punkte darunter werden blass.')}">${t('Hervorheben')} <input type="range" id="mapHot" min="0" max="${HOT_STEPS.length - 1}" step="1" value="${HOT_STEPS.indexOf(o.hot)}" aria-label="${t('Hervorheben')}"> <output id="mapHotOut" class="nw">${esc(hotLabel(o.hot))}</output></label>
    </div>`;
  const map = shapes ? `${ctl}<div class="rmap"><svg viewBox="0 0 ${MAP_W} ${MAP_H}" role="img" aria-label="${t('Karte der Wirkung nach Land')}">${shapes.map(c => { const f = paint.fillOf(val[c.code]); return `<path data-c="${esc(c.code)}" d="${c.d}" fill-rule="evenodd" style="fill:${f};stroke:${f}">${tip(m.names[c.code] || c.code, val[c.code])}</path>`; }).join('')}${m.points.map(dot).join('')}<g id="mapRings">${paint.rings}</g></svg></div>
      <div class="maplegend" id="mapLegend">${paint.legend}</div><p class="muted" id="mapHotNote" style="margin:0;font-size:13px">${paint.note}</p>`
    : ready ? `<p class="muted">${t('Lädt …')}</p>`
      : `<div class="warnbox" style="align-items:center"><span>${t('Die Karte zeichnet die Länder der Regionalisierungsschicht; sie ist noch nicht geladen.')}</span><button class="btn small" data-act="odata-open">${t('Offene Daten herunterladen …')}</button></div>`;
  const list = (rows, label) => rows.length ? `<h3>${label}</h3><div class="tblwrap"><table class="tbl"><tbody>${rows.map(x => `<tr><td class="nw">${esc(x.location || '–')}</td><td class="muted">${esc(x.name || '')}</td><td class="num nw">${sci(x.value)} ${u}</td><td class="num nw muted">${share(x.value)}</td></tr>`).join('')}</tbody></table></div>` : '';
  const countries = Object.entries(val).filter(([, v]) => v).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).map(([c, v]) => ({ location: c, name: m.names[c], value: v }));
  const more = countries.length - 15;
  return `${explain(t('<b>Wo</b> entsteht die Wirkung? Jedes Land ist nach der Wirkung der Prozesse dort gefärbt: ihre direkten Emissionen und Ressourcennutzungen in der ganzen Lieferkette, wie «nach Ort» bei den Beiträgen. Eine Region wie RER wird auf ihre Länder verteilt, mit den Gewichten, mit denen auch ihre Faktoren gemittelt werden; global (GLO) und Rest der Welt (RoW) haben kein Land und stehen in der Liste. Punkte sind Prozesse eigener Modelle mit Koordinaten.'))}
  <section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px"><h3>${t('Wo entsteht die Wirkung?')}</h3>
      <label class="row" style="gap:6px;font-size:13.5px" title="${t('Eine Region (z.B. RER) wird mit den Gewichten auf ihre Länder verteilt, mit denen auch ihre Faktoren gemittelt werden: Produktionsmenge, Output ihrer Branche in EXIOBASE, BIP oder gleich. Ausgeschaltet zeigt die Karte nur Länder und Punkte; die Regionen stehen in der Liste.')}"><input type="checkbox" id="mapSpread" ${spread ? 'checked' : ''}> ${t('Regionen auf ihre Länder verteilen')}</label></div>
    ${map}
    ${list(countries.slice(0, 15), t('Länder'))}${more > 0 ? `<p class="muted" style="font-size:13px;margin:0">${t('{n} weitere Länder', { n: nf(more) })}</p>` : ''}
    ${spread ? '' : list(m.regions, t('Regionen'))}
    ${list(m.apart, t('Ohne Land (global, Rest der Welt)'))}
  </section>`;
}

// the resolution of the method's factors: global, by country, by spatial unit
function resChip(r) {
  const x = resolutionOfSummary(r.regional);
  return `<span class="chip" title="${esc(t('Räumliche Auflösung der Faktoren dieser Methode') + ': ' + resolutionText(x))}">${RES_SYMBOL[x.level]} ${esc(resolutionShort(x))}</span>`;
}

function tKategorien() {
  const c = S.cats, fams = families(), all = c.a === '*', names = topicNames();
  const opt = (sel, none) => (none ? `<option value="">${t('— keine —')}</option>` : '') + familyOptions(fams, sel);
  // the impact categories the chosen methods have (all methods: every one in the project)
  const inFam = S.st.methods.filter(m => all || m.family === c.a || m.family === c.b);
  const topics = Object.keys(names).filter(k => inFam.some(m => m.topic === k));
  const controls = `${explain(t('Alle Wirkungskategorien einer Methode auf einen Blick, auf Wunsch eine zweite Methode daneben (z.B. EF 3.1 und ökologische Knappheit). Mit «Alle Methoden» und einer Wirkungskategorie (z.B. Klimawandel oder Toxizität) stehen die Ergebnisse aller Methoden für diese Kategorie untereinander. Balken vergleichen nur Werte mit derselben Einheit. Klick auf eine Kategorie zeigt ihre Beiträge.'))}
  <section class="card row" style="justify-content:space-between">
    <span class="muted" style="font-size:13.5px">${c.res ? t('{n} Kategorien', { n: c.res.families.reduce((a, f) => a + f.rows.length, 0) }) : ''}</span>
    <div class="row"><label class="f">${t('Methode')}<select id="catA"><option value="*" ${all ? 'selected' : ''}>${t('Alle Methoden')}</option>${opt(c.a)}</select></label>
      ${all ? '' : `<label class="f">${t('Daneben')}<select id="catB">${opt(c.b, true)}</select></label>`}
      <label class="f">${t('Wirkungskategorie')}<select id="catTopic">${all ? '' : `<option value="">${t('Alle Kategorien')}</option>`}${topics.map(k => `<option value="${k}" ${k === c.topic ? 'selected' : ''}>${esc(names[k])}</option>`).join('')}</select></label></div></section>`;
  if (!c.res) return controls + busy();
  const cur = mKey(S.method);
  // bars compare values with the same unit only
  const rowsOf = list => {
    const max = {}, n = {}, u = r => (r.unit || '').toLowerCase();
    list.forEach(r => { max[u(r)] = Math.max(max[u(r)] || 1e-300, Math.abs(r.value)); n[u(r)] = (n[u(r)] || 0) + 1; });
    const bars = Object.values(n).some(x => x > 1);
    return { bars, html: (r, fi, i, fam) => `<tr ${mKey(r.method) === cur ? 'class="sel"' : ''}>${fam !== undefined ? `<td class="muted">${esc(familyLabel(fam))}</td>` : ''}<td><button class="linkbtn" data-act="cat-open" data-k="${fi}:${i}" title="${t('Beiträge zu dieser Kategorie zeigen')}">${esc(methodLabel(methodInfo(r.method)))}</button></td>
      <td class="num nw">${sci(r.value)}</td><td class="muted nw">${esc(r.unit)}</td>${bars ? `<td style="width:24%">${n[u(r)] > 1 ? `<span class="minibar"><i class="${r.value < 0 ? 'neg' : ''}" style="width:${Math.abs(r.value) / max[u(r)] * 100}%"></i></span>` : ''}</td>` : ''}</tr>` };
  };
  const head = (withFam, bars) => `<thead><tr>${withFam ? `<th>${t('Methode')}</th>` : ''}<th>${t('Kategorie')}</th><th>${t('Wert')}</th><th>${t('Einheit')}</th>${bars ? '<th></th>' : ''}</tr></thead>`;
  if (all) {  // one table: every method's categories of this kind
    const flat = c.res.families.flatMap((f, fi) => f.rows.map((r, i) => ({ r, fi, i, fam: f.family })));
    if (!flat.length) return controls + `<p class="empty">${t('Keine Methode hat diese Kategorie.')}</p>`;
    const R = rowsOf(flat.map(x => x.r));
    return `${controls}<section class="card" style="display:flex;flex-direction:column;gap:10px;min-width:0"><h3>${esc(names[c.topic] || '')} · ${t('{n} Methoden', { n: c.res.families.length })}</h3>
      <div class="tblwrap"><table class="tbl">${head(true, R.bars)}<tbody>${flat.map(x => R.html(x.r, x.fi, x.i, x.fam)).join('')}</tbody></table></div></section>`;
  }
  const card = (f, fi) => {
    const R = rowsOf(f.rows);
    return `<section class="card" style="display:flex;flex-direction:column;gap:10px;min-width:0"><h3>${esc(familyLabel(f.family))}</h3>
      ${f.rows.length ? `<div class="tblwrap"><table class="tbl">${head(false, R.bars)}<tbody>${f.rows.map((r, i) => R.html(r, fi, i)).join('')}</tbody></table></div>` : `<p class="muted">${t('Keine Kategorie dieser Art.')}</p>`}</section>`;
  };
  return `${controls}<div class="catgrid ${c.res.families.length > 1 ? 'two' : ''}">${c.res.families.map(card).join('')}</div>`;
}

// ---------- single score: EF 3.1, ReCiPe 2016 endpoint, total UBP of ecological scarcity 2021 ----------

// the sets the project's methods allow (by project and number of methods); the score of the chosen set
const ssKey = () => JSON.stringify([S.fu.id, S.fu.amount, S.st.journal.length, S.st.changes.length, S.st.completion?.enabled, S.st.flowmap?.enabled, S.ss.set, S.ss.w]);
export async function loadSS() {
  const s = S.ss, k = S.st.project + '|' + S.st.methods.length + '|' + S.fu.id;
  if (s.setsKey !== k) { s.sets = (await api(`/api/singlescore/sets?id=${encodeURIComponent(S.fu.id)}`)).sets; s.setsKey = k; s.res = null; }
  if (!s.sets.length) return;
  const ok = x => x && x.coverage !== 'missing';
  if (!s.sets.some(x => x.id === s.set) || (!s.picked && !ok(s.sets.find(x => x.id === s.set)))) { s.set = (s.sets.find(ok) || s.sets[0]).id; s.w = null; }
  if (s.res && s.res._key === ssKey()) return;
  s.error = null;
  try { s.res = await api('/api/singlescore', { id: S.fu.id, amount: S.fu.amount, set: s.set, weighting: s.w }); s.res._key = ssKey(); }
  catch (e) { s.res = null; s.error = e.message; }
}

function tEinzelwert() {
  const s = S.ss, r = s.res;
  const intro = explain(t('Ein <b>Einzelwert</b> fasst die Wirkungskategorien einer Methode in einer Zahl zusammen. <b>EF 3.1</b>: jede der 16 Kategorien geteilt durch die Jahreswirkung einer Person (Normalisierung), mal ihr Gewicht, in Millipunkten (mPt). <b>ReCiPe 2016 Endpoint</b>: menschliche Gesundheit, Ökosysteme und Ressourcen, normalisiert und gewichtet, in Punkten (1000 Pt sind die Jahreswirkung einer Person). <b>Ökologische Knappheit 2021</b>: die Ökofaktoren gewichten schon, der Einzelwert ist das Total in UBP. Gewichten ist eine Wertung: wer vergleicht, schaut auch auf die Kategorien.'));
  if (!s.sets) return intro + busy();
  if (!s.sets.length) return intro + `<p class="empty">${t('In diesem Projekt fehlen die Methoden für einen Einzelwert: EF 3.1, ReCiPe 2016 Endpoint oder ökologische Knappheit 2021.')}</p>`;
  const cur = s.sets.find(x => x.id === s.set) || s.sets[0];
  const w = s.w || cur.weighting;
  const found = cur.kind === 'ef31' ? t('{n} von 16 Kategorien', { n: cur.found }) : cur.kind === 'recipe2016' ? t('{n} von 3 Schutzgütern', { n: cur.found }) : t('{n} Kategorien', { n: cur.found });
  const controls = `<section class="card row" style="justify-content:space-between">
    <span class="muted" style="font-size:13.5px">${found}</span>
    <div class="row"><label class="f">${t('Einzelwert')}<select id="ssSel">${s.sets.map(x => `<option value="${esc(x.id)}" ${x.id === cur.id ? 'selected' : ''}>${esc(x.label)}${x.coverage === 'missing' ? ' · ' + t('unvollständig für dieses Produkt') : ''}</option>`).join('')}</select></label>
      ${cur.kind === 'recipe2016' ? `<label class="f" title="${t('Gewichte der Schutzgüter (Panel von Eco-indicator 99): I/I individualistisch, H/A hierarchistisch mit Durchschnittsgewichten, H/H hierarchistisch, E/E egalitär')}">${t('Gewichtung')}<select id="ssW">${cur.weightings.map(x => `<option value="${esc(x)}" ${x === w ? 'selected' : ''}>${esc(x)}${x === cur.weighting ? ' · ' + t('Standard für {p}', { p: cur.perspective }) : ''}</option>`).join('')}</select></label>` : ''}</div></section>`;
  if (s.error) return intro + controls + `<div class="warnbox"><b>${t('Hinweis')}</b><span>${esc(s.error)}</span></div>`;
  if (!r) return intro + controls + busy();
  const weighted = r.kind !== 'es2021', recipe = r.kind === 'recipe2016';
  const num = (v, digits) => v === null || v === undefined ? '–' : v.toLocaleString(locale(), { maximumFractionDigits: digits });
  // ReCiPe: the three areas of protection with their sums; the table by area, the largest first
  const areas = recipe ? [...new Set(r.rows.map(x => x.group))].map(g => ({ g, v: r.rows.filter(x => x.group === g).reduce((a, x) => a + x.score, 0) })).sort((a, b) => Math.abs(b.v) - Math.abs(a.v)) : [];
  const rows = recipe ? areas.flatMap(a => r.rows.filter(x => x.group === a.g)) : r.rows;
  const td = v => `<td class="num nw" style="text-align:right">${v}</td>`;
  const head = `<tr>${recipe ? `<th>${t('Schutzgut')}</th>` : ''}<th>${t('Kategorie')}</th><th style="text-align:right">${t('Ergebnis')}</th><th>${t('Einheit')}</th>${weighted ? `<th style="text-align:right" title="${t('Die Jahreswirkung einer Person (Welt)')}">${t('Normalisierung pro Person')}</th><th style="text-align:right" title="${t('Ergebnis geteilt durch die Normalisierung: Personenjahre')}">${t('Normalisiert')}</th><th style="text-align:right">${r.kind === 'ef31' ? t('Gewicht (%)') : t('Gewicht (Pt)')}</th><th style="text-align:right">${esc(r.unit)}</th>` : ''}<th style="text-align:right">${t('Anteil')}</th></tr>`;
  const body = rows.map(x => `<tr>${recipe ? `<td class="muted">${esc(x.group || '')}</td>` : ''}<td><button class="linkbtn" data-act="ss-open" data-k="${r.rows.indexOf(x)}" title="${t('Beiträge zu dieser Kategorie zeigen')}">${esc(x.label)}</button>${x.coverage === 'missing' ? ` <span class="chip hot">${t('nicht bewertet')}</span>` : x.coverage === 'mapped' ? ` <span class="chip acc">${t('bewertet (Flusszuordnung)')}</span>` : ''}</td>${td(sci(x.result))}<td class="muted nw">${esc(x.unit)}</td>${weighted ? td(sci(x.normalisation)) + td(sci(x.normalised)) + td(num(x.weight, 2)) + td(sci(x.score)) : ''}${td(x.share === null ? '–' : pct(x.share))}</tr>`).join('');
  const shown = r.rows.filter(x => Math.abs(x.score) > 0);
  return intro + controls + `<section class="card" style="display:flex;flex-direction:column;gap:12px">
    ${r.warning ? `<div class="warnbox"><b>${t('Unvollständig')}</b><span>${esc(r.warning)}</span></div>` : ''}
    <div class="row" style="justify-content:space-between;align-items:flex-end">
      <div><span class="eyebrow">${esc(r.label)}${recipe ? ' · ' + t('Gewichtung {w}', { w: esc(r.weighting) }) : ''}</span><div class="kpi"><span class="big">${sci(r.total)}</span><span class="u">${esc(r.unit)}</span></div></div>
      ${areas.length ? `<div class="row">${areas.map(a => `<span class="chip">${esc(a.g)}: <span class="num">${sci(a.v)}</span> ${esc(r.unit)}</span>`).join('')}</div>` : ''}
    </div>
    <div class="bars">${bars(shown.map(x => ({ name: x.label, categories: recipe && x.group !== x.label ? x.group : '', value: x.score })), 0, r.total, null)}</div>
  </section>
  <section class="card" style="display:flex;flex-direction:column;gap:10px"><h3>${t('Rechenweg')}</h3>
    <div class="tblwrap"><table class="tbl"><thead>${head}</thead><tbody>${body}</tbody></table></div>
    ${r.notes.length ? `<ul class="muted" style="font-size:13px;margin:0;padding-left:18px;display:flex;flex-direction:column;gap:4px">${r.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
  </section>`;
}

function tSankey() {
  const sk = S.sankey;
  const own = S.skMode === 'own';
  const covered = sk && sk.total ? sk.nodes.reduce((a, n) => a + n.direct, 0) / sk.total : null;
  const controls = `${explain(own
    ? t('Jeder Prozess erscheint <b>einmal</b>. Die Höhe eines Balkens zeigt nur, was der Prozess <b>selbst</b> ausstösst, ohne seine Lieferkette. Über alle Prozesse zusammen ergibt das genau das Gesamtergebnis. Die dünnen Linien zeigen, wer wen beliefert. Orange: mehr als 25 %. Gutschriften erscheinen in Blau.')
    : t('Jeder Prozess erscheint <b>einmal</b>. Rechts steht dein Produkt, nach links geht es in die Lieferkette. Die Breite eines Bandes zeigt, wie viel Wirkung über diese Lieferbeziehung ins Produkt fliesst, die Höhe eines Balkens die gesamte Wirkung, die ein Prozess beisteuert. Orange: mehr als 25 %. Gutschriften erscheinen in Blau.'))}
  <section class="card row" style="justify-content:space-between">
    <span class="muted" style="font-size:13.5px">${sk ? t('{n} Prozesse, {m} Verbindungen', { n: sk.nodes.length, m: sk.links.length }) + (own && covered !== null ? ' · ' + t('Eigene Beiträge der gezeigten Prozesse: {p} des Ergebnisses', { p: pct(covered) }) : '') : ''}</span>
    <div class="row">
      <label class="f">${t('Balken zeigen')}<select id="skMode"><option value="cum" ${own ? '' : 'selected'}>${t('Summe bis hierher (mit Lieferkette)')}</option><option value="own" ${own ? 'selected' : ''}>${t('Eigener Beitrag (nur direkt)')}</option></select></label>
      <label class="f">${t('Ausblenden unter')}<select id="skCut">${[0.005, 0.01, 0.02, 0.05, 0.1].map(c => `<option value="${c}" ${c === S.skCut ? 'selected' : ''}>${pct(c)}</option>`).join('')}</select></label>
      <label class="f">${t('Höchstens')}<select id="skMax">${[15, 25, 40, 60, 90].map(c => `<option value="${c}" ${c === S.skMax ? 'selected' : ''}>${t('{n} Prozesse', { n: c })}</option>`).join('')}</select></label>
    </div></section>`;
  if (!sk) return controls + busy();
  const { svg, loops } = sankeySvg(sk, S.skMode);
  const sel = S.sksel !== null ? sk.nodes.find(n => n.key === S.sksel) : null;
  const panel = sel ? `<section class="card" style="display:flex;flex-direction:column;gap:8px"><span class="eyebrow">${t('Ausgewählt')}</span><h3>${esc(sel.name)} <span class="muted">${esc(sel.location)}</span></h3>
    <p style="font-size:14px">${t('In diesem Produktsystem gebraucht: <b class="num">{amount}</b>. Wirkung inklusive Lieferkette: <b class="num">{value}</b> ({share}), davon direkt: {direct}.', { amount: `${sci(sel.amount)} ${esc(sel.unit)}`, value: `${sci(sel.value)} ${esc(U())}`, share: pct(sel.value / sk.total), direct: `${sci(sel.direct)} ${esc(U())}` })}</p>
    <div class="row"><button class="btn" data-act="open" data-k="${sel.id}" data-db="${esc(sel.database || '')}">${t('Datenblatt')}</button><button class="btn" data-act="calc-node" data-k="${sel.id}">${t('Als neues Ergebnis')}</button></div></section>`
    : `<p class="muted" style="font-size:14px">${t('Klick auf einen Balken, um Details zu sehen.')}</p>`;
  return `${controls}<section class="card" style="padding:10px"><div class="gwrap sankey">${svg}</div>${loops ? `<p class="muted" style="font-size:12.5px;padding:6px 8px 0">${t('{n} Rückkopplung(en) in der Lieferkette sind nicht gezeichnet.', { n: loops })}</p>` : ''}</section>${panel}`;
}

function tTree() {
  const g = S.graph, at = S.gpath.at(-1);
  const controls = `${explain(t('Links steht dein Produkt, nach rechts geht es tiefer in die Lieferkette. Hier ist jeder Weg ein eigener Ast, darum kann derselbe Prozess mehrmals vorkommen. Die <b>Liniendicke</b> zeigt den Anteil an der Wirkung.'))}
  <section class="card row" style="justify-content:space-between">
    <span class="muted num" style="font-size:13.5px">${g ? t('{v} gesamt', { v: `${sci(g.total)} ${esc(U())}` }) : ''}</span>
    <div class="row">
      <label class="f">${t('Ausblenden unter')}<select id="cutSel">${[0.005, 0.01, 0.02, 0.05, 0.1].map(c => `<option value="${c}" ${c === S.cutoff ? 'selected' : ''}>${pct(c)}</option>`).join('')}</select></label>
      <label class="f">${t('Tiefe')}<select id="depSel">${[2, 3, 4, 5, 6].map(c => `<option value="${c}" ${c === S.depth ? 'selected' : ''}>${t('{n} Stufen', { n: c })}</option>`).join('')}</select></label>
    </div></section>`;
  // the way down from the product to the process the tree starts at; each step leads back up
  const path = at ? `<section class="card gpath"><nav class="row" aria-label="${t('Weg in der Lieferkette')}">
    <button class="linkbtn" data-act="gup" data-k="0">${esc(S.fu.name || S.calc?.name || '')}</button>
    ${S.gpath.map((p, i) => `<span class="muted" aria-hidden="true">›</span>${i === S.gpath.length - 1
      ? `<b aria-current="location">${esc(p.name)} <span class="muted">${esc(p.location || '')}</span></b>`
      : `<button class="linkbtn" data-act="gup" data-k="${i + 1}">${esc(p.name)}</button>`}`).join('')}</nav>
    ${g?.of ? `<p class="muted" style="font-size:13.5px">${t('Ab hier {v}: {share} des ganzen Ergebnisses. Die Anteile im Baum gelten für diesen Prozess.', { v: `${sci(g.total)} ${esc(U())}`, share: pct(g.total / g.of) })}</p>` : ''}</section>` : '';
  if (!g) return controls + path + busy();
  const sn = S.gsel !== null ? g.nodes[S.gsel] : null;
  const panel = sn ? `<section class="card" style="display:flex;flex-direction:column;gap:8px"><span class="eyebrow">${t('Ausgewählt')}</span><h3>${esc(sn.name)} <span class="muted">${esc(sn.location)}</span></h3>
    <p style="font-size:14px">${t('Auf diesem Ast braucht es <b class="num">{amount}</b> davon. Wirkung inklusive allem dahinter: <b class="num">{impact}</b> ({share}). Direkt in diesem Prozess: {direct}.', { amount: `${sci(sn.amount)} ${esc(sn.unit)}`, impact: `${sci(sn.impact)} ${esc(U())}`, share: pct(sn.share), direct: `${sci(sn.direct)} ${esc(U())}` })}</p>
    <div class="row"><button class="btn" data-act="open" data-k="${sn.id}" data-db="${esc(sn.database || '')}">${t('Datenblatt')}</button><button class="btn" data-act="calc-node" data-k="${sn.id}">${t('Als neues Ergebnis')}</button></div></section>`
    : `<p class="muted" style="font-size:14px">${t('Klick auf einen Prozess: Der Baum beginnt dann bei ihm, so gehst du Schritt für Schritt tiefer in die Lieferkette.')}</p>`;
  return `${controls}${path}<section class="card" style="padding:10px"><div class="gwrap">${treeSvg(g)}</div></section>${panel}`;
}

const cfLabel = () => ({ own: t('bewertet'), mapped: t('bewertet (Flusszuordnung)'), completed: t('bewertet (ergänzt)'), none: t('nicht bewertet') });
export function invRows() {
  const q = S.invQ.trim().toLowerCase(), f = S.invF;
  let rows = (S.inv || []).filter(r => (!q || (r.name + ' ' + r.categories).toLowerCase().includes(q)) && (!f || r.status === f));
  // flows without a factor: first those whose name has a factor in another sub-compartment, by the size of the estimate
  if (f === 'none') rows = [...rows].sort((a, b) => Math.abs(b.estimate || 0) - Math.abs(a.estimate || 0) || ('estimate' in b) - ('estimate' in a));
  if (f === 'completed') rows = [...rows].sort((a, b) => Math.abs(b.amount * b.factor) - Math.abs(a.amount * a.factor));
  return rows;
}
function tInventar() {
  const inv = S.inv;
  if (!inv) return busy();
  const rows = invRows(), u = esc(S.calc.method_unit), lab = cfLabel(), f = S.invF;
  const shown = rows.slice(0, 400);
  const n = k => inv.filter(r => r.status === k).length;
  const extraHead = f === 'none' ? `<th>${t('Gleichnamiger Fluss mit Faktor')}</th><th style="text-align:right" title="${t('Menge mal Faktor des gleichnamigen Flusses. Eine Schätzung, kein Ergebnis: die Methode bewertet diesen Fluss nicht.')}">${t('Schätzung')} (${u})</th>`
    : f === 'completed' ? `<th style="text-align:right">${t('Faktor')}</th><th>${t('Übernommen von')}</th><th style="text-align:right">${t('Beitrag')} (${u})</th>` : '';
  const extra = r => f === 'none' ? `<td class="muted">${r.namesake ? esc(r.namesake.categories) + ' · ' + sci(r.namesake.factor) : ''}</td><td class="num nw" style="text-align:right">${'estimate' in r ? '≈ ' + sci(r.estimate) : ''}</td>`
    : f === 'completed' ? `<td class="num nw" style="text-align:right">${sci(r.factor)}</td><td class="muted">${esc(r.source)}</td><td class="num nw" style="text-align:right">${sci(r.amount * r.factor)}</td>` : '';
  return `${explain(t('Das <b>Sachbilanz-Inventar</b>: alle Stoffe, die über die ganze Lieferkette in die Umwelt gehen oder ihr entnommen werden, für die gewählte Menge. Die Spalte «Methode» zeigt, ob die gewählte Wirkungsmethode den Fluss bewertet: so sieht man, was in den Daten steht, aber nicht ins Ergebnis eingeht.'))}
  <section class="card" style="display:flex;flex-direction:column;gap:10px">
    <div class="row" style="justify-content:space-between"><h3>${t('Inventar · {n} Stoffflüsse', { n: nf(inv.length) })}</h3>
      <div class="row"><select id="invF" aria-label="${t('Nach Bewertung filtern')}"><option value="">${t('alle Flüsse')}</option><option value="none" ${f === 'none' ? 'selected' : ''}>${t('nur nicht bewertete ({n})', { n: nf(n('none')) })}</option>${n('completed') ? `<option value="completed" ${f === 'completed' ? 'selected' : ''}>${t('nur ergänzte ({n})', { n: nf(n('completed')) })}</option>` : ''}</select>
        <input type="search" id="invQ" placeholder="${t('Filtern, z.B. carbon dioxide')}" value="${esc(S.invQ)}" aria-label="${t('Inventar filtern')}"><button class="btn small" data-act="csv-inv">${t('Als CSV')}</button>${S.calc.factors.completable ? `<button class="btn small" data-act="csv-completed" title="${t('Alle Faktoren, die die Ergänzung dieser Methode gibt: Fluss, Kompartiment, Faktor, Herkunft')}">${t('Ergänzte Faktoren als CSV')}</button>` : ''}${S.calc.regional?.available ? `<button class="btn small" data-act="csv-regional" title="${t('Alle Faktoren nach Ort dieser Methode: Fluss, Ort, Faktor, normaler Faktor, Herkunft')}">${t('Faktoren nach Ort als CSV')}</button>` : ''}</div></div>
    ${f === 'none' ? `<p class="muted" style="font-size:13px">${t('Zuoberst die Flüsse, deren Name in einem anderen Subkompartiment desselben Kompartiments einen Faktor hat. Die Schätzung ist Menge mal dieser Faktor: ein Hinweis, wo die Methode eine Lücke haben könnte, kein Ergebnis.')}</p>` : ''}
    <div class="tblwrap"><table class="tbl" id="invTbl"><thead><tr><th>${t('Stoff')}</th><th>${t('Kompartiment')}</th><th style="text-align:right">${t('Menge')}</th><th>${t('Einheit')}</th><th>${t('Methode')}</th>${extraHead}</tr></thead><tbody>
      ${shown.map(r => `<tr data-status="${r.status}"><td>${esc(r.name)}</td><td class="muted">${esc(r.categories)}</td><td class="num nw" style="text-align:right">${sci(r.amount)}</td><td class="muted">${esc(r.unit)}</td><td><span class="chip ${r.status === 'none' ? ('estimate' in r ? 'hot' : '') : r.status === 'own' ? '' : 'acc'}">${lab[r.status]}</span></td>${extra(r)}</tr>`).join('')}
    </tbody></table></div>
    ${rows.length > shown.length ? `<p class="muted" style="font-size:13px">${t('{n} weitere. Filtere oder lade die CSV herunter.', { n: nf(rows.length - shown.length) })}</p>` : ''}
  </section>`;
}

function tProfil() {
  const r = S.calc;
  const prof = r.profile.filter(p => Math.abs(p.value) > 1e-12);
  const pTot = prof.reduce((a, p) => a + p.value, 0);
  return `${explain(t('Das Umweltprofil nach der Schweizer Methode der ökologischen Knappheit 2021: Alle Umweltbelastungen werden in Umweltbelastungspunkte (UBP) umgerechnet und lassen sich so vergleichen.'))}
  <section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="justify-content:space-between"><h3>${t('Umweltprofil · ökologische Knappheit 2021')}</h3><span class="num muted">${t('{v} UBP gesamt', { v: sci(pTot) })}</span></div>
    <div class="bars">${bars(prof.map(p => ({ name: p.name, value: p.value })), 0, pTot, null)}</div>
  </section>`;
}

function tWarum() {
  const w = S.why;
  if (!w) return busy();
  const max = Math.max(...w.parts.map(p => Math.abs(p.contribution || 0)), Math.abs(w.rest), 1e-300);
  const sign = v => v > 0 ? '+' : v < 0 ? '−' : '';
  const row = (label, sub, v, share) => `<tr><td>${label}${sub ? `<br><span class="muted" style="font-size:13px">${sub}</span>` : ''}</td>
    <td class="num nw" style="text-align:right">${v === null ? '–' : sign(v) + sci(Math.abs(v))}</td>
    <td><div class="share"><div class="t"><i class="${v < 0 ? 'neg' : 'hot'}" style="width:${v === null ? 0 : Math.abs(v) / max * 100}%"></i></div><span>${share === null ? '' : pct(share)}</span></div></td></tr>`;
  const rows = w.parts.map(p => row(
    p.kind === 'input' ? t('<b>{input}</b> <span class="muted">als Input von</span> {activity} <span class="muted">{location}</span>', { input: esc(p.input), activity: esc(p.activity), location: esc(p.location || '') })
      : t('<b>{input}</b> <span class="muted">Emission von</span> {activity} <span class="muted">{location}</span>', { input: esc(p.input), activity: esc(p.activity), location: esc(p.location || '') }),
    t('{old} → {new} {unit} pro Einheit; im Produktsystem gebraucht: {used}×', { old: sci(p.old), new: sci(p.new), unit: esc(p.unit || ''), used: sci(p.used) }), p.contribution, p.share)).join('');
  const restRow = Math.abs(w.rest) > 1e-9 * Math.max(Math.abs(w.score_original), 1e-300)
    ? row(t('<b>Nicht erklärt</b> <span class="muted">(Änderungen, die nicht in dieser App gemacht wurden)</span>'), '', w.rest, w.difference ? w.rest / w.difference : null) : '';
  return `${explain(t('Die Arbeitskopie gibt ein anderes Ergebnis als das Original. Hier steht, <b>welche deiner Änderungen wie viel davon ausmacht</b>. Die Teile summieren sich <b>exakt</b> zur Differenz (kein Näherungswert). Jeder Teil gilt «mit allen anderen Änderungen schon eingerechnet».'))}
  <section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="justify-content:space-between;align-items:flex-end">
      <div><span class="eyebrow">${t('Original ({name})', { name: esc(w.original) })}</span><div class="kpi"><span class="big">${sci(w.score_original)}</span><span class="u">${esc(w.unit)}</span></div></div>
      <div><span class="eyebrow">${t('Arbeitskopie')}</span><div class="kpi"><span class="big">${sci(w.score_copy)}</span><span class="u">${esc(w.unit)}</span></div></div>
      <div><span class="eyebrow">${t('Differenz')}</span><div class="kpi"><span class="big">${sign(w.difference)}${sci(Math.abs(w.difference))}</span><span class="u">${pct(w.score_original ? w.difference / Math.abs(w.score_original) : 0)}</span></div></div>
    </div>
    <div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Änderung')}</th><th style="text-align:right">${t('Beitrag ({unit})', { unit: esc(w.unit) })}</th><th>${t('Anteil an der Differenz')}</th></tr></thead><tbody>${rows}${restRow}</tbody></table></div>
    <p class="muted" style="font-size:12.5px">${t('Summe der Teile: {sum}, Differenz: {diff}.', { sum: `<span class="num">${sci(w.explained)}</span> ${esc(w.unit)}`, diff: `<span class="num">${sci(w.difference)}</span> ${esc(w.unit)}` })}</p>
  </section>`;
}

// ---------- versions: the same product in another version of the background data ----------

export async function loadTargets() {
  const v = S.ver;
  if (!v.project || !S.st.projects.some(p => p.name === v.project && !p.legacy)) {
    // default: another database of this project if there is one, else the first other project
    const own = S.st.databases.filter(d => d.role === 'background' && d.name !== S.fu.database);
    v.project = own.length ? S.st.project : (S.st.projects.find(p => !p.legacy && p.name !== S.st.project)?.name || S.st.project);
    v.targets = null;
  }
  if (!v.targets) {
    v.targets = (await api(`/api/versions/targets?project=${encodeURIComponent(v.project)}`))
      .filter(d => !(v.project === S.st.project && d.name === S.fu.database));
    if (!v.targets.some(d => d.name === v.database)) v.database = v.targets[0]?.name || null;
  }
}

function tVersionen() {
  const v = S.ver, w = v.res;
  const projects = S.st.projects.filter(p => !p.legacy);
  const sign = x => x > 0 ? '+' : x < 0 ? '−' : '';
  const form = `<section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="align-items:flex-end">
      <label class="f">${t('Projekt der anderen Version')}<select id="verProj" ${v.running ? 'disabled' : ''}>${projects.map(p => `<option value="${esc(p.name)}" ${p.name === v.project ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
      <label class="f">${t('Datenbank')}<select id="verDb" ${v.running ? 'disabled' : ''}>${(v.targets || []).map(d => `<option value="${esc(d.name)}" ${d.name === v.database ? 'selected' : ''}>${esc(d.name)} · ${nf(d.count)}</option>`).join('')}</select></label>
      <button class="btn primary" data-act="ver-run" ${v.database && !v.running ? '' : 'disabled'}>${w ? t('Neu vergleichen') : t('Vergleichen')}</button>
    </div>
    ${v.targets && !v.targets.length ? `<p class="empty">${t('In diesem Projekt gibt es keine andere Hintergrund-Datenbank. Wähle ein Projekt mit der anderen Version.')}</p>` : ''}
    ${v.running ? `<p class="busy" role="status">${t('Vergleiche … beim ersten Mal muss die andere Version vorbereitet werden, bei ecoinvent eine bis zwei Minuten.')}</p>` : ''}
    ${v.error ? `<div class="warnbox"><b>${t('Hinweis')}</b><span>${esc(v.error)}</span></div>` : ''}
  </section>`;
  const intro = explain(t('Dasselbe Produkt in einer anderen Version der Hintergrunddaten, zum Beispiel ecoinvent 3.10 gegen 3.11. Die Differenz wird <b>exakt</b> auf die Datensätze aufgeteilt, die sich geändert haben, und auf geänderte Charakterisierungsfaktoren. Ein Teil gilt «mit den Mengen der neuen Version und den Einheitswerten der alten». Datensätze werden über ihren Code zugeordnet, sonst über Name, Produkt, Ort und Einheit.'));
  if (!w) return intro + form;
  const max = Math.max(...w.parts.map(p => Math.abs(p.contribution)), Math.abs(w.parts_rest), Math.abs(w.flows_total), 1e-300);
  const bar = (x, share) => `<div class="share"><div class="t"><i class="${x < 0 ? 'neg' : 'hot'}" style="width:${Math.abs(x) / max * 100}%"></i></div><span>${share === null || share === undefined ? '' : pct(share)}</span></div>`;
  const rows = w.parts.map(p => `<tr class="${v.k === p.k ? 'sel' : ''}"><td><button class="linkbtn" data-act="ver-detail" data-k="${p.k}">${esc(p.name)}</button> <span class="muted">${esc(p.location || '')}</span>${p.status === 'new' ? ` <span class="chip acc">${t('neu')}</span>` : ''}<br><span class="muted" style="font-size:12.5px">${t('{n} Änderung(en); gebraucht: {used} {unit}', { n: p.changes, used: sci(p.used), unit: esc(p.unit || '') })}</span></td>
    <td class="num nw" style="text-align:right">${sign(p.contribution)}${sci(Math.abs(p.contribution))}</td><td>${bar(p.contribution, p.share)}</td></tr>`).join('');
  const extra = [
    Math.abs(w.parts_rest) > 0 ? `<tr><td class="muted">${t('Übrige geänderte Datensätze')}</td><td class="num nw" style="text-align:right">${sign(w.parts_rest)}${sci(Math.abs(w.parts_rest))}</td><td>${bar(w.parts_rest, w.difference ? w.parts_rest / w.difference : null)}</td></tr>` : '',
    Math.abs(w.flows_total) > 0 ? `<tr><td>${t('<b>Charakterisierungsfaktoren</b> der Methode geändert')}</td><td class="num nw" style="text-align:right">${sign(w.flows_total)}${sci(Math.abs(w.flows_total))}</td><td>${bar(w.flows_total, w.difference ? w.flows_total / w.difference : null)}</td></tr>` : '',
    Math.abs(w.demand) > 0 ? `<tr><td>${t('Referenzfluss des Produkts zugeordnet zu einem anderen Datensatz')}</td><td class="num nw" style="text-align:right">${sign(w.demand)}${sci(Math.abs(w.demand))}</td><td>${bar(w.demand, w.difference ? w.demand / w.difference : null)}</td></tr>` : '',
  ].join('');
  const d = v.detail;
  const detail = d ? `<section class="card" style="display:flex;flex-direction:column;gap:10px"><span class="eyebrow">${t('Geänderte Austausche')}</span>
    <h3>${esc(d.name)} <span class="muted">${esc(d.location || '')}</span></h3>
    <div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Austausch')}</th><th style="text-align:right">${t('alte Version')}</th><th style="text-align:right">${t('neue Version')}</th><th style="text-align:right">${t('Beitrag ({unit})', { unit: esc(w.unit) })}</th></tr></thead><tbody>
    ${d.rows.map(r => `<tr><td>${r.kind === 'emission' ? t('Emission') : r.kind === 'production' ? t('Referenzfluss') : t('Input')}: <b>${esc(r.name)}</b> <span class="muted">${esc(r.location || '')}</span></td>
      <td class="num nw" style="text-align:right">${sci(r.old)} ${esc(r.unit || '')}</td><td class="num nw" style="text-align:right">${sci(r.new)} ${esc(r.unit || '')}</td><td class="num nw" style="text-align:right">${sign(r.contribution)}${sci(Math.abs(r.contribution))}</td></tr>`).join('')}
    </tbody></table></div>${d.more ? `<p class="muted" style="font-size:12.5px">${t('{n} weitere kleinere Änderungen.', { n: nf(d.more) })}</p>` : ''}</section>` : '';
  const flows = w.flows.length ? `<section class="card" style="display:flex;flex-direction:column;gap:10px"><h3>${t('Geänderte Charakterisierungsfaktoren')}</h3>
    <div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Stoff')}</th><th style="text-align:right">${t('alter Faktor')}</th><th style="text-align:right">${t('neuer Faktor')}</th><th style="text-align:right">${t('Beitrag ({unit})', { unit: esc(w.unit) })}</th></tr></thead><tbody>
    ${w.flows.map(f => `<tr><td>${esc(f.name)} <span class="muted">${esc(f.categories)}</span></td><td class="num nw" style="text-align:right">${sci(f.old_cf)}</td><td class="num nw" style="text-align:right">${sci(f.new_cf)}</td><td class="num nw" style="text-align:right">${sign(f.contribution)}${sci(Math.abs(f.contribution))}</td></tr>`).join('')}
    </tbody></table></div></section>` : '';
  const pctDiff = w.version0.score ? w.difference / Math.abs(w.version0.score) : 0;
  return intro + form + `<section class="card" style="display:flex;flex-direction:column;gap:12px">
    <div class="row" style="justify-content:space-between;align-items:flex-end">
      <div><span class="eyebrow">${t('Diese Version')} · ${esc(w.version0.database)}</span><div class="kpi"><span class="big">${sci(w.version0.score)}</span><span class="u">${esc(w.unit)}</span></div></div>
      <div><span class="eyebrow">${t('Andere Version')} · ${esc(w.version1.database)}</span><div class="kpi"><span class="big">${sci(w.version1.score)}</span><span class="u">${esc(w.unit)}</span></div></div>
      <div><span class="eyebrow">${t('Differenz')}</span><div class="kpi"><span class="big">${sign(w.difference)}${sci(Math.abs(w.difference))}</span><span class="u">${pct(pctDiff)}</span></div></div>
    </div>
    <p class="muted" style="font-size:13px">${t('{changed} Datensätze tragen zur Differenz bei (neu: {new}, nicht mehr vorhanden: {removed}). Lieferkette: {n0} gegen {n1} Datensätze.', { changed: nf(w.datasets_changed), new: nf(w.datasets_new), removed: nf(w.datasets_removed), n0: nf(w.version0.datasets), n1: nf(w.version1.datasets) })}</p>
    <div class="tblwrap"><table class="tbl"><thead><tr><th>${t('Datensatz')}</th><th style="text-align:right">${t('Beitrag ({unit})', { unit: esc(w.unit) })}</th><th>${t('Anteil an der Differenz')}</th></tr></thead><tbody>${rows}${extra}</tbody></table></div>
    <p class="muted" style="font-size:12.5px">${t('Summe der Teile: {sum}, Differenz: {diff}. Klick auf einen Datensatz zeigt seine geänderten Austausche.', { sum: `<span class="num">${sci(w.explained)}</span> ${esc(w.unit)}`, diff: `<span class="num">${sci(w.difference)}</span> ${esc(w.unit)}` })}</p>
  </section>${detail}${flows}`;
}
