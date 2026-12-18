'use strict';
import { $, api, header, wireHeader, t } from './gw.js';
$('top').innerHTML = header(null); wireHeader();
document.title = `LCA Wrench · ${t('Log in')}`;
$('loginTitle').textContent = t('Log in');
$('loginLead').textContent = t('LCA Wrench on this server. Accounts are managed by your administrator.');
$('userLabel').textContent = t('User name');
$('pwLabel').textContent = t('Password');
const form = $('loginForm'), btn = form.querySelector('button[type=submit]');
btn.textContent = t('Log in');
form.onsubmit = async e => {
  e.preventDefault();
  if (btn.disabled) return;
  $('err').textContent = ''; btn.disabled = true; btn.textContent = t('Logging in …');
  try {
    await api('/gw/api/login', { username: $('username').value.trim(), password: $('password').value });
    location.href = '/';
  } catch (err) {
    $('err').textContent = err.message; $('password').value = ''; $('password').focus();
    btn.disabled = false; btn.textContent = t('Log in');
  }
};
// Enter in either field logs in (some browsers' password autofill takes the first Enter otherwise)
for (const id of ['username', 'password']) {
  $(id).addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });
}
