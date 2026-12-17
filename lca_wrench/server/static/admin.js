'use strict';
import { $, esc, api, header, wireHeader, when } from './gw.js';

let me, A, notice = '';
const opt = (v, cur, label = v) => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(label)}</option>`;
const tempPassword = () => { const a = new Uint8Array(12); crypto.getRandomValues(a); return Array.from(a, b => 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'[b % 56]).join(''); };

function render() {
  $('top').innerHTML = header(me.user); wireHeader();
  $('main').innerHTML = `
  <p class="err" id="err" role="alert"></p>
  <section class="card"><h1>Accounts</h1>
    <div class="tbl"><table><thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last login</th><th></th></tr></thead><tbody>
    ${A.users.map(u => `<tr><td>${esc(u.username)}${u.must_change ? ' <span class="chip">temporary password</span>' : ''}</td>
      <td><select data-role="${u.id}" aria-label="Role of ${esc(u.username)}">${opt('user', u.role)}${opt('admin', u.role, 'administrator')}</select></td>
      <td>${u.disabled ? '<span class="chip">disabled</span>' : '<span class="chip acc">active</span>'}</td>
      <td class="small muted">${when(u.last_login)}</td>
      <td><button class="btn small" data-disable="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? 'Enable' : 'Disable'}</button>
          <button class="btn small" data-reset="${u.id}" data-name="${esc(u.username)}">Reset password</button></td></tr>`).join('')}
    </tbody></table></div>
    <form class="row" id="userForm"><label>New user name<input id="nuName" required maxlength="64" pattern="[A-Za-z0-9][A-Za-z0-9._@\\-]{1,63}"></label>
      <label>Role<select id="nuRole">${opt('user', 'user')}${opt('admin', 'user', 'administrator')}</select></label>
      <button class="btn primary" type="submit">Create account</button></form>
    <p class="small" id="secret" role="status">${esc(notice)}</p>
  </section>
  <section class="card"><h2>Team projects</h2>
    <p class="muted small">A team project is one Brightway project shared by its members. Editors change it, viewers read and calculate. All members work in the same project at the same time; changes of one appear for the others.</p>
    ${A.teams.map(t => `<div class="card" style="padding:12px"><div class="row" style="align-items:center"><h3 style="margin-right:auto">${esc(t.name)}</h3>
      <span class="chip">${t.template ? 'from ' + esc(t.template) : 'empty project'}</span>
      <button class="btn small" data-delteam="${t.id}" data-name="${esc(t.name)}">Remove team</button></div>
      <div class="tbl"><table><tbody>${t.members.map(m => `<tr><td>${esc(m.username)}</td>
        <td><select data-member="${t.id}:${m.id}" aria-label="Role of ${esc(m.username)} in ${esc(t.name)}">${opt('viewer', m.role)}${opt('editor', m.role)}</select></td>
        <td><button class="btn small" data-unmember="${t.id}:${m.id}">Remove</button></td></tr>`).join('') || '<tr><td class="muted small">No members yet.</td></tr>'}</tbody></table></div>
      <form class="row" data-addmember="${t.id}"><label>Add member<select name="user">${A.users.filter(u => !t.members.some(m => m.id === u.id)).map(u => opt(String(u.id), '', u.username)).join('')}</select></label>
        <label>Role<select name="role">${opt('viewer', 'viewer')}${opt('editor', 'viewer')}</select></label><button class="btn small" type="submit">Add</button></form></div>`).join('')}
    <form class="row" id="teamForm"><label>New team project<input id="ntName" required maxlength="80"></label>
      <label>Background<select id="ntTpl">${A.templates.map(t => opt(t.name, '', `${t.name} (${t.databases.join(', ')})`)).join('')}${opt('', 'x', 'Empty project')}</select></label>
      <button class="btn primary" type="submit">Create team</button></form>
  </section>
  <section class="card"><h2>Background projects</h2>
    ${A.templates.length ? `<ul>${A.templates.map(t => `<li><b>${esc(t.name)}</b> <span class="muted small">${esc(t.databases.join(', '))}</span></li>`).join('')}</ul>` : '<p class="muted small">None installed yet.</p>'}
    <p class="muted small">Installed by the administration into the templates folder (SERVER.md, «Background data»). They are read-only for everyone; users copy them into their own projects. ecoinvent may only be installed with a licence that covers every user of this server.</p>
  </section>
  <section class="card"><h2>Running calculation processes <span class="chip">${A.workers.length} of ${A.max_workers}</span></h2>
    <div class="tbl"><table><thead><tr><th>Workspace</th><th>Memory</th><th>Idle</th><th></th></tr></thead><tbody>
    ${A.workers.map(w => `<tr><td>${esc(w.workspace)}</td><td>${w.rss_mb ?? '?'} MB</td><td>${Math.round(w.idle_s / 60)} min</td><td><button class="btn small" data-stop="${esc(w.workspace)}">Stop</button></td></tr>`).join('') || '<tr><td class="muted small" colspan="4">None.</td></tr>'}
    </tbody></table></div>
  </section>
  <section class="card"><h2>Recent events</h2><div class="tbl"><table><tbody>
    ${A.audit.map(a => `<tr><td class="small muted">${when(a.time)}</td><td>${esc(a.actor || '')}</td><td>${esc(a.action)}</td><td class="small">${esc(a.detail || '')}</td></tr>`).join('')}
  </tbody></table></div></section>`;
  wire();
}
async function act(fn) { $('err').textContent = ''; notice = ''; try { await fn(); await load(); } catch (e) { $('err').textContent = e.message; window.scrollTo(0, 0); } }
function wire() {
  document.querySelectorAll('[data-role]').forEach(el => el.onchange = () => act(() => api('/gw/api/admin/user/update', { id: +el.dataset.role, role: el.value })));
  document.querySelectorAll('[data-disable]').forEach(el => el.onclick = () => act(() => api('/gw/api/admin/user/update', { id: +el.dataset.disable, disabled: el.dataset.v === '1' })));
  document.querySelectorAll('[data-reset]').forEach(el => el.onclick = () => act(async () => {
    const pw = tempPassword(); await api('/gw/api/admin/user/password', { id: +el.dataset.reset, password: pw });
    notice = `Temporary password for ${el.dataset.name}: ${pw} (pass it on privately; it must be changed at the next login).`;
  }));
  $('userForm').onsubmit = e => { e.preventDefault(); const pw = tempPassword(), name = $('nuName').value.trim();
    act(async () => { await api('/gw/api/admin/user', { username: name, password: pw, role: $('nuRole').value });
      notice = `Account ${name} created. Temporary password: ${pw} (pass it on privately; it must be changed at the first login).`; }); };
  $('teamForm').onsubmit = e => { e.preventDefault(); const b = e.submitter; if (b) { b.disabled = true; b.textContent = 'Creating … (copying the background)'; }
    act(() => api('/gw/api/admin/team', { name: $('ntName').value.trim(), template: $('ntTpl').value })); };
  document.querySelectorAll('[data-addmember]').forEach(f => f.onsubmit = e => { e.preventDefault();
    act(() => api('/gw/api/admin/team/member', { team: +f.dataset.addmember, user: +f.user.value, role: f.role.value })); });
  document.querySelectorAll('[data-member]').forEach(el => el.onchange = () => { const [t, u] = el.dataset.member.split(':');
    act(() => api('/gw/api/admin/team/member', { team: +t, user: +u, role: el.value })); });
  document.querySelectorAll('[data-unmember]').forEach(el => el.onclick = () => { const [t, u] = el.dataset.unmember.split(':');
    act(() => api('/gw/api/admin/team/member', { team: +t, user: +u, role: null })); });
  document.querySelectorAll('[data-delteam]').forEach(el => el.onclick = () => {
    if (confirm(`Remove the team ${el.dataset.name}? Its members lose access. The project files stay on the server (teams folder).`))
      act(() => api('/gw/api/admin/team/delete', { id: +el.dataset.delteam })); });
  document.querySelectorAll('[data-stop]').forEach(el => el.onclick = () => act(() => api(`/gw/api/admin/worker/stop?workspace=${encodeURIComponent(el.dataset.stop)}`, {})));
}
async function load() { A = await api('/gw/api/admin'); render(); }
(async () => { me = await api('/gw/api/me'); if (me.user.must_change) { location.href = '/'; return; } await load(); })()
  .catch(e => { $('main').innerHTML = `<p class="err">${esc(e.message)}</p>`; });
