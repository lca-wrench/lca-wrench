'use strict';
import { $, esc, api, header, wireHeader, when, t, bytes } from './gw.js';

let me, A, notice = '', poll = null;
// adding a whole group: the pasted list, an Excel file, the server's check of it, and the accounts it created
const bulk = { text: '', xlsx: '', file: '', check: null, result: null };
document.title = `LCA Wrench · ${t('Administration')}`;
const opt = (v, cur, label = v) => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(label)}</option>`;
const tempPassword = () => { const a = new Uint8Array(12); crypto.getRandomValues(a); return Array.from(a, b => 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'[b % 56]).join(''); };
const userSize = id => A.storage.users[String(id)];
const teamSize = id => A.storage.teams[String(id)];
const sum = o => Object.values(o).reduce((a, b) => a + b, 0);

// the version on this server, when scripts/server-autodeploy.sh deploys it (SERVER.md, «Deploying by git push»)
function deployCard() {
  const d = A.deploy;
  if (!d) return '';
  const state = { ok: [t('running'), 'acc'], failed: [t('failed'), 'hot'], deploying: [t('deploying …'), ''] }[d.state] || [d.state || '?', ''];
  return `<section class="card"><h2>${t('Version')} <span class="chip ${state[1]}">${esc(state[0])}</span></h2>
    <p class="small"><code>${esc((d.commit || '').slice(0, 10))}</code> ${esc(d.subject || '')}</p>
    <p class="muted small">${t('Branch {branch} · {author} · {when}', { branch: esc(d.branch || '?'), author: esc(d.author || '?'), when: d.time ? when(Number(d.time)) : '–' })}</p>
    ${d.message ? `<p class="${d.state === 'failed' ? 'err' : 'small'}">${esc(t(d.message))}</p>` : ''}
    ${d.state === 'failed' && d.log ? `<details><summary class="btn small">${t('Log')}</summary><pre class="log">${esc(d.log)}</pre></details>` : ''}
  </section>`;
}

function storageCard() {
  const s = A.storage, d = s.disk, b = A.backup;
  const low = d.free < d.total * 0.1;
  const old = b.last && Date.now() / 1000 - b.last > 2 * 86400;
  const backupInfo = !b.enabled
    ? `<p class="err">${t('Backups are not set up. Set LCA_WRENCH_BACKUP_DIR (SERVER.md, «Backups»); until then nothing is backed up automatically.')}</p>`
    : `<p class="small">${t('Every night after {hour}:00 into {folder}; the newest {keep} are kept. Unchanged files are shared between backups.', { hour: b.hour, folder: esc(b.folder), keep: b.keep })}</p>
       <p class="small">${b.last ? t('Last backup: {when} ({count} kept, {size} in all).', { when: when(b.last), count: b.count, size: bytes(s.backups) }) : t('No backup yet.')}</p>
       ${b.error ? `<p class="err">${t('The last backup failed: {error}', { error: esc(b.error) })}</p>` : ''}
       ${old && !b.error ? `<p class="err">${t('The last backup is older than two days.')}</p>` : ''}
       <div class="row"><button class="btn" id="backupBtn" ${b.running ? 'disabled' : ''}>${b.running ? t('Backup running …') : t('Back up now')}</button></div>
       <p class="muted small">${t('Copy the backups off this server as well (restic, borg, the institution\'s backup): a backup on the same disk does not help when the disk fails.')}</p>`;
  return `<section class="card"><h2>${t('Storage and backups')}</h2>
    <div class="bar" role="img" aria-label="${t('Disk: {used} of {total} used, {free} free.', { used: bytes(d.used), total: bytes(d.total), free: bytes(d.free) })}"><span style="width:${Math.min(100, Math.round(d.used / d.total * 100))}%" class="${low ? 'hot' : ''}"></span></div>
    <p class="small">${t('Disk: {used} of {total} used, {free} free.', { used: bytes(d.used), total: bytes(d.total), free: bytes(d.free) })}
      <span class="muted">${t('Private projects {users} · team projects {teams}', { users: bytes(sum(s.users)), teams: bytes(sum(s.teams)) })}</span></p>
    ${low ? `<p class="err">${t('Less than 10 % of the disk is free.')}</p>` : ''}
    ${backupInfo}</section>`;
}

function bulkCard() {
  const c = bulk.check, r = bulk.result;
  const list = (names, label) => names.length ? `<details><summary class="btn small">${esc(label)}</summary><p class="small">${names.map(esc).join(', ')}</p></details>` : '';
  const checked = !c ? '' : `
    <p class="small">${t('{n} addresses: {new} new, {existing} with an account already, {invalid} not usable as user names.', { n: c.new.length + c.existing.length + c.invalid.length, new: c.new.length, existing: c.existing.length, invalid: c.invalid.length })}</p>
    <div class="row">${list(c.new, t('New ({n})', { n: c.new.length }))}${list(c.existing, t('Existing ({n})', { n: c.existing.length }))}${list(c.invalid, t('Not usable ({n})', { n: c.invalid.length }))}</div>
    <form class="row" id="bkForm">
      <label>${t('Add everyone to a team project')}<select id="bkTeam">${opt('', '', t('no team'))}${A.teams.map(tm => opt(String(tm.id), '', tm.name)).join('')}</select></label>
      <label>${t('Role in the team')}<select id="bkTeamRole">${opt('viewer', 'viewer', t('viewer'))}${opt('editor', 'viewer', t('editor'))}</select></label>
      <button class="btn primary" type="submit" ${c.new.length || c.existing.length ? '' : 'disabled'}>${c.new.length ? t('Create {n} accounts', { n: c.new.length }) : t('Add to the team')}</button></form>`;
  const done = !r ? '' : `<div class="notice stack">
    <p class="small"><b>${t('{n} accounts created.', { n: r.created.length })}</b> ${r.team ? t('Everyone is in the team {team}.', { team: esc(r.team) }) : ''}
      ${t('The temporary passwords are shown only now: download the list and send each person their password privately (e.g. by a mail merge). They must choose their own at the first login.')}</p>
    ${r.created.length ? `<div class="row"><button class="btn primary" id="bkCsv">${t('Download list (CSV)')}</button></div>
    <textarea readonly rows="${Math.min(8, r.created.length + 1)}" class="mono" aria-label="${t('User names and temporary passwords')}">${esc(r.created.map(u => `${u.username}\t${u.password}`).join('\n'))}</textarea>` : ''}
    ${r.existing.length ? `<p class="muted small">${t('Already had an account (unchanged): {names}', { names: esc(r.existing.join(', ')) })}</p>` : ''}</div>`;
  return `<section class="card"><h2>${t('Add a group')}</h2>
    <p class="muted small">${t('Paste the email addresses of a group: a column copied from Excel, a CSV or an email distribution list. Or choose an Excel or CSV file. Each address becomes a user name with its own temporary password; the server sends no emails.')}</p>
    <textarea id="bkText" rows="5" placeholder="anna.muster@example.org&#10;ben.beispiel@example.org">${esc(bulk.text)}</textarea>
    <div class="row"><label>${t('or a file')}<input type="file" id="bkFile" accept=".xlsx,.csv,.tsv,.txt"></label>
      ${bulk.file ? `<span class="chip">${esc(bulk.file)}</span>` : ''}
      <button class="btn" id="bkCheck">${t('Check list')}</button></div>
    ${checked}${done}</section>`;
}

function render() {
  $('top').innerHTML = header(me.user); wireHeader();
  $('main').innerHTML = `
  <p class="err" id="err" role="alert"></p>
  <section class="card"><h1>${t('Accounts')}</h1>
    <div class="tbl"><table><thead><tr><th>${t('User')}</th><th>${t('Role')}</th><th>${t('Status')}</th><th>${t('Last login')}</th><th class="num">${t('Storage')}</th><th></th></tr></thead><tbody>
    ${A.users.map(u => `<tr><td>${esc(u.username)}${u.must_change ? ` <span class="chip">${t('temporary password')}</span>` : ''}${A.tokens?.[u.id] ? ` <span class="chip" title="${t('Access tokens for Claude Desktop')}">${t('{n} access tokens', { n: A.tokens[u.id] })}</span>` : ''}</td>
      <td><select data-role="${u.id}" aria-label="${t('Role of {name}', { name: esc(u.username) })}">${opt('user', u.role, t('user'))}${opt('admin', u.role, t('administrator'))}</select></td>
      <td>${u.disabled ? `<span class="chip">${t('disabled')}</span>` : `<span class="chip acc">${t('active')}</span>`}</td>
      <td class="small muted">${when(u.last_login)}</td>
      <td class="small num">${bytes(userSize(u.id) ?? 0)}</td>
      <td class="acts"><button class="btn small" data-disable="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? t('Enable') : t('Disable')}</button>
          <button class="btn small" data-reset="${u.id}" data-name="${esc(u.username)}">${t('Reset password')}</button>
          ${u.id === me.user.id ? '' : `<button class="btn small danger" data-deluser="${u.id}" data-name="${esc(u.username)}">${t('Delete')}</button>`}</td></tr>`).join('')}
    </tbody></table></div>
    <form class="row" id="userForm"><label>${t('New user name')}<input id="nuName" required maxlength="64" pattern="[A-Za-z0-9][A-Za-z0-9._@+\\-]{1,63}"></label>
      <label>${t('Role')}<select id="nuRole">${opt('user', 'user', t('user'))}${opt('admin', 'user', t('administrator'))}</select></label>
      <button class="btn primary" type="submit">${t('Create account')}</button></form>
    <p class="small" id="secret" role="status">${esc(notice)}</p>
  </section>
  ${bulkCard()}
  <section class="card"><h2>${t('Team projects')}</h2>
    <p class="muted small">${t('A team project is one Brightway project shared by its members. Editors change it, viewers read and calculate. All members work in the same project at the same time; changes of one appear for the others.')}</p>
    ${A.teams.map(tm => `<div class="card" id="team-${tm.id}" style="padding:12px"><div class="row" style="align-items:center"><h3 style="margin-right:auto">${esc(tm.name)}</h3>
      <span class="chip">${tm.template ? t('from {name}', { name: esc(tm.template) }) : t('empty project')}</span>
      <span class="chip">${bytes(teamSize(tm.id) ?? 0)}</span>
      <button class="btn small danger" data-delteam="${tm.id}" data-name="${esc(tm.name)}">${t('Remove team')}</button></div>
      <div class="tbl"><table><tbody>${tm.members.map(m => `<tr><td>${esc(m.username)}</td>
        <td><select data-member="${tm.id}:${m.id}" aria-label="${t('Role of {name} in {team}', { name: esc(m.username), team: esc(tm.name) })}">${opt('viewer', m.role, t('viewer'))}${opt('editor', m.role, t('editor'))}</select></td>
        <td><button class="btn small" data-unmember="${tm.id}:${m.id}">${t('Remove')}</button></td></tr>`).join('') || `<tr><td class="muted small">${t('No members yet.')}</td></tr>`}</tbody></table></div>
      <form class="row" data-addmember="${tm.id}"><label>${t('Add member')}<select name="user">${A.users.filter(u => !tm.members.some(m => m.id === u.id)).map(u => opt(String(u.id), '', u.username)).join('')}</select></label>
        <label>${t('Role')}<select name="role">${opt('viewer', 'viewer', t('viewer'))}${opt('editor', 'viewer', t('editor'))}</select></label><button class="btn small" type="submit">${t('Add')}</button></form></div>`).join('')}
    <form class="row" id="teamForm"><label>${t('New team project')}<input id="ntName" required maxlength="80"></label>
      <label>${t('Background')}<select id="ntTpl">${A.templates.map(tp => opt(tp.name, '', `${tp.name} (${tp.databases.join(', ')})`)).join('')}${opt('', 'x', t('Empty project'))}</select></label>
      <button class="btn primary" type="submit">${t('Create team')}</button></form>
  </section>
  ${deployCard()}
  ${storageCard()}
  <section class="card"><h2>${t('Background projects')}</h2>
    ${A.templates.length ? `<ul>${A.templates.map(tp => `<li><b>${esc(tp.name)}</b> <span class="muted small">${esc(tp.databases.join(', '))}</span></li>`).join('')}</ul>` : `<p class="muted small">${t('None installed yet.')}</p>`}
    <p class="muted small">${t('Installed by the administration into the templates folder (SERVER.md, «Background data»). They are read-only for everyone; users copy them into their own projects. ecoinvent may only be installed with a licence that covers every user of this server.')}</p>
  </section>
  <section class="card"><h2>${t('Running calculation processes')} <span class="chip">${t('{n} of {max}', { n: A.workers.length, max: A.max_workers })}</span></h2>
    <div class="tbl"><table><thead><tr><th>${t('Workspace')}</th><th>${t('Memory')}</th><th>${t('Idle')}</th><th></th></tr></thead><tbody>
    ${A.workers.map(w => `<tr><td>${esc(wsName(w.workspace))}</td><td>${w.rss_mb ?? '?'} MB</td><td>${Math.round(w.idle_s / 60)} min</td><td><button class="btn small" data-stop="${esc(w.workspace)}">${t('Stop')}</button></td></tr>`).join('') || `<tr><td class="muted small" colspan="4">${t('None.')}</td></tr>`}
    </tbody></table></div>
  </section>
  <section class="card"><h2>${t('Recent events')}</h2><div class="tbl"><table><tbody>
    ${A.audit.map(a => `<tr><td class="small muted">${when(a.time)}</td><td>${esc(a.actor || '')}</td><td>${esc(a.action)}</td><td class="small">${esc(a.detail || '')}</td></tr>`).join('')}
  </tbody></table></div></section>`;
  wire();
  clearTimeout(poll);
  if (A.backup.running) poll = setTimeout(() => load().catch(() => {}), 3000);  // until the backup is done
}
// u3 / t1 as the admin knows them: the user's or the team's name
function wsName(key) {
  const id = +key.slice(1);
  const hit = key[0] === 'u' ? A.users.find(u => u.id === id)?.username : A.teams.find(tm => tm.id === id)?.name;
  return hit ? `${hit} (${key})` : key;
}
async function act(fn) { $('err').textContent = ''; notice = ''; try { await fn(); await load(); } catch (e) { $('err').textContent = e.message; window.scrollTo(0, 0); } }
function wire() {
  document.querySelectorAll('[data-role]').forEach(el => el.onchange = () => act(() => api('/gw/api/admin/user/update', { id: +el.dataset.role, role: el.value })));
  document.querySelectorAll('[data-disable]').forEach(el => el.onclick = () => act(() => api('/gw/api/admin/user/update', { id: +el.dataset.disable, disabled: el.dataset.v === '1' })));
  document.querySelectorAll('[data-reset]').forEach(el => el.onclick = () => act(async () => {
    const pw = tempPassword(); await api('/gw/api/admin/user/password', { id: +el.dataset.reset, password: pw });
    notice = t('Temporary password for {name}: {pw} (pass it on privately; it must be changed at the next login).', { name: el.dataset.name, pw });
  }));
  document.querySelectorAll('[data-deluser]').forEach(el => el.onclick = () => {
    const name = el.dataset.name, typed = prompt(t('Delete the account {name} with all its private projects ({size})? This cannot be undone; team projects stay. Type the user name to confirm:', { name, size: bytes(userSize(+el.dataset.deluser) ?? 0) }));
    if (typed === null) return;
    if (typed.trim().toLowerCase() !== name.toLowerCase()) { $('err').textContent = t('The name did not match; nothing was deleted.'); return; }
    act(async () => { await api('/gw/api/admin/user/delete', { id: +el.dataset.deluser }); notice = t('Account {name} deleted.', { name }); });
  });
  $('userForm').onsubmit = e => { e.preventDefault(); const pw = tempPassword(), name = $('nuName').value.trim();
    act(async () => { await api('/gw/api/admin/user', { username: name, password: pw, role: $('nuRole').value });
      notice = t('Account {name} created. Temporary password: {pw} (pass it on privately; it must be changed at the first login).', { name, pw }); }); };
  $('teamForm').onsubmit = e => { e.preventDefault(); const b = e.submitter; if (b) { b.disabled = true; b.textContent = t('Creating … (copying the background)'); }
    act(() => api('/gw/api/admin/team', { name: $('ntName').value.trim(), template: $('ntTpl').value })); };
  document.querySelectorAll('[data-addmember]').forEach(f => f.onsubmit = e => { e.preventDefault();
    act(() => api('/gw/api/admin/team/member', { team: +f.dataset.addmember, user: +f.user.value, role: f.role.value })); });
  document.querySelectorAll('[data-member]').forEach(el => el.onchange = () => { const [tm, u] = el.dataset.member.split(':');
    act(() => api('/gw/api/admin/team/member', { team: +tm, user: +u, role: el.value })); });
  document.querySelectorAll('[data-unmember]').forEach(el => el.onclick = () => { const [tm, u] = el.dataset.unmember.split(':');
    act(() => api('/gw/api/admin/team/member', { team: +tm, user: +u, role: null })); });
  document.querySelectorAll('[data-delteam]').forEach(el => el.onclick = () => {
    const name = el.dataset.name, typed = prompt(t('Delete the team {name} with its project ({size})? Its members lose access and the project is removed from the server; this cannot be undone. Type the team name to confirm:', { name, size: bytes(teamSize(+el.dataset.delteam) ?? 0) }));
    if (typed === null) return;
    if (typed.trim().toLowerCase() !== name.toLowerCase()) { $('err').textContent = t('The name did not match; nothing was deleted.'); return; }
    act(() => api('/gw/api/admin/team/delete', { id: +el.dataset.delteam }));
  });
  document.querySelectorAll('[data-stop]').forEach(el => el.onclick = () => act(() => api(`/gw/api/admin/worker/stop?workspace=${encodeURIComponent(el.dataset.stop)}`, {})));
  const bb = $('backupBtn'); if (bb) bb.onclick = () => act(() => api('/gw/api/admin/backup', {}));
  wireBulk();
}
function wireBulk() {
  $('bkText').oninput = e => { bulk.text = e.target.value; bulk.check = null; };
  $('bkFile').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    bulk.check = null; bulk.result = null; bulk.file = f.name; bulk.xlsx = '';
    if (/\.xlsx$/i.test(f.name)) {
      const bytes = new Uint8Array(await f.arrayBuffer());
      let bin = ''; for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      bulk.xlsx = btoa(bin);
    } else bulk.text = await f.text();
    render();
  };
  $('bkCheck').onclick = () => act(async () => {
    bulk.result = null;
    bulk.check = await api('/gw/api/admin/users/check', { text: bulk.text, xlsx: bulk.xlsx });
  });
  const form = $('bkForm');
  if (form) form.onsubmit = e => { e.preventDefault(); const b = e.submitter; if (b) { b.disabled = true; b.textContent = t('Creating …'); }
    const team = $('bkTeam').value;
    act(async () => {
      const out = await api('/gw/api/admin/users/import', { names: [...bulk.check.new, ...bulk.check.existing], team: team ? +team : null, team_role: $('bkTeamRole').value });
      bulk.result = { ...out, team: team ? A.teams.find(tm => tm.id === +team)?.name : '' };
      bulk.check = null; bulk.text = ''; bulk.xlsx = ''; bulk.file = '';
    }); };
  const csv = $('bkCsv');
  if (csv) csv.onclick = () => {
    // semicolons and a BOM: Excel with Swiss or German settings opens it in columns, with umlauts intact
    const rows = [[t('User name'), t('Temporary password'), t('Address')], ...bulk.result.created.map(u => [u.username, u.password, location.origin])];
    const blob = new Blob(['\ufeff' + rows.map(r => r.join(';')).join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'lca-wrench-accounts.csv'; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
}
async function load() { A = await api('/gw/api/admin'); render(); }
// /admin#team-3 (the link on the start page): show that team once the page is there
function toTeam() {
  const el = location.hash.startsWith('#team-') && document.getElementById(location.hash.slice(1));
  if (!el) return;
  el.scrollIntoView({ block: 'start' }); el.classList.add('flash');
  el.querySelector('[data-addmember] select')?.focus({ preventScroll: true });
  history.replaceState(null, '', location.pathname);  // not again after every reload of the page's data
}
(async () => { me = await api('/gw/api/me'); if (me.user.must_change) { location.href = '/'; return; } await load(); toTeam(); })()
  .catch(e => { $('main').innerHTML = `<p class="err">${esc(e.message)}</p>`; });
