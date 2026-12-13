// First-run tour: highlights the main areas one after another and explains them.
'use strict';
import { S, esc, savePref, t } from './core.js';

const KEY = 'wb-tour';

// target: CSS selectors, the first visible one is highlighted (several in a group are joined)
const steps = () => {
  const all = [
    {
      title: t('Willkommen bei LCA Wrench'),
    },
    {
      target: [['label:has(#projSel)', 'label:has(#methSel)']],
      title: t('Projekt und Wirkungsmethode'),
      text: t('Gelten für alle Ansichten. Hier erscheint jedes Brightway-Projekt im Standardordner, auch eines mit ecoinvent. Dessen Datenbanken liest LCA Wrench nur, sie verändert sie nie.'),
    },
    {
      target: ['#rail'],
      title: t('Sieben Ansichten'),
      text: t('Von oben nach unten im Arbeitsablauf: Daten durchsuchen, eigene Produkte modellieren, Parameter für Formeln festlegen, mehrere Produkte und Methoden rechnen, ein Ergebnis im Detail ansehen, Produkte vergleichen, über Projekte, Hintergrunddatenbanken und Szenarien.'),
    },
    {
      view: 'start', target: ['.hero .card:nth-child(2)'],
      title: t('Datenbanken nach Rolle'),
      text: t('<b>Hintergrunddaten</b> sind die selbständigen Datenbanken wie BAFU oder ecoinvent; sie bleiben schreibgeschützt. <b>Eigene Modelle</b> sind Vordergrund-Datenbanken, die direkt bearbeitet werden. Beides sind normale Brightway-Datenbanken; der Activity Browser sieht sie auch. «Datenbank hinzufügen …» holt weitere: BAFU 2026, ecoinvent, ein Zukunftsszenario von premise, EXIOBASE oder REX.'),
    },
    {
      view: 'start', target: [['[data-act=lcia-open]', '[data-act=odata-open]'], '#methCard'],
      title: t('Wirkungsmethoden dazuholen'),
      text: t('«Gängige Methoden …» schreibt ReCiPe 2016, die ökologische Knappheit 2021 (UBP), EPS 2020d, IMPACT 2002+, CML und weitere, wie ecoinvent sie umsetzt, auf die Stoffflüsse dieses Projekts. Manche Faktoren hängen davon ab, wo ein Prozess liegt: Wasserknappheit, Landnutzung, Feinstaub, Versauerung, Eutrophierung, Toxizität. «Offene Daten herunterladen …» holt dafür die Regionalisierungsschicht und die Faktoren von AWARE, LC-IMPACT, GLAM, Feinstaub und Landnutzung; in der Auswahl der Methoden stehen sie unter «Regionalisierte Methoden». Ein Symbol bei jeder Methode zeigt ihre Auflösung: 🌐 global, 🏳 nach Land, 🗺 nach räumlicher Einheit. «Faktoren von …» zeigt die Faktoren der gewählten Methode; eine Kopie lässt sich als eigene Methode bearbeiten.'),
    },
    {
      view: 'daten', prepare: 'sheet', target: ['.plist', '.dataview'],
      title: t('Daten'),
      text: t('Suche über alle Datenbanken. Das Datenblatt zeigt für jeden Input den Anteil an der Wirkung, inklusive der ganzen Lieferkette dahinter. Ein Hintergrundprozess lässt sich mit einem Klick in ein eigenes Modell kopieren und dort anpassen.'),
    },
    {
      view: 'modell', prepare: 'editor', target: ['.sheethead .kpi', 'main .card'],
      title: t('Modellieren, live gerechnet'),
      text: t('Jede geänderte Menge ist in Millisekunden gerechnet; die grosse Zahl und die Anteile aktualisieren sich sofort. Vorder- und Hintergrund werden getrennt gelöst, die Zerlegung der Hintergrundmatrix wird wiederverwendet. Das Ergebnis ist exakt, nicht angenähert. Inputs lassen sich als Gutschrift markieren.'),
    },
    {
      view: 'modell', target: ['#undoBtn', '.journal'],
      title: t('Jeder Schritt lässt sich zurücknehmen'),
      text: t('«Rückgängig» oder ⌘Z / Ctrl+Z nimmt den letzten Schritt zurück. Der Verlauf unter der Prozessliste springt auf Wunsch mehrere Schritte zurück.'),
    },
    {
      view: 'modell', prepare: 'editor', target: ['[data-act=place-pick]'],
      title: t('Ort auf der Karte'),
      text: t('Ein Prozess eines eigenen Modells bekommt hier seinen Ort: auf der Karte klicken oder, wenn erlaubt, bei OpenStreetMap einen Ort oder eine Postleitzahl suchen. Er erhält Koordinaten und die räumliche Einheit dort (Einzugsgebiet, Ökoregion …), auf Wunsch auch das Land als Ort. Faktoren nach räumlicher Einheit nehmen dann den Faktor dieser Einheit; ohne Punkt gilt das Mittel seines Lands. Die Karte braucht die Regionalisierungsschicht.'),
    },
    {
      view: 'rechnen', prepare: 'setup', target: ['.restbl', '.plist'],
      title: t('Rechnen: Produkte × Methoden'),
      text: t('Eine Rechnung fasst mehrere Produkte und Methoden zusammen. Sie wird im Projekt als <i>calculation setup</i> gespeichert, im Format des Activity Browsers. «Gegenprobe mit bw2calc» rechnet jede Zahl unabhängig nach.'),
    },
    {
      view: 'rechnen', prepare: 'setup', target: ['#mcCard', '.plist'],
      title: t('Unsicherheit und Sensitivität'),
      text: t('Unter der Rechnung zieht «Unsicherheit berechnen» die Unsicherheiten der Daten viele Male, für alle Produkte mit denselben Zufallszahlen: So bekommt «A besser als B» eine Wahrscheinlichkeit. Die Sensitivität zeigt, welche Eingaben die Streuung treiben: Rangkorrelation, Beitrag zur Varianz und Sobol-Indizes. In eigenen Modellen ergibt die Pedigree-Matrix die Unsicherheit einer Menge.'),
    },
    {
      view: 'ergebnis', prepare: 'result', target: ['.tabs', 'main .card'],
      title: t('Ergebnis im Detail'),
      text: t('Für ein Produkt: Beiträge nach Prozess oder Stoff, der Lieferkettenbaum (ein Klick auf einen Prozess geht eine Stufe tiefer), Sankey (jeder Prozess einmal, Rückkopplungen erkannt), Inventar mit CSV-Export und das Umweltprofil nach ökologischer Knappheit. Methode und Wirkungskategorie lassen sich oben im Ergebnis wechseln, das Produkt wird gleich damit gerechnet. Ergebnisse stehen in wissenschaftlicher Schreibweise: 1.23E-04 heisst 1.23 × 10⁻⁴.'),
    },
    {
      view: 'ergebnis', prepare: 'result', target: ['[data-act=contrib][data-k=loc]', '.tabs'],
      title: t('Ergebnis nach Ort'),
      text: t('«nach Ort» zeigt, an welchen Orten die Prozesse liegen, die ausstossen oder Ressourcen nutzen; mit Faktoren nach Ort auch, was diese ändern und wie sie gefunden wurden. Eine Region bekommt das Mittel ihrer Länder, gewichtet nach Produktionsmenge oder nach dem Output ihrer Branche in EXIOBASE. Hat die Methode solche Faktoren, schaltet sie ein Schalter beim Ergebnis zum Vergleich aus. Der Reiter «Karte» zeigt es auf einer Karte der Länder; ihre Farbskala lässt sich einstellen, und Länder unter einem wählbaren Anteil bleiben grau, so stechen die Hot Spots hervor.'),
    },
    {
      view: 'ergebnis', prepare: 'result', target: [['[data-act=tab][data-k=kategorien]', '[data-act=tab][data-k=einzelwert]'], '.tabs'],
      title: t('Alle Kategorien und Einzelwert'),
      text: t('«Alle Kategorien» zeigt jede Kategorie einer oder zweier Methoden, oder eine Art von Wirkung über mehrere Methoden. «Einzelwert» fasst eine Methode in einer Zahl zusammen: EF 3.1 normalisiert und gewichtet (mPt), ReCiPe 2016 Endpoint mit den Gewichtungen I/I, H/A, H/H und E/E, das Total der ökologischen Knappheit 2021 in UBP oder EPS 2020d in Euro, jeweils mit dem gewichteten Anteil jeder Kategorie.'),
    },
    {
      view: 'ergebnis', prepare: 'result', target: ['[data-act=tab][data-k=klima]', '.tabs'],
      title: t('Klima über Zeit'),
      text: t('«Klima über Zeit» lässt die Treibhausgase im Jahr, in dem sie entstehen. In eigenen Modellen bekommt ein Fluss einen Zeitpunkt (Spalte «Zeitpunkt», z.B. Nutzung über 20 Jahre, Entsorgung nach 50); daraus folgen der Strahlungsantrieb Jahr für Jahr und ein dynamisches GWP neben dem statischen.'),
    },
    {
      view: 'vergleich', target: ['main .card'],
      title: t('Vergleichen'),
      text: t('Dasselbe Produkt in mehreren Projekten, zum Beispiel die Arbeitskopie gegen das Original, oder auf jeder Hintergrunddatenbank und jedem Szenario eines Projekts. Beim Ergebnis zerlegen «Warum anders?» und «Versionen» einen Unterschied genau auf die geänderten Daten; «Andere Datenbank» rechnet das Produkt mit einer anderen Hintergrunddatenbank, mit einer Zuordnung der Datensätze zum Prüfen.'),
    },
    {
      view: 'start', target: [['#tourBtn', '#explainBtn']],
      title: t('Hilfe bleibt erreichbar'),
      text: t('Die grünen Erklärkästen lassen sich hier ausblenden. Diesen Rundgang startet «Rundgang» jederzeit wieder.'),
      last: true,
    },
  ];
  all[0].text = t('Eine neue Oberfläche für Brightway 2.5 mit eigenem Rechenkern. Sie läuft nur auf diesem Rechner und arbeitet mit normalen Brightway-Projekten. Der Rundgang zeigt in {n} kurzen Schritten, wo was ist.', { n: all.length });
  return all;
};

let ctx = null;

export function shouldAutoStart() {
  try { return localStorage.getItem(KEY) !== 'done'; } catch (_) { return false; }
}

export async function startTour(hooks) {
  ctx = { i: 0, hooks };
  mount();
  await show();
}

export function positionTour() { if (ctx) place(); }

export function tourKey(ev) {
  if (!ctx) return false;
  if (ev.key === 'Escape') { end(); return true; }
  if (ev.key === 'ArrowRight') { step(1); return true; }
  if (ev.key === 'ArrowLeft') { step(-1); return true; }
  return false;
}

function mount() {
  if (document.getElementById('tourCard')) return;
  document.body.insertAdjacentHTML('beforeend', '<div id="tourBlock"></div><div id="tourDim"></div><div id="tourSpot"></div><div id="tourCard" role="dialog" aria-modal="true" aria-labelledby="tourTitle"></div>');
  document.getElementById('tourCard').addEventListener('click', ev => {
    const b = ev.target.closest('[data-tour]'); if (!b) return;
    const a = b.dataset.tour;
    if (a === 'next') step(1); else if (a === 'back') step(-1); else if (a === 'skip') end();
    else if (a === 'example') { const h = ctx.hooks; end(); h.example(); }
  });
}

async function step(d) {
  const n = ctx.i + d;
  if (n < 0) return;
  if (n >= steps().length) { end(); return; }
  ctx.i = n;
  await show();
}

async function show() {
  const all = steps(), st = all[ctx.i];
  const card = document.getElementById('tourCard');
  card.classList.add('busy-tour');
  try {
    if (st.view && S.view !== st.view) await ctx.hooks.go(st.view);
    if (st.prepare) await ctx.hooks.prepare(st.prepare);
  } catch (e) { console.error(e); }
  card.classList.remove('busy-tour');
  const offerExample = st.last && S.st.example_available && !S.st.databases.some(d => d.role === 'model');
  card.innerHTML = `<div class="tstep">${ctx.i + 1} / ${all.length}</div>
    <h3 id="tourTitle">${esc(st.title)}</h3><p>${st.text}</p>
    <div class="tbtns"><button class="linkbtn" data-tour="skip">${st.last ? t('Schliessen') : t('Rundgang beenden')}</button>
      <span class="row" style="gap:8px">${ctx.i ? `<button class="btn" data-tour="back">${t('Zurück')}</button>` : ''}
      ${offerExample ? `<button class="btn primary" data-tour="example">${t('Beispielmodell anlegen')}</button>` : `<button class="btn primary" data-tour="next">${st.last ? t('Los geht’s') : ctx.i ? t('Weiter') : t('Rundgang starten')}</button>`}</span></div>`;
  place(true);
  card.querySelector('.btn.primary')?.focus();
}

function visible(el) { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !el.hidden; }

function findTarget(target) {
  for (const t of target || []) {
    const els = (Array.isArray(t) ? t : [t]).map(sel => document.querySelector(sel)).filter(el => el && visible(el));
    if (els.length) return els;
  }
  return null;
}

function place(scroll) {
  const st = steps()[ctx.i];
  const spot = document.getElementById('tourSpot'), card = document.getElementById('tourCard');
  const dim = document.getElementById('tourDim');
  const els = findTarget(st.target);
  const vw = window.innerWidth, vh = window.innerHeight, pad = 8, gap = 14;
  if (!els) {
    dim.style.clipPath = 'none';
    spot.style.cssText = `left:${vw / 2}px;top:${vh / 2}px;width:0;height:0;opacity:0`;
    card.style.left = `${Math.max(16, (vw - card.offsetWidth) / 2)}px`;
    card.style.top = `${Math.max(16, (vh - card.offsetHeight) / 2)}px`;
    return;
  }
  if (scroll) {
    const r0 = els[0].getBoundingClientRect();
    if (r0.top < 70 || r0.top > vh * 0.6) window.scrollBy({ top: r0.top - 90 });
  }
  const rs = els.map(el => el.getBoundingClientRect());
  const r = { left: Math.min(...rs.map(x => x.left)), top: Math.min(...rs.map(x => x.top)), right: Math.max(...rs.map(x => x.right)), bottom: Math.max(...rs.map(x => x.bottom)) };
  const top = Math.max(4, r.top - pad), bottom = Math.min(vh - 4, r.bottom + pad);
  const L = r.left - pad, R = r.right + pad;
  spot.style.cssText = `left:${L}px;top:${top}px;width:${R - L}px;height:${Math.max(0, bottom - top)}px`;
  // dim everything except the highlighted box (even-odd hole in a full-screen layer)
  dim.style.clipPath = `polygon(evenodd, 0 0, ${vw}px 0, ${vw}px ${vh}px, 0 ${vh}px, 0 0, ${L}px ${top}px, ${R}px ${top}px, ${R}px ${bottom}px, ${L}px ${bottom}px, ${L}px ${top}px)`;
  const cw = card.offsetWidth, ch = card.offsetHeight;
  let left, y;
  if (vh - bottom >= ch + gap) { y = bottom + gap; left = r.left; }
  else if (top >= ch + gap) { y = top - gap - ch; left = r.left; }
  else if (vw - r.right >= cw + gap) { left = r.right + pad + gap; y = Math.max(16, Math.min(vh - ch - 16, top)); }
  else if (r.left >= cw + gap) { left = r.left - pad - gap - cw; y = Math.max(16, Math.min(vh - ch - 16, top)); }
  else { left = (vw - cw) / 2; y = vh - ch - 16; }
  card.style.left = `${Math.max(16, Math.min(vw - cw - 16, left))}px`;
  card.style.top = `${Math.max(16, Math.min(vh - ch - 16, y))}px`;
}

function end() {
  savePref(KEY, 'done');
  ctx = null;
  for (const id of ['tourBlock', 'tourDim', 'tourSpot', 'tourCard']) document.getElementById(id)?.remove();
}
