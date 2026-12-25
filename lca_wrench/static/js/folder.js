// The Brightway folder LCA Wrench works in (lca_wrench/folder.py): its line on Start, the page shown when it is not
// there (external drive not connected), and the dialog to choose another one.
'use strict';
import { S, esc, nf, t } from './core.js';

const projects = n => n === 1 ? t('1 Projekt') : t('{n} Projekte', { n: nf(n) });

// on Start: which folder the projects come from
export function folderLine() {
  const f = S.st.folder;
  if (!f?.changeable) return '';
  return `<div class="folderline"><span class="eyebrow">${t('Brightway-Ordner')}</span>
    <span class="fpath">${esc(f.path)}</span>
    <button class="linkbtn" data-act="folder-open" title="${t('Projekte aus einem anderen Ordner, z.B. auf einer externen Festplatte')}">${t('Anderen Ordner wählen …')}</button></div>`;
}

// the folder is not there: nothing else works until it is back or another one is chosen
export function folderGone() {
  const f = S.st.folder;
  return `<section class="card" id="folderGone" style="display:flex;flex-direction:column;gap:12px;max-width:820px">
    <h2>${t('Der Brightway-Ordner ist nicht erreichbar')}</h2>
    ${f.path ? `<p class="fpath">${esc(f.path)}</p>` : ''}
    <p class="muted">${t('Liegt er auf einer externen Festplatte oder einem Netzlaufwerk? Verbinde es und versuche es erneut. Bis dahin öffnet LCA Wrench kein Projekt und legt auch nichts neu an.')}</p>
    ${f.changeable ? `<div class="row" style="gap:8px">
      <button class="btn primary" data-act="folder-use" data-k="${esc(f.path)}">${t('Erneut versuchen')}</button>
      <button class="btn" data-act="folder-open">${t('Anderen Ordner wählen …')}</button></div>` : ''}
  </section>`;
}

// one of the folders used before, or Brightway's standard one (std: usable even when Brightway has not made it yet)
const row = (d, std = false) => `<div class="odrow" style="align-items:center"><div style="min-width:0"><b>${std ? t('Standardordner von Brightway') : esc(d.name)}</b>
    <span class="muted">· ${d.projects !== null ? projects(d.projects) : std ? t('noch nicht angelegt') : t('nicht verbunden')}</span><br><span class="fpath">${esc(d.path)}</span></div>
  <button class="btn small" data-act="folder-use" data-k="${esc(d.path)}" ${d.projects === null && !std ? 'disabled' : ''}>${t('Verwenden')}</button></div>`;

// the folder being looked at: its folders to go into, and what can be done with it
function browse(at) {
  const inner = at.folders.map(d => `<button class="res" data-act="folder-go" data-k="${esc(d.path)}"><span>${esc(d.name)}</span>${d.projects !== null ? `<span class="meta">${t('Brightway-Ordner')} · ${projects(d.projects)}</span>` : ''}</button>`).join('');
  const use = at.projects !== null
    ? `<button class="btn primary" data-act="folder-use" data-k="${esc(at.path)}" ${at.path === S.folder.data.current.path && !S.folder.data.missing ? 'disabled' : ''}>${t('Diesen Ordner verwenden')} (${projects(at.projects)})</button>`
    : at.is_project ? '' : `<button class="btn" data-act="folder-new" data-k="${esc(at.path)}" title="${t('Ein leerer Ordner für neue Projekte. Die bisherigen Projekte bleiben, wo sie sind.')}">${t('Neuen Brightway-Ordner hier anlegen')}</button>`;
  return `<div class="row" style="gap:8px;justify-content:space-between">
      <button class="btn small" data-act="folder-go" data-k="${esc(at.parent || '')}" ${at.parent ? '' : 'disabled'}>↑ ${t('Eine Ebene höher')}</button>${use}</div>
    <div class="reslist pklist" id="folderList">${inner || `<p class="empty">${at.projects !== null ? t('Dieser Ordner enthält Brightway-Projekte.') : at.is_project ? t('Das ist ein einzelnes Projekt. Der Brightway-Ordner ist eine Ebene höher.') : t('Keine Ordner darin.')}</p>`}</div>`;
}

export function folderHtml() {
  const f = S.folder;
  if (f.busy) return `<p class="busy" role="status">${f.busy}</p>`;
  const d = f.data, error = f.error ? `<p class="plerr" role="alert">${esc(f.error)}</p>` : '';
  if (!d) return error;
  const before = [...(d.standard_folder ? [row(d.standard_folder, true)] : []), ...d.recent.map(x => row(x))].join('');
  return `<p class="muted dlgtext" style="margin:0;font-size:13.5px">${t('In diesem Ordner liegen alle Projekte mit ihren Datenbanken, dazu geladene Methodendaten und der Verlauf von LCA Wrench. Er kann auch auf einer externen Festplatte liegen; sie muss dann verbunden bleiben. LCA Wrench wechselt nur den Ordner und kopiert nichts.')}</p>
    <div><div class="eyebrow" style="margin:0 0 4px">${t('Jetzt')}</div><span class="fpath">${esc(d.current.path)}</span>
      <span class="muted">· ${d.missing ? t('nicht verbunden') : projects(d.current.projects || 0)}</span></div>
    ${error}
    ${before ? `<div><div class="eyebrow" style="margin:0 0 4px">${t('Weitere Ordner')}</div><div class="reslist">${before}</div></div>` : ''}
    <div class="eyebrow">${t('Ordner suchen')}</div>
    <div class="row" style="gap:8px">${d.places.map(p => `<button class="btn small" data-act="folder-go" data-k="${esc(p.path)}">${p.kind === 'home' ? t('Eigener Ordner') : esc(p.path.replace(/^\/Volumes\//, ''))}</button>`).join('')}</div>
    <form id="folderForm" class="row" style="gap:8px"><input type="text" id="folderPath" value="${esc(f.at?.path || '')}" placeholder="${t('oder den Pfad eingeben')}" aria-label="${t('Pfad des Ordners')}" spellcheck="false" autocomplete="off" style="flex:1 1 260px"><button class="btn small">${t('Öffnen')}</button></form>
    ${f.at ? browse(f.at) : ''}`;
}
