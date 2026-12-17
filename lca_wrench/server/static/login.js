'use strict';
import { $, api, header } from './gw.js';
$('top').innerHTML = header(null);
const form = $('loginForm'), btn = form.querySelector('button[type=submit]');
form.onsubmit = async e => {
  e.preventDefault();
  if (btn.disabled) return;
  $('err').textContent = ''; btn.disabled = true; btn.textContent = 'Logging in …';
  try {
    await api('/gw/api/login', { username: $('username').value.trim(), password: $('password').value });
    location.href = '/';
  } catch (err) {
    $('err').textContent = err.message; $('password').value = ''; $('password').focus();
    btn.disabled = false; btn.textContent = 'Log in';
  }
};
// Enter in either field logs in (some browsers' password autofill takes the first Enter otherwise)
for (const id of ['username', 'password']) {
  $(id).addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });
}
