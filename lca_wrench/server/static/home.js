'use strict';
import { $, esc, api, header, wireHeader } from './gw.js';

let me;
function passwordCard(first) {
  return `<form class="card" id="pwForm">
    <h2>${first ? 'Choose your own password' : 'Change password'}</h2>
    ${first ? '<p class="muted small">Your administrator set a temporary password. Choose your own before you start (at least 10 characters).</p>' : ''}
    <div class="row"><label>Current password<input id="pwOld" type="password" autocomplete="current-password" required></label>
    <label>New password<input id="pwNew" type="password" autocomplete="new-password" minlength="10" required></label>
    <label>New password again<input id="pwNew2" type="password" autocomplete="new-password" minlength="10" required></label>
    <button class="btn ${first ? 'primary' : ''}" type="submit">Save</button></div>
    <p class="err" id="pwErr" role="alert"></p></form>`;
}
function render() {
  const u = me.user;
  $('top').innerHTML = header(u); wireHeader();
  if (u.must_change) { $('main').innerHTML = passwordCard(true); wirePassword(); return; }
  const roleChip = r => `<span class="chip ${r === 'editor' ? 'acc' : ''}">${r === 'editor' ? 'editor' : 'viewer · read only'}</span>`;
  $('main').innerHTML = `
    <section class="card"><h1>Workspaces</h1>
      <p class="muted small">Your own projects are private. Team projects are shared with the members of the team; the background databases (BAFU, ecoinvent) are installed once on the server and stay unchanged for everyone.</p>
      <div class="ws">
        <a href="/w/me/"><b>My projects</b><span class="muted small">Private: only you see them.</span></a>
        ${me.teams.map(t => `<a href="/w/team-${t.id}/"><b>${esc(t.name)}</b><span class="muted small">Team project</span>${roleChip(t.role)}</a>`).join('')}
      </div>
      ${me.teams.length ? '' : '<p class="muted small">You are not in a team yet. Your administrator adds you to team projects.</p>'}
    </section>
    <form class="card" id="newForm">
      <h2>New private project</h2>
      ${me.templates.length ? `<p class="muted small">A copy of a background project installed on the server. Your models go into your copy; the original stays as it is.</p>
      <div class="row"><label>Background<select id="tpl">${me.templates.map(t => `<option value="${esc(t.name)}">${esc(t.name)} (${esc(t.databases.join(', '))})</option>`).join('')}<option value="">Empty project</option></select></label>
      <label>Name of the new project<input id="tplName" required maxlength="100"></label>
      <button class="btn primary" type="submit">Create and open</button></div>` : `<p class="muted small">No background project is installed on this server yet. Ask your administrator (see SERVER.md), or create an empty project.</p>
      <div class="row"><input type="hidden" id="tpl" value=""><label>Name of the new project<input id="tplName" required maxlength="100"></label><button class="btn" type="submit">Create empty project</button></div>`}
      <p class="err" id="newErr" role="alert"></p>
    </form>
    ${passwordCard(false)}`;
  $('newForm').onsubmit = async e => {
    e.preventDefault(); $('newErr').textContent = '';
    const btn = e.submitter; if (btn) { btn.disabled = true; btn.textContent = 'Copying … (large databases take a minute)'; }
    try { await api('/w/me/api/server/from-template', { template: $('tpl').value, name: $('tplName').value.trim() }); location.href = '/w/me/'; }
    catch (err) { $('newErr').textContent = err.message; if (btn) { btn.disabled = false; btn.textContent = 'Create and open'; } }
  };
  wirePassword();
}
function wirePassword() {
  $('pwForm').onsubmit = async e => {
    e.preventDefault(); $('pwErr').textContent = '';
    if ($('pwNew').value !== $('pwNew2').value) { $('pwErr').textContent = 'The two new passwords differ.'; return; }
    try { await api('/gw/api/password', { old: $('pwOld').value, new: $('pwNew').value }); me = await api('/gw/api/me'); render(); }
    catch (err) { $('pwErr').textContent = err.message; }
  };
}
(async () => { me = await api('/gw/api/me'); render(); })().catch(e => { $('main').innerHTML = `<p class="err">${esc(e.message)}</p>`; });
