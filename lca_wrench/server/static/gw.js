// Shared helpers of the gateway pages: JSON requests with the session's CSRF token.
'use strict';
export const $ = id => document.getElementById(id);
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const csrf = () => (document.cookie.match(/(?:^|; )lcaw_csrf=([^;]*)/) || [])[1] || '';
export async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': decodeURIComponent(csrf()) }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && !location.pathname.startsWith('/login')) { location.href = '/login'; throw new Error('Please log in.'); }
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map(x => x.msg).join(', ') : 'The request failed.');
  return data;
}
export async function logout() { try { await api('/gw/api/logout', {}); } finally { location.href = '/login'; } }
export const when = t => t ? new Date(t * 1000).toLocaleString() : '–';
export const LOGO = '<svg viewBox="0 0 120 120" aria-hidden="true"><path d="M60 8 L105 34 L105 86 L60 112 L15 86 L15 34 Z" fill="#15201B"/><circle cx="60" cy="60" r="14" fill="#F3F6F4"/><path d="M56.2 20.2 A40 40 0 0 1 98.5 70.7 L85.8 78.9 L83.1 66.4 A24 24 0 0 0 57.7 36.1 L68.4 29.1 Z" fill="#4CC2A6"/><path d="M96.4 76.6 A40 40 0 0 1 31.5 88.0 L30.7 73.0 L42.9 76.8 A24 24 0 0 0 81.8 70.0 L82.6 82.7 Z" fill="#F4C95D"/><path d="M27.4 83.2 A40 40 0 0 1 50.0 21.3 L63.4 28.2 L54.0 36.8 A24 24 0 0 0 40.5 73.9 L29.1 68.2 Z" fill="#E8664A"/></svg>';
export function header(user) {
  return `<header class="top"><a class="brand" href="/">${LOGO}<span>LCA Wrench</span></a>
    ${user ? `<span class="chip">${esc(user.username)}${user.role === 'admin' ? ' · admin' : ''}</span>
    ${user.role === 'admin' ? '<a class="btn small" href="/admin">Administration</a>' : ''}
    <button class="btn small" id="logoutBtn">Log out</button>` : ''}</header>`;
}
export function wireHeader() { const b = $('logoutBtn'); if (b) b.onclick = logout; }
