// HTTP client for an LCA Wrench server (server mode): the gateway at `url`, an access token of one user.
// Workspaces: "me" (the user's private projects) and "team-<id>" (a team project), as in the browser.

const PRIVATE_HOST = /^(localhost|127\.\d+\.\d+\.\d+|\[::1\]|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|[a-z0-9-]+\.local)$/i;
const WORKSPACE = /^(me|team-\d+)$/;

export class LcaWrenchError extends Error {}

export function checkUrl(raw) {
  let u;
  try {
    u = new URL(String(raw || '').trim());
  } catch {
    throw new LcaWrenchError('The server address is not a URL (e.g. https://lca.example.org).');
  }
  if (u.protocol !== 'https:' && !(u.protocol === 'http:' && PRIVATE_HOST.test(u.hostname))) {
    // the access token would cross the internet unencrypted
    throw new LcaWrenchError('Use https:// for the server address (plain http only for addresses in a local network).');
  }
  return u.origin;
}

export class LcaWrench {
  constructor({ url, token, lang = 'de', timeoutMs = 600_000, fetchImpl = globalThis.fetch }) {
    this.origin = checkUrl(url);
    // copied tokens often carry a space or line break; the first characters say what was pasted instead
    this.token = String(token ?? '').replace(/\s+/g, '');
    if (!this.token.startsWith('lcaw_')) {
      const got = this.token ? ` (got ${this.token.length} characters starting with "${this.token.slice(0, 4)}")` : ' (empty)';
      throw new LcaWrenchError(`The access token is missing or not an LCA Wrench token (lcaw_…)${got}. Create one on the server's start page.`);
    }
    this.lang = lang === 'en' ? 'en' : 'de';
    this.timeoutMs = timeoutMs;
    this.fetch = fetchImpl;
  }

  async request(path, body) {
    const headers = { Authorization: `Bearer ${this.token}`, 'X-Lang': this.lang, Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    let r;
    try {
      r = await this.fetch(this.origin + path, {
        method: body === undefined ? 'GET' : 'POST', headers, redirect: 'manual',
        body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(this.timeoutMs),
      });
    } catch (e) {
      const code = e.cause?.code || e.name;
      // macOS blocks apps from the local network until the user allows it; the symptom is EHOSTUNREACH
      const mac = code === 'EHOSTUNREACH' && process.platform === 'darwin'
        ? ' On a Mac: allow Claude in System Settings → Privacy & Security → Local Network, then restart Claude.' : '';
      throw new LcaWrenchError(`The LCA Wrench server at ${this.origin} does not answer (${code}). Is the address right, and is this computer in the network (VPN)?${mac}`);
    }
    const text = await r.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { /* not JSON */ }
    if (!r.ok) {
      let detail = data?.detail;
      if (Array.isArray(detail)) detail = detail.map(d => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ');
      if (r.status === 401) detail = 'The access token is not valid (revoked, or the account was disabled). Create a new one on the server\'s start page.';
      throw new LcaWrenchError(`${detail || text.slice(0, 300) || r.statusText} (HTTP ${r.status})`);
    }
    return data;
  }

  me() {
    return this.request('/gw/api/me');
  }

  api(workspace, path, body) {
    const ws = workspace || 'me';
    if (!WORKSPACE.test(ws)) throw new LcaWrenchError('Workspaces are "me" or "team-<id>" (see list_workspaces).');
    return this.request(`/w/${ws}/api/${path}`, body);
  }
}
