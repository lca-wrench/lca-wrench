'use strict';
import { $, esc, api, header, wireHeader, t, bytes, when } from './gw.js';

let me, tokens = [], newToken = null;
document.title = `LCA Wrench · ${t('Workspaces')}`;
function passwordCard(first) {
  return `<form class="card" id="pwForm">
    <h2>${first ? t('Choose your own password') : t('Change password')}</h2>
    ${first ? `<p class="muted small">${t('Your administrator set a temporary password. Choose your own before you start (at least 10 characters).')}</p>` : ''}
    <div class="row"><label>${t('Current password')}<input id="pwOld" type="password" autocomplete="current-password" required></label>
    <label>${t('New password')}<input id="pwNew" type="password" autocomplete="new-password" minlength="10" required></label>
    <label>${t('New password again')}<input id="pwNew2" type="password" autocomplete="new-password" minlength="10" required></label>
    <button class="btn ${first ? 'primary' : ''}" type="submit">${t('Save')}</button></div>
    <p class="err" id="pwErr" role="alert"></p><p class="small" id="pwOk" role="status"></p></form>`;
}
function render() {
  const u = me.user;
  $('top').innerHTML = header(u); wireHeader();
  if (u.must_change) { $('main').innerHTML = passwordCard(true); wirePassword(); return; }
  const roleChip = r => `<span class="chip ${r === 'editor' ? 'acc' : ''}">${r === 'editor' ? t('editor') : t('viewer · read only')}</span>`;
  $('main').innerHTML = `
    <section class="card"><h1>${t('Workspaces')}</h1>
      <p class="muted small">${t('Your own projects are private. Team projects are shared with the members of the team; the background databases (BAFU, ecoinvent) are installed once on the server and stay unchanged for everyone.')}</p>
      <div class="ws">
        <a href="/w/me/"><b>${t('My projects')}</b><span class="muted small">${t('Private: only you see them.')}</span>${me.storage ? `<span class="muted small">${t('Your projects use {size} on the server.', { size: bytes(me.storage) })}</span>` : ''}</a>
        ${me.teams.map(tm => `<a href="/w/team-${tm.id}/"><b>${esc(tm.name)}</b><span class="muted small">${t('Team project')}</span>${roleChip(tm.role)}</a>`).join('')}
      </div>
      ${me.teams.length ? '' : `<p class="muted small">${t('You are not in a team yet. Your administrator adds you to team projects.')}</p>`}
    </section>
    <form class="card" id="newForm">
      <h2>${t('New private project')}</h2>
      ${me.templates.length ? `<p class="muted small">${t('A copy of a background project installed on the server. Your models go into your copy; the original stays as it is.')}</p>
      <div class="row"><label>${t('Background')}<select id="tpl">${me.templates.map(tp => `<option value="${esc(tp.name)}">${esc(tp.name)} (${esc(tp.databases.join(', '))})</option>`).join('')}<option value="">${t('Empty project')}</option></select></label>
      <label>${t('Name of the new project')}<input id="tplName" required maxlength="100"></label>
      <button class="btn primary" type="submit">${t('Create and open')}</button></div>` : `<p class="muted small">${t('No background project is installed on this server yet. Ask your administrator (see SERVER.md), or create an empty project.')}</p>
      <div class="row"><input type="hidden" id="tpl" value=""><label>${t('Name of the new project')}<input id="tplName" required maxlength="100"></label><button class="btn" type="submit">${t('Create empty project')}</button></div>`}
      <p class="err" id="newErr" role="alert"></p>
    </form>
    <section class="card" id="claudeCard"></section>
    ${passwordCard(false)}`;
  $('newForm').onsubmit = async e => {
    e.preventDefault(); $('newErr').textContent = '';
    const btn = e.submitter, label = btn?.textContent; if (btn) { btn.disabled = true; btn.textContent = t('Copying … (large databases take a minute)'); }
    try { await api('/w/me/api/server/from-template', { template: $('tpl').value, name: $('tplName').value.trim() }); location.href = '/w/me/'; }
    catch (err) { $('newErr').textContent = err.message; if (btn) { btn.disabled = false; btn.textContent = label; } }
  };
  wirePassword();
  renderClaude();
}
function renderClaude() {
  $('claudeCard').innerHTML = `<h2>${t('Claude Desktop')}</h2>
    <p class="muted small">${t('With the LCA Wrench extension, Claude Desktop works in your projects and team projects: search processes, build models, calculate. It uses an access token instead of your password. The token can do what you can do in your workspaces, nothing in your account; revoke it here when you no longer need it.')}</p>
    <p class="small">${me.extension ? `<a href="/gw/download/lca-wrench.mcpb" download>${t('Download the extension')}</a> · ` : ''}${t('Server address for the extension:')} <code>${esc(location.origin)}</code></p>
    ${newToken ? `<div class="notice"><p class="small"><b>${t('Your new access token, shown only now:')}</b></p>
      <div class="row"><input id="tokVal" readonly value="${esc(newToken)}" aria-label="${t('Access token')}"><button class="btn" type="button" id="tokCopy">${t('Copy')}</button></div>
      <p class="muted small">${t('Paste it into the extension settings in Claude Desktop. Keep it like a password.')}</p></div>` : ''}
    ${tokens.length ? `<div class="tbl"><table><thead><tr><th>${t('Name')}</th><th>${t('Created')}</th><th>${t('Last used')}</th><th></th></tr></thead><tbody>
      ${tokens.map(tk => `<tr><td>${esc(tk.name)}</td><td class="small muted">${when(tk.created)}</td><td class="small muted">${when(tk.last_used)}</td>
        <td class="acts"><button class="btn small danger" data-revoke="${tk.id}" data-name="${esc(tk.name)}">${t('Revoke')}</button></td></tr>`).join('')}
    </tbody></table></div>` : ''}
    <form id="tokForm" class="row"><label>${t('Name of the new token')}<input id="tokName" maxlength="80" value="${esc(t('Claude Desktop'))}" required></label>
      <button class="btn" type="submit">${t('Create access token')}</button></form>
    <p class="err" id="tokErr" role="alert"></p>`;
  $('tokForm').onsubmit = async e => {
    e.preventDefault(); $('tokErr').textContent = '';
    try { const r = await api('/gw/api/tokens', { name: $('tokName').value.trim() }); newToken = r.token; tokens = r.tokens; renderClaude(); $('tokVal').select(); }
    catch (err) { $('tokErr').textContent = err.message; }
  };
  if ($('tokCopy')) $('tokCopy').onclick = async () => {
    try { await navigator.clipboard.writeText(newToken); $('tokCopy').textContent = t('Copied'); }
    catch (_) { $('tokVal').select(); }
  };
  document.querySelectorAll('[data-revoke]').forEach(el => el.onclick = async () => {
    if (!confirm(t('Revoke the access token {name}? Programs using it stop working.', { name: el.dataset.name }))) return;
    try { tokens = (await api('/gw/api/tokens/delete', { id: Number(el.dataset.revoke) })).tokens; newToken = null; renderClaude(); }
    catch (err) { $('tokErr').textContent = err.message; }
  });
}
function wirePassword() {
  $('pwForm').onsubmit = async e => {
    e.preventDefault(); $('pwErr').textContent = '';
    if ($('pwNew').value !== $('pwNew2').value) { $('pwErr').textContent = t('The two new passwords differ.'); return; }
    try {
      await api('/gw/api/password', { old: $('pwOld').value, new: $('pwNew').value });
      const first = me.user.must_change; me = await api('/gw/api/me'); render();
      if (!first) $('pwOk').textContent = t('Password changed.');
    } catch (err) { $('pwErr').textContent = err.message; }
  };
}
(async () => {
  me = await api('/gw/api/me');
  if (!me.user.must_change) tokens = (await api('/gw/api/tokens')).tokens;
  render();
})().catch(e => { $('main').innerHTML = `<p class="err">${esc(e.message)}</p>`; });
