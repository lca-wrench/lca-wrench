'use strict';
import { $, api, header } from './gw.js';
$('top').innerHTML = header(null);
$('loginForm').onsubmit = async e => {
  e.preventDefault(); $('err').textContent = '';
  try {
    await api('/gw/api/login', { username: $('username').value.trim(), password: $('password').value });
    location.href = '/';
  } catch (err) { $('err').textContent = err.message; $('password').value = ''; $('password').focus(); }
};
