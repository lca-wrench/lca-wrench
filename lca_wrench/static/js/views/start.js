// Start: project overview and entry points.
'use strict';
import { S, esc, nf, icon, views, lastUse, recentFirst, mKey, methodInfo, methodLabel, familyLabel, t } from '../core.js';

const role = r => ({ background: t('Hintergrunddaten'), model: t('Eigene Modelle'), biosphere: t('Stoffflüsse'), empty: t('Leer') })[r];
// a long list on Start: the five used last, the others behind a button (S.more, per list)
const SHORT = 5;
const cut = (key, list) => list.length > SHORT && !S.more[key] ? list.slice(0, SHORT) : list;
const moreBtn = (key, n) => n > SHORT ? `<button class="linkbtn more" data-act="more" data-k="${key}" aria-expanded="${!!S.more[key]}">${S.more[key] ? t('Weniger anzeigen') : t('Alle {n} anzeigen', { n })}</button>` : '';
// names in a sentence: the first three and how many more (all of them in the tooltip)
const fewNames = names => names.length <= 3 ? esc(names.join(', '))
  : `<span title="${esc(names.join(', '))}">${esc(names.slice(0, 3).join(', '))} ${t('und {n} weitere', { n: names.length - 3 })}</span>`;

// on the multi-user server: only the imports the administration allows; new projects also from the server's templates
const allowed = k => !S.st.server || (S.st.server.imports || []).includes(k);
const serverProjects = () => S.st.server.team_project ? '' : `<section class="card newp" style="display:flex;flex-direction:column;gap:10px">
    <h2>${t('Neues Projekt')}</h2>
    <p class="muted">${t('Auf diesem Server sind die Hintergrunddaten (BAFU, ecoinvent) einmal für alle installiert. Ein neues Projekt ist eine Kopie davon: auf der <a href="/">Übersicht der Arbeitsbereiche</a> anlegen.')}</p>
    <div class="row" style="gap:8px">
      <a class="btn primary" href="/">${t('Projekt aus Vorlage anlegen')}</a>
      ${allowed('bafu2026') && S.st.bafu2026_import ? `<button class="btn" data-act="new-project" data-k="bafu2026">${t('BAFU 2026 importieren')}</button>` : ''}
      ${allowed('ecoinvent-account') ? `<button class="btn" data-act="new-project" data-k="ecoinvent-account">${t('ecoinvent importieren')}</button>` : ''}
      <button class="btn" data-act="new-project">${t('Leeres Projekt')}</button>
    </div>
  </section>`;
// new projects: empty, BAFU 2026 (sentier-brightway, offered while it is not there yet) or ecoinvent (like the Activity Browser)
const newProjects = () => S.st.server ? serverProjects() : `<section class="card newp" style="display:flex;flex-direction:column;gap:10px">
    <h2>${t('Neues Projekt')}</h2>
    <p class="muted">${t('Leer, oder gleich mit Hintergrunddaten: BAFU 2026 mit EF 3.1 (frei verfügbar) oder ecoinvent (mit eigenem Konto oder aus den heruntergeladenen Dateien, wie im Activity Browser). Bestehende Projekte bleiben unberührt.')}</p>
    <div class="row" style="gap:8px">
      ${S.st.bafu2026_import ? `<button class="btn primary" data-act="new-project" data-k="bafu2026">${t('BAFU 2026 importieren')}</button>` : ''}
      <button class="btn" data-act="new-project" data-k="ecoinvent-account">${t('ecoinvent importieren')}</button>
      <button class="btn" data-act="new-project">${t('Leeres Projekt')}</button>
    </div>
  </section>`;
// the open project has no databases yet (e.g. just created): fill it
const emptyProject = () => `<section class="card" style="display:flex;flex-direction:column;gap:10px">
    <h2>${t('Dieses Projekt ist noch leer')}</h2>
    <p class="muted">${t('Importiere Hintergrunddaten, um Prozesse zu suchen, eigene Modelle zu bauen und zu rechnen.')}</p>
    <div class="row" style="gap:8px">
      ${allowed('bafu2026') ? `<button class="btn primary" data-act="import-here" data-k="bafu2026">${t('BAFU 2026 importieren')}</button>` : ''}
      ${allowed('ecoinvent-account') ? `<button class="btn" data-act="import-here" data-k="ecoinvent-account">${t('ecoinvent mit Konto')}</button>` : ''}
      ${allowed('ecoinvent-files') ? `<button class="btn" data-act="import-here" data-k="ecoinvent-files">${t('ecoinvent aus Dateien')}</button>` : ''}
    </div>
  </section>`;

// no project open yet (first start), or the open one failed to load: choose one, or make a test copy
function vChoose() {
  const st = S.st;
  const tag = p => p.copy ? t('Arbeitskopie') : p.testcopy ? t('Testkopie') : p.legacy ? t('Activity Browser 2, nur als Kopie')
    : p.rebuild ? t('wird beim Öffnen umgebaut') : '';
  const err = st.load_error ? `<div class="warnbox"><b>${t('Das Projekt «{name}» lässt sich nicht laden.', { name: esc(st.project) })}</b><span>${esc(st.load_error)}</span><span>${t('Wähle ein anderes Projekt. Der Fehler steht auch in der Datei lca-wrench.log im Ordner von LCA Wrench.')}</span></div>` : '';
  return `${err}<section class="card" style="display:flex;flex-direction:column;gap:12px;max-width:820px">
    <h2>${t('Welches Projekt?')}</h2>
    <p class="muted">${t('LCA Wrench zeigt alle Brightway-Projekte dieses Rechners. Zum Ausprobieren mit eigenen Daten empfohlen: eine <b>Testkopie</b>. Darin lässt sich alles ändern, das Original bleibt wie es ist. Schliesse vorher den Activity Browser.')}</p>
    ${st.projects.length ? `<div class="reslist">${st.projects.map(p => `<div class="row" style="justify-content:space-between;gap:8px">
      <span>${esc(p.name)}${tag(p) ? ` <span class="muted">· ${tag(p)}</span>` : ''}</span>
      <span class="row" style="gap:6px">${p.legacy || p.name === st.project ? '' : `<button class="btn small" data-act="open-project" data-k="${esc(p.name)}">${t('Öffnen')}</button>`}${st.server?.team_project ? '' : `<button class="btn small primary" data-act="copy-project" data-k="${esc(p.name)}">${t('Testkopie anlegen')}</button>`}</span></div>`).join('')}</div>`
    : `<p class="empty">${t('Auf diesem Rechner gibt es noch kein Brightway-Projekt.')}</p>`}
  </section>${newProjects()}`;
}

// the databases of the project by role. With many: the five used last (noted in this browser, core.noteUse), the
// others behind a button. Not used here yet: the ones calculated with first, then own models, the biosphere last.
function dbRows(st) {
  const calc = new Set(st.background?.used || []);
  const rank = d => calc.has(d.name) ? 0 : d.role === 'model' ? 1 : d.role === 'biosphere' ? 3 : 2;
  const ranked = recentFirst(st.databases.map((d, i) => [d, rank(d), i]).sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(x => x[0]), 'db', d => d.name);
  const shown = new Set(cut('db', ranked));
  const count = d => `${nf(d.count)} ${d.role === 'biosphere' ? (d.count === 1 ? t('Stofffluss') : t('Stoffflüsse')) : d.count === 1 ? t('Prozess') : t('Prozesse')}`;
  return ['model', 'background', 'biosphere', 'empty'].map(r => [r, ranked.filter(d => d.role === r && shown.has(d))]).filter(([, l]) => l.length)
    .map(([r, l]) => `<tr><td colspan="2" class="eyebrow" style="padding-top:12px">${role(r)}</td></tr>` + l.map(d => `<tr class="dbrow"><td>${d.role === 'model' ? `<button class="linkbtn" data-act="open-db" data-k="${esc(d.name)}">${esc(d.name)}</button>` : esc(d.name)}</td><td class="num nw" style="text-align:right">${count(d)}</td></tr>`).join('')).join('')
    + (ranked.length > SHORT ? `<tr class="morerow"><td colspan="2">${moreBtn('db', ranked.length)}</td></tr>` : '');
}

// which background databases the calculation uses: one, several combined, or all process data (automatic)
// background data on top of another (HESTIA): named with the database(s) below it
const kindName = o => (o.base || []).length ? t('Prozessdaten auf {base}', { base: esc(o.base.join(', ')) })
  : ({ lci: t('Prozessdaten'), scenario: t('Szenario (premise)'), mrio: t('Input-Output (EXIOBASE)') })[o.kind] || o.kind;
function backgroundCard() {
  const bg = S.st.background;
  if (!bg || !S.st.databases.some(d => d.role === 'background')) return '';
  if (!S.bgForm) S.bgForm = { mode: bg.mode, single: bg.mode === 'single' ? bg.databases[0] : bg.options[0]?.name, multi: new Set(bg.mode === 'auto' ? [] : bg.databases) };
  const f = S.bgForm;
  const radio = (v, label) => `<label class="row" style="gap:6px"><input type="radio" name="bgMode" value="${v}" ${f.mode === v ? 'checked' : ''}> ${label}</label>`;
  const notes = [];
  if (bg.substituted) notes.push(t('{n} Inputs der Modelle kommen aus dem gewählten Hintergrund statt aus der Datenbank, mit der sie verknüpft sind (gleicher Datensatz dort).', { n: bg.substituted }));
  if (bg.pulled.length) notes.push(t('Für Inputs ohne Gegenstück wird zusätzlich gerechnet mit: {list}.', { list: esc(bg.pulled.join(', ')) }));
  const removable = bg.options.filter(o => o.removable);
  return `<section class="card" id="bgCard" style="display:flex;flex-direction:column;gap:12px">
    <h2>${t('Hintergrunddaten für die Rechnung')}</h2>
    <p class="muted">${t('Ein Projekt kann mehrere Hintergrund-Datenbanken haben: BAFU, ecoinvent, Zukunftsszenarien von premise oder EXIOBASE. Mit <b>einer Datenbank</b> rechnen die Modelle auf genau dieser; Inputs aus einer anderen werden durch denselben Datensatz dort ersetzt (z.B. ecoinvent heute → Szenario 2040). <b>Kombiniert</b> rechnet mit mehreren zugleich, etwa ecoinvent für Material und EXIOBASE für Dienstleistungen in Euro (hybride Ökobilanz).')}</p>
    <div class="row" style="gap:16px;flex-wrap:wrap;font-size:14px">${radio('single', t('Eine Datenbank'))}${radio('combined', t('Mehrere kombinieren'))}${radio('auto', t('Automatisch: alle Prozessdaten'))}</div>
    ${f.mode === 'single' ? `<label class="f" style="max-width:520px">${t('Datenbank')}<select id="bgSingle">${bg.options.map(o => `<option value="${esc(o.name)}" ${o.name === f.single ? 'selected' : ''}>${esc(o.name)} · ${kindName(o)}</option>`).join('')}</select></label>`
      : f.mode === 'combined' ? `<div class="bggrid">${bg.options.map(o => `<label class="row" style="gap:6px;font-size:14px;flex-wrap:nowrap;align-items:baseline"><input type="checkbox" data-bgdb="${esc(o.name)}" ${f.multi.has(o.name) ? 'checked' : ''}> <span>${esc(o.name)} <span class="muted">· ${kindName(o)}</span></span></label>`).join('')}</div>`
      : `<p class="muted" style="font-size:13.5px">${t('Alle Prozessdaten zusammen, ohne Szenarien und Input-Output-Tabellen (so rechnete LCA Wrench bisher).')}</p>`}
    <div class="row" style="gap:10px;align-items:center"><button class="btn primary" data-act="bg-apply">${t('Übernehmen')}</button>
      <span class="muted" style="font-size:13px">${t('Jetzt gerechnet mit: {list}', { list: fewNames(bg.used) })}</span></div>
    ${notes.length ? `<p class="muted" style="font-size:13px">${notes.join(' ')}</p>` : ''}
    <div class="row" style="gap:12px 28px;align-items:flex-start">
      <div><div class="eyebrow" style="margin:6px 0 8px">${t('Datenbank hinzufügen')}</div>
        <button class="btn primary" data-act="add-db" title="${t('ecoinvent, BAFU 2026, ein Zukunftsszenario (premise), EXIOBASE, REX oder HESTIA: die Auswahl folgt im Dialog')}">${t('Datenbank hinzufügen …')}</button></div>
      ${removable.length ? `<div style="min-width:0"><div class="eyebrow" style="margin:6px 0 8px">${t('Hinzugefügte Datenbank entfernen')}</div>
        <div class="row" style="gap:8px;flex-wrap:nowrap"><select id="bgRemoveSel" aria-label="${t('Hinzugefügte Datenbank entfernen')}" style="flex:0 1 340px;min-width:0">${removable.map(o => `<option value="${esc(o.name)}">${esc(o.name)} · ${kindName(o)}</option>`).join('')}</select>
          <button class="btn small" data-act="bg-remove">${t('Entfernen')}</button></div></div>` : ''}
    </div>
  </section>`;
}

// impact methods: more from GLAM workbooks, tables by spatial unit or open data; the files loaded, the ones whose
// methods were used last first (else the newest), the others behind a button. The methods are written into the open project.
function methodsCard() {
  if (!S.st.databases.some(d => d.role === 'background')) return '';
  const g = S.st.glam || { files: [] }, u = S.st.unit_tables || { files: [] };
  const tip = t('GLAM (UNEP Life Cycle Initiative, beta, Zenodo, CC BY 4.0): die öffentliche Datei jeder Wirkungskategorie («GLAM_HH_Human_Toxicity.xlsx», «GLAM_EQ_TR_Land_Use.xlsx» …) wird zu Methoden in diesem Projekt, nach Land, wo GLAM regionalisiert. Mit den Forscherdateien der Toxizität («GLAM_researcher_…», auf Anfrage) bekommen Metallionen Faktoren nach Gewässertyp. Bei der Toxizität dauern Lesen und Schreiben einige Minuten pro Datei.');
  const utip = t('Faktoren je Einheit der Regionalisierungsschicht, je Einzugsgebiet oder je Ökoregion: die PM-Tabelle von Oberschelp et al. 2020 («6_CFs_LCI-LCIA_universal_matching_polygons.csv»), AWARE 1.2 je Einzugsgebiet («AWARE_watersheds_v12_….xlsx», als eigene Methode und für die Wassernutzung von EF 3.1), die Landnutzung von Scherer et al. 2023 je Ökoregion («CF_domain.csv» und «CF_domain_global.csv») oder eine eigene Tabelle mit den Spalten BAS34S_ID oder eco_code, flow und factor. Braucht die geladene Regionalisierungsschicht.');
  const what = f => f.kind === 'pm' ? t('{n} Einheiten', { n: nf(f.units) }) : f.kind === 'aware' ? t('{n} Einzugsgebiete · Methode AWARE 1.2, gilt auch für die Wassernutzung von EF 3.1', { n: nf(f.watersheds) })
    : f.kind === 'landuse' ? t('{n} Ökoregionen', { n: nf(f.ecoregions) }) + (f.global ? '' : ' · ' + t('ohne globale Faktoren')) : t('{n} Flüsse', { n: nf(f.flows) });
  const row = (names, about, act, id) => `<div class="row" style="justify-content:space-between;gap:8px;font-size:13.5px;flex-wrap:nowrap"><span>${esc(names)} <span class="muted">· ${about}</span></span><button class="linkbtn" data-act="${act}" data-k="${esc(id)}">${t('entfernen')}</button></div>`;
  // a GLAM workbook's methods: its category of GLAM; a table's: the methods linked to it (the server's "table")
  const files = [
    ...g.files.map(f => ({ f, methods: m => m.id[0] === 'GLAM' && m.id[1] === f.category,
      html: () => row(f.file, `${f.kind === 'public' ? t('{n} Methoden', { n: nf(f.methods) }) : t('Faktoren nach Gewässertyp für {n} Metalle', { n: nf(f.metals) })} · ${esc(f.loaded)}`, 'glam-unload', f.id) })),
    ...u.files.map(f => ({ f, methods: m => m.table === f.id, html: () => row((f.files || [f.file]).join(', '), `${what(f)} · ${esc(f.loaded)}`, 'units-unload', f.id) })),
  ];
  const used = x => S.st.methods.reduce((v, m) => x.methods(m) ? Math.max(v, lastUse('m', m.id)) : v, 0);
  const ordered = files.map(x => [x, used(x), x.f.loaded || '']).sort((a, b) => b[1] - a[1] || b[2].localeCompare(a[2])).map(a => a[0]);
  const write = g.files.some(f => f.kind === 'public') && !g.methods ? `<button class="btn small" data-act="glam-write">${t('GLAM-Methoden in dieses Projekt übernehmen')}</button>` : '';
  // a loaded table without its methods in this project (loaded in another project, or AWARE before it wrote one)
  const uwrite = u.files.some(f => !f.methods) ? `<button class="btn small" data-act="units-write">${t('Methoden der Tabellen in dieses Projekt übernehmen')}</button>` : '';
  return `<section class="card" id="methCard" style="display:flex;flex-direction:column;gap:12px">
    <h2>${t('Wirkungsmethoden')}</h2>
    <p class="muted">${t('{n} Methoden in diesem Projekt; gewählt werden sie oben im Fenster. Hier kommen weitere dazu: die gängigen Methoden mit und ohne Einzelwert (ReCiPe, UBP, EPS …), offene Daten für regionalisierte Bewertungen, GLAM aus Excel oder Faktoren nach räumlicher Einheit.', { n: nf(S.st.methods.length) })}</p>
    <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">
      <button class="btn small" data-act="lcia-open" title="${t('ReCiPe 2016, ökologische Knappheit 2021 (UBP), EPS 2020d, IMPACT 2002+, CML, USEtox und weitere, wie ecoinvent sie umsetzt (mit Brightway installiert), auf die Stoffflüsse dieses Projekts geschrieben.')}">${t('Gängige Methoden (ReCiPe, UBP, EPS …) …')}</button>
      <button class="btn small" data-act="odata-open" title="${t('Die Daten für regionalisierte Bewertungen (Regionalisierungsschicht, Feinstaub, Landnutzung, GLAM, LC-IMPACT, AWARE) herunterladen und laden, einzeln oder alle auf einmal; die übrigen mit Link.')}">${t('Offene Daten herunterladen …')}</button>
      <label class="btn small" style="cursor:pointer" title="${tip}">${t('GLAM (Excel) …')}<input type="file" id="glamFile" accept=".xlsx" multiple hidden></label>${write}
      <label class="btn small" style="cursor:pointer" title="${utip}">${t('Faktoren nach räumlicher Einheit (CSV) …')}<input type="file" id="unitsFile" accept=".csv,.xlsx" multiple hidden></label>${uwrite}
      ${g.methods ? `<span class="muted" style="font-size:13px">${t('{n} GLAM-Methoden in diesem Projekt', { n: nf(g.methods) })}</span>` : ''}</div>
    ${files.length ? `<div><div class="eyebrow" style="margin:6px 0 8px">${t('Geladene Dateien')}</div>
      <div class="reslist filelist">${cut('files', ordered).map(x => x.html()).join('')}</div>${moreBtn('files', files.length)}</div>` : ''}
    ${ownMethods()}
  </section>`;
}

// methods of one's own: a copy of a method, edited (views/methode.js); the ones used last first
function ownMethods() {
  const own = recentFirst(S.st.methods.filter(m => m.own), 'm', m => m.id);
  const cur = methodInfo();
  return `<div><div class="eyebrow" style="margin:6px 0 8px">${t('Eigene Methoden')}</div>
    <p class="muted" style="font-size:13.5px;margin:0 0 8px">${t('Eine Methode ändern: ihre Faktoren ansehen, als eigene Methode kopieren und dort Faktoren ändern, Stoffflüsse und Faktoren nach Ort hinzufügen, eine Liste aus CSV oder Excel laden.')}</p>
    <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center"><button class="btn small" data-act="me-open">${cur.own ? t('«{name}» bearbeiten', { name: esc(methodLabel(cur)) }) : t('Faktoren von «{name}» …', { name: esc(methodLabel(cur)) })}</button></div>
    ${own.length ? `<div class="reslist filelist" style="margin-top:8px">${cut('own', own).map(m => `<div class="row" style="justify-content:space-between;gap:8px;font-size:13.5px;flex-wrap:nowrap"><span>${esc(familyLabel(m.family))} · ${esc(methodLabel(m))} <span class="muted">· ${esc(m.unit)}</span></span><button class="linkbtn" data-act="me-open" data-k="${esc(mKey(m.id))}">${t('bearbeiten')}</button></div>`).join('')}</div>${moreBtn('own', own.length)}` : ''}
  </div>`;
}

// how LCA Wrench is organized: the parts of a project, and the views (the bar on the left) that work on them
function structureCard(st) {
  const name = Object.fromEntries(views());
  const what = { daten: t('Prozesse suchen, Inputs und Emissionen ansehen'), modell: t('Eigene Produkte aus Hintergrunddaten bauen'),
    rechnen: t('Mehrere Produkte × mehrere Methoden'), ergebnis: t('Beiträge, Lieferkette, Karte, Klima über Zeit, Sankey, Inventar') };
  const view = k => `<button class="vchip" data-act="view" data-k="${k}"${what[k] ? ` title="${what[k]}"` : ''}>${icon(k)}<span>${name[k]}</span></button>`;
  const box = (title, chips, note, inner = '', cls = '') => `<div class="sbox ${cls}"><div class="shead"><span class="eyebrow sname">${title}</span>${chips}</div>${note ? `<p class="snote">${note}</p>` : ''}${inner}</div>`;
  const act = (note, chips = '') => `<div class="sact"><div class="shead"><span class="eyebrow sname">${t('Prozess')}</span>${chips}</div><p class="snote">${note}</p></div>`;
  const arrow = (label = '') => `<div class="slink" aria-hidden="true"><span class="sarr">⟶</span>${label ? `<span>${label}</span>` : ''}</div>`;
  return `<section class="card" id="structCard" style="display:flex;flex-direction:column;gap:12px" aria-label="${t('So ist LCA Wrench aufgebaut')}">
    <h2>${t('So ist LCA Wrench aufgebaut')}</h2>
    <p class="muted" style="margin:0">${t('Die Ansichten links arbeiten mit diesen Teilen eines Projekts. Ein Klick auf eine Ansicht öffnet sie.')}</p>
    <div class="sproj">
      <div class="shead"><span class="eyebrow sname">${t('Projekt')}</span><b>${esc(st.project)}</b>${view('start')}</div>
      <p class="snote">${t('Ein Brightway-Projekt. Alles hier gehört dazu; eine Testkopie ändert am Original nichts.')}</p>
      <div class="sdbs">
        ${box(t('Hintergrunddaten'), view('daten'), t('BAFU, ecoinvent, premise, EXIOBASE · schreibgeschützt'), act(t('Inputs aus anderen Prozessen · Emissionen')))}
        ${arrow(t('Inputs'))}
        ${box(t('Eigene Modelle'), view('modell'), t('Deine Datenbanken: bearbeitbar, jede Änderung gleich gerechnet'), act(t('Inputs · Emissionen · Produkte'), view('parameter')), 'own')}
      </div>
      <div class="sflow">
        ${box(t('Stoffflüsse'), '', t('Emissionen und Ressourcen der Prozesse'))}
        ${arrow()}
        ${box(t('Wirkungsmethoden'), `<span class="vchip static">${t('oben im Fenster')}</span>`, t('Ein Faktor je Stofffluss und Wirkungskategorie'))}
        ${arrow()}
        ${box(t('Rechnungen'), `${view('rechnen')}<span class="sarr" aria-hidden="true">→</span>${view('ergebnis')}`, t('Mehrere Produkte × mehrere Methoden'))}
      </div>
    </div>
    <div class="shead">${view('vergleich')}<span class="snote">${t('Produkte aus mehreren Projekten oder mit anderem Hintergrund nebeneinander')}</span></div>
  </section>`;
}

export function vStart() {
  const st = S.st;
  if (!st.project || st.load_error) return vChoose();
  const hasModels = st.databases.some(d => d.role === 'model');
  // a machine with only Activity Browser 2 projects: LCA Wrench starts in an empty project and offers copies
  const older = st.projects.filter(p => p.legacy);
  const offer = older.length && !st.databases.length ? `<section class="card" style="display:flex;flex-direction:column;gap:10px">
      <h2>${t('Projekte aus dem Activity Browser 2')}</h2>
      <p class="muted">${t('Diese Projekte haben das ältere Format von Brightway 2. LCA Wrench öffnet sie nur als Kopie; das Original und der Activity Browser 2 bleiben unberührt.')}</p>
      <div class="reslist">${older.map(p => `<div class="row" style="justify-content:space-between"><span>${esc(p.name)}</span><button class="btn small primary" data-act="copy-older" data-k="${esc(p.name)}">${t('Kopie für LCA Wrench anlegen')}</button></div>`).join('')}</div>
    </section>` : '';
  return `${offer}${st.databases.length ? '' : emptyProject()}<section class="hero">
    <div class="card" style="display:flex;flex-direction:column;gap:14px;padding:24px">
      <span class="eyebrow">${t('Ökobilanz · Life Cycle Assessment · Brightway')}</span>
      <h1>${t('Modellieren und rechnen, ohne zu warten')}</h1>
      <p class="lead">${t('Baue eigene Produktmodelle auf echten Hintergrunddaten, rechne mehrere Produkte und Methoden auf einmal und sieh sofort, was jede Änderung bewirkt.')}</p>
      <div class="row">
        ${st.example_available ? `<button class="btn primary" data-act="example-model">${hasModels ? t('Beispielmodell nochmals anlegen') : t('Beispielmodell anlegen (E-Bike)')}</button>` : ''}
        ${st.server?.read_only && !hasModels ? '' : `<button class="btn ${st.example_available ? '' : 'primary'}" data-act="view" data-k="modell">${hasModels ? t('Eigene Modelle öffnen') : t('Leeres Modell anlegen')}</button>`}
        <button class="btn" data-act="view" data-k="daten">${t('Daten durchsuchen')}</button>
      </div>
      ${st.examples.length ? `<div><div class="eyebrow" style="margin-bottom:8px">${t('Oder direkt einen Datensatz ansehen')}</div><div class="row" style="gap:8px">${st.examples.map(e => `<button class="btn small" data-act="open" data-k="${e.id}" data-db="${esc(e.database)}">${esc(e.name)} · ${esc(e.location)}</button>`).join('')}</div></div>` : ''}
    </div>
    <div class="card side" style="display:flex;flex-direction:column;gap:10px;padding:24px">
      <span class="eyebrow">${t('Aktuelles Projekt')}</span>
      <h2>${esc(st.project)}</h2>
      ${st.is_copy || st.is_testcopy || st.server?.team_project ? '' : `<div class="row" style="gap:8px;align-items:center"><button class="btn small" data-act="copy-project" data-k="${esc(st.project)}">${t('Testkopie anlegen')}</button><span class="muted" style="font-size:13px">${t('zum gefahrlosen Ausprobieren, das Original bleibt wie es ist')}</span></div>`}
      <table class="tbl"><tbody>
        ${dbRows(st)}
        <tr><td colspan="2" class="eyebrow" style="padding-top:12px">${t('Weiteres')}</td></tr>
        <tr><td>${t('Wirkungsmethoden')}</td><td class="num" style="text-align:right">${nf(st.methods.length)}</td></tr>
        <tr><td>${t('Gespeicherte Rechnungen')}</td><td class="num" style="text-align:right">${st.setups.length}</td></tr>
      </tbody></table>
    </div>
    ${newProjects()}
  </section>${structureCard(st)}${backgroundCard()}${methodsCard()}`;
}
