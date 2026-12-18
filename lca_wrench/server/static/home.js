'use strict';
import { $, esc, api, header, wireHeader, t, bytes, when } from './gw.js';

let me, tokens = [], newToken = null;
document.title = `LCA Wrench · ${t('Workspaces')}`;

// line icons (24 × 24, stroke), decorative
const ICON = {
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
  team: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.8 2.9-6 6.5-6s6.5 2.2 6.5 6"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.4c2.2.6 3.5 2.6 3.5 5.6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3M15 8l2 2"/>',
  spark: '<path d="M12 3l1.8 5.4L19 10l-5.2 1.6L12 17l-1.8-5.4L5 10l5.2-1.6z"/><path d="M19 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z"/>',
  db: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
};
const icon = (name, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[name]}</svg>`;

function passwordForm(first) {
  return `<form id="pwForm" class="stack">
    ${first ? `<p class="muted small">${t('Your administrator set a temporary password. Choose your own before you start (at least 10 characters).')}</p>` : ''}
    <label>${t('Current password')}<input id="pwOld" type="password" autocomplete="current-password" required></label>
    <label>${t('New password')}<input id="pwNew" type="password" autocomplete="new-password" minlength="10" required></label>
    <label>${t('New password again')}<input id="pwNew2" type="password" autocomplete="new-password" minlength="10" required></label>
    <div><button class="btn ${first ? 'primary' : ''}" type="submit">${t('Save')}</button></div>
    <p class="err" id="pwErr" role="alert"></p><p class="ok small" id="pwOk" role="status"></p></form>`;
}

function workspaceCards() {
  const own = `<a class="wscard" href="/w/me/">
      <span class="wsicon">${icon('user')}</span>
      <span class="wsbody"><b>${t('My projects')}</b>
        <span class="muted small">${t('Private: only you see them.')}</span>
        <span class="wsmeta"><span class="chip">${t('private')}</span>${me.storage ? `<span class="muted small">${bytes(me.storage)}</span>` : ''}</span></span>
      <span class="wsgo">${icon('arrow')}</span></a>`;
  // administrators change a team's members on the admin page; the link leads straight to that team
  const manage = tm => me.user.role === 'admin' ? `<a class="small wsmanage" href="/admin#team-${tm.id}">${t('Manage members')}</a>` : '';
  const teams = me.teams.map(tm => `<div class="wsitem"><a class="wscard" href="/w/team-${tm.id}/">
      <span class="wsicon team">${icon('team')}</span>
      <span class="wsbody"><b>${esc(tm.name)}</b>
        <span class="muted small">${t('Team project: shared with the members of the team.')}</span>
        <span class="wsmeta"><span class="chip ${tm.role === 'editor' ? 'acc' : ''}">${tm.role === 'editor' ? t('editor') : t('viewer · read only')}</span></span></span>
      <span class="wsgo">${icon('arrow')}</span></a>${manage(tm)}</div>`).join('');
  return own + teams;
}

function newProjectCard() {
  const tiles = me.templates.map((tp, i) => `<label class="tile"><input type="radio" name="tpl" value="${esc(tp.name)}" ${i === 0 ? 'checked' : ''}>
      <span>${icon('db')}<b>${esc(tp.name)}</b><span class="muted small">${esc(tp.databases.join(' · '))}</span></span></label>`).join('');
  // administrators may create a team project here too; its members are then chosen on the admin page
  const kinds = me.user.role !== 'admin' ? '' : `<div class="tiles" role="radiogroup" aria-label="${t('Kind of project')}">
      <label class="tile"><input type="radio" name="kind" value="private" checked><span>${icon('user')}<b>${t('Private')}</b><span class="muted small">${t('Only you see it.')}</span></span></label>
      <label class="tile"><input type="radio" name="kind" value="team"><span>${icon('team')}<b>${t('Team project')}</b><span class="muted small">${t('Shared with the members you choose next.')}</span></span></label></div>`;
  return `<form class="card" id="newForm">
    <div class="cardhead">${icon('plus', 'acc')}<h2>${me.user.role === 'admin' ? t('New project') : t('New private project')}</h2></div>
    ${kinds}
    <p class="muted small">${me.templates.length ? t('A copy of a background project installed on the server. Your models go into your copy; the original stays as it is.') : t('No background project is installed on this server yet. Ask your administrator (see SERVER.md), or create an empty project.')}</p>
    <div class="tiles" role="radiogroup" aria-label="${t('Background')}">${tiles}
      <label class="tile"><input type="radio" name="tpl" value="" ${me.templates.length ? '' : 'checked'}>
        <span>${icon('plus')}<b>${t('Empty project')}</b><span class="muted small">${t('Without background data')}</span></span></label></div>
    <div class="row"><label>${t('Name of the new project')}<input id="tplName" required maxlength="100" placeholder="${t('e.g. Bicycle frame 2027')}"></label>
      <button class="btn primary" type="submit" id="newBtn">${t('Create and open')}</button></div>
    <p class="err" id="newErr" role="alert"></p>
  </form>`;
}

function render() {
  const u = me.user;
  $('top').innerHTML = header(u); wireHeader();
  if (u.must_change) {
    $('main').innerHTML = `<section class="card narrow"><div class="cardhead">${icon('key', 'acc')}<h1>${t('Choose your own password')}</h1></div>${passwordForm(true)}</section>`;
    wirePassword(); return;
  }
  $('main').innerHTML = `
    <section class="hero">
      <h1>${t('Welcome, {name}', { name: esc(u.username) })}</h1>
      <p class="muted">${t('Choose a workspace, or start a new project.')}</p>
    </section>
    <div class="home">
      <div class="col">
        <section class="stack">
          <h2 class="sect">${t('Workspaces')}</h2>
          <div class="wsgrid">${workspaceCards()}</div>
          ${me.teams.length ? '' : `<p class="muted small">${t('You are not in a team yet. Your administrator adds you to team projects.')}</p>`}
          <p class="muted small">${t('The background databases (BAFU, ecoinvent) are installed once on the server and stay unchanged for everyone.')}</p>
        </section>
        ${newProjectCard()}
      </div>
      <aside class="col">
        <section class="card" id="claudeCard"></section>
        <section class="card">
          <div class="cardhead">${icon('user', 'acc')}<h2>${t('Account')}</h2></div>
          <p class="small">${t('Signed in as {name}', { name: `<b>${esc(u.username)}</b>` })} · ${u.role === 'admin' ? t('administrator') : t('user')}</p>
          ${me.storage ? `<p class="muted small">${t('Your projects use {size} on the server.', { size: bytes(me.storage) })}</p>` : ''}
          <details id="pwBox"><summary class="btn small">${t('Change password')}</summary>${passwordForm(false)}</details>
        </section>
      </aside>
    </div>`;
  document.querySelectorAll('input[name="kind"]').forEach(r => r.onchange = () => {
    $('newBtn').textContent = r.value === 'team' && r.checked ? t('Create and choose members') : t('Create and open');
  });
  $('newForm').onsubmit = async e => {
    e.preventDefault(); $('newErr').textContent = '';
    const btn = e.submitter, label = btn?.textContent; if (btn) { btn.disabled = true; btn.textContent = t('Copying … (large databases take a minute)'); }
    const tpl = document.querySelector('input[name="tpl"]:checked')?.value || '';
    const team = document.querySelector('input[name="kind"]:checked')?.value === 'team';
    try {
      if (team) {  // the team, with its creator as editor; then the admin page at that team, to add the members
        const tm = await api('/gw/api/admin/team', { name: $('tplName').value.trim(), template: tpl });
        await api('/gw/api/admin/team/member', { team: tm.id, user: me.user.id, role: 'editor' });
        location.href = `/admin#team-${tm.id}`;
      } else { await api('/w/me/api/server/from-template', { template: tpl, name: $('tplName').value.trim() }); location.href = '/w/me/'; }
    }
    catch (err) { $('newErr').textContent = err.message; if (btn) { btn.disabled = false; btn.textContent = label; } }
  };
  wirePassword();
  renderClaude();
}

function renderClaude() {
  const steps = [
    me.extension ? `<a href="/gw/download/lca-wrench.mcpb" download>${t('Download the extension')}</a> ${t('and open it with Claude Desktop.')}` : t('Install the LCA Wrench extension in Claude Desktop (from your administrator).'),
    t('Create an access token below.'),
    t('In the extension\'s settings: server address {url} and the token.', { url: `<code>${esc(location.origin)}</code>` }),
  ];
  $('claudeCard').innerHTML = `<div class="cardhead">${icon('spark', 'acc')}<h2>${t('Claude Desktop')}</h2></div>
    <p class="muted small">${t('Let Claude search processes, build models and calculate in your projects and team projects, with your rights there.')}</p>
    <ol class="steps small">${steps.map(s => `<li>${s}</li>`).join('')}</ol>
    ${newToken ? `<div class="notice"><p class="small"><b>${t('Your new access token, shown only now:')}</b></p>
      <div class="row"><input id="tokVal" readonly value="${esc(newToken)}" aria-label="${t('Access token')}"><button class="btn" type="button" id="tokCopy">${t('Copy')}</button></div>
      <p class="muted small">${t('Paste it into the extension settings in Claude Desktop. Keep it like a password.')}</p></div>` : ''}
    ${tokens.length ? `<ul class="toklist">${tokens.map(tk => `<li><span>${icon('key')}<b>${esc(tk.name)}</b>
        <span class="muted small">${t('created {date}', { date: when(tk.created) })} · ${tk.last_used ? t('last used {date}', { date: when(tk.last_used) }) : t('not used yet')}</span></span>
        <button class="btn small danger" data-revoke="${tk.id}" data-name="${esc(tk.name)}">${t('Revoke')}</button></li>`).join('')}</ul>` : ''}
    <form id="tokForm" class="row"><label>${t('Name of the new token')}<input id="tokName" maxlength="80" value="${esc(t('Claude Desktop'))}" required></label>
      <button class="btn" type="submit">${t('Create access token')}</button></form>
    <p class="err" id="tokErr" role="alert"></p>
    <p class="muted small">${t('The token can do what you can do in your workspaces, nothing in your account. Data Claude reads goes to Anthropic; mind the licences of the background data.')}</p>`;
  $('tokForm').onsubmit = async e => {
    e.preventDefault(); $('tokErr').textContent = '';
    try { const r = await api('/gw/api/tokens', { name: $('tokName').value.trim() }); newToken = r.token; tokens = r.tokens; renderClaude(); $('tokVal').select(); }
    catch (err) { $('tokErr').textContent = err.message; }
  };
  // navigator.clipboard exists only over HTTPS or on localhost; on a LAN address (http://192.168…) fall back to execCommand
  if ($('tokCopy')) $('tokCopy').onclick = async () => {
    const b = $('tokCopy'), field = $('tokVal');
    let ok = false;
    try { await navigator.clipboard.writeText(newToken); ok = true; }
    catch (_) { field.focus(); field.select(); try { ok = document.execCommand('copy'); } catch (_) { ok = false; } }
    b.textContent = ok ? `✓ ${t('Copied')}` : t('Copy');
    b.classList.toggle('primary', ok);
    $('tokErr').textContent = ok ? '' : t('Copying is blocked in this browser. The token is selected: copy it with Cmd+C or Ctrl+C.');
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
      const first = me.user.must_change;
      me = await api('/gw/api/me');
      if (first) tokens = (await api('/gw/api/tokens')).tokens;
      render();
      if (!first) { $('pwBox').open = true; $('pwOk').textContent = t('Password changed.'); }
    } catch (err) { $('pwErr').textContent = err.message; }
  };
}

(async () => {
  me = await api('/gw/api/me');
  if (!me.user.must_change) tokens = (await api('/gw/api/tokens')).tokens;
  render();
})().catch(e => { $('main').innerHTML = `<p class="err">${esc(e.message)}</p>`; });
