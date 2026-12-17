// Tests without a server: a fake fetch stands in for the LCA Wrench gateway.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { LcaWrench, LcaWrenchError, checkUrl } from '../src/client.js';
import { createServer } from '../src/server.js';

const TOKEN = 'lcaw_test-token';
const STATE = {
  project: 'P1', projects: [{ name: 'P1' }, { name: 'P2' }],
  databases: [{ name: 'bio', role: 'biosphere', count: 3, writable: false }, { name: 'M', role: 'model', count: 1, writable: true }],
  methods: [{ id: ['IPCC', 'GWP100'], family: 'IPCC', unit: 'kg CO2-eq', topic: 'climate' },
    { id: ['EF 3.1', 'acidification'], family: 'EF 3.1', unit: 'mol H+-eq', topic: 'acidification' }],
  default_method: ['IPCC', 'GWP100'], setups: [], journal: [{ label: 'x', time: 't' }], model_errors: [],
};

function fakeFetch(routes) {
  const calls = [];
  const f = async (url, init) => {
    const u = new URL(url);
    calls.push({ path: u.pathname + u.search, method: init.method, headers: init.headers, body: init.body && JSON.parse(init.body) });
    const h = routes[u.pathname];
    if (!h) return new Response(JSON.stringify({ detail: 'Not found.' }), { status: 404 });
    const [status, data] = typeof h === 'function' ? h(u, init) : [200, h];
    return new Response(JSON.stringify(data), { status });
  };
  f.calls = calls;
  return f;
}

async function connect(routes) {
  const fetchImpl = fakeFetch(routes);
  const lw = new LcaWrench({ url: 'https://lca.example.org', token: TOKEN, fetchImpl });
  const [a, b] = InMemoryTransport.createLinkedPair();
  await createServer(lw).connect(a);
  const client = new Client({ name: 'test', version: '0' });
  await client.connect(b);
  const call = async (name, args = {}) => {
    const r = await client.callTool({ name, arguments: args });
    return { error: !!r.isError, text: r.content[0].text, data: r.isError ? null : JSON.parse(r.content[0].text) };
  };
  return { client, call, calls: fetchImpl.calls };
}

test('the server address must be https, plain http only in a local network', () => {
  assert.equal(checkUrl('https://lca.ethz.ch/some/path'), 'https://lca.ethz.ch');
  assert.equal(checkUrl('http://192.168.178.240:8080'), 'http://192.168.178.240:8080');
  assert.equal(checkUrl('http://localhost:8090/'), 'http://localhost:8090');
  for (const bad of ['http://lca.ethz.ch', 'ftp://x', 'lca.ethz.ch', '', 'http://192.169.1.1']) {
    assert.throws(() => checkUrl(bad), LcaWrenchError, bad);
  }
  assert.throws(() => new LcaWrench({ url: 'https://x.org', token: 'abc' }), /access token/);
  assert.throws(() => new LcaWrench({ url: 'https://x.org', token: '' }), /\(empty\)/);
  assert.equal(new LcaWrench({ url: 'https://x.org', token: ` \n${TOKEN}\n` }).token, TOKEN); // pasted with spaces
});

test('the token goes in the Authorization header, the workspace in the path', async () => {
  const { call, calls } = await connect({
    '/gw/api/me': { user: { username: 'anna' }, teams: [{ id: 3, name: 'Gruppe', project: 'G', role: 'viewer' }] },
    '/w/team-3/api/state': STATE,
  });
  const ws = (await call('list_workspaces')).data;
  assert.deepEqual(ws.workspaces.map(w => [w.workspace, w.role]), [['me', 'owner'], ['team-3', 'viewer']]);
  const p = (await call('get_project', { workspace: 'team-3' })).data;
  assert.equal(p.project, 'P1');
  assert.equal(p.other_projects, undefined); // a team workspace has one project
  assert.deepEqual(p.method_families, { IPCC: 1, 'EF 3.1': 1 });
  for (const c of calls) {
    assert.equal(c.headers.Authorization, `Bearer ${TOKEN}`);
    assert.equal(c.headers['X-Lang'], 'de');
  }
  assert.deepEqual(calls.map(c => c.path), ['/gw/api/me', '/w/team-3/api/state']);
});

test('workspace names are checked before anything is sent', async () => {
  const { call, calls } = await connect({});
  const r = await call('search', { workspace: '../admin', query: 'x' });
  assert.ok(r.error);
  assert.equal(calls.length, 0);
});

test('calculate uses the default method and rounds', async () => {
  const { call, calls } = await connect({
    '/w/me/api/state': STATE,
    '/w/me/api/calc': {
      id: '7', name: 'Steel', location: 'CH', unit: 'kg', database: 'BAFU', score: 1.23456789,
      by_activity: [{ id: '8', name: 'Coal', location: 'PL', value: 0.987654 }, { id: '9', name: 'Gas', value: 0.1 }],
      by_activity_rest: 0.15, by_flow: [{ id: '1', name: 'CO2', categories: 'air', value: 1.2 }],
    },
  });
  const r = (await call('calculate', { id: '7', amount: 2, top: 1 })).data;
  assert.equal(r.score, 1.235);
  assert.equal(r.unit, 'kg CO2-eq');
  assert.deepEqual(r.method, ['IPCC', 'GWP100']);
  assert.equal(r.top_processes.length, 1);
  assert.equal(r.top_processes[0].value, 0.9877);
  assert.deepEqual(calls.at(-1).body, { id: '7', amount: 2, method: ['IPCC', 'GWP100'] });
});

test('compare returns one row of scores per method', async () => {
  const { call } = await connect({
    '/w/me/api/state': STATE,
    '/w/me/api/results': {
      fus: [{ id: '1', name: 'A', amount: 1 }, { id: '2', name: 'B', amount: 2 }],
      methods: [{ id: ['IPCC', 'GWP100'], unit: 'kg CO2-eq' }], scores: [[1.0, 2.000004]],
    },
  });
  const r = (await call('compare', { items: [{ id: '1' }, { id: '2', amount: 2 }] })).data;
  assert.deepEqual(r.results, [{ method: ['IPCC', 'GWP100'], unit: 'kg CO2-eq', scores: [1, 2] }]);
});

test('server errors reach Claude as tool errors with the server\'s message', async () => {
  const { call } = await connect({
    '/w/team-1/api/models/db': () => [403, { detail: 'Du kannst dieses Teamprojekt nur ansehen, nicht ändern.' }],
    '/gw/api/me': () => [401, { detail: 'Please log in.' }],
    '/w/me/api/models/exchange/add': () => [422, { detail: [{ loc: ['body', 'amount'], msg: 'Input should be a valid number' }] }],
  });
  const viewer = await call('create_model', { workspace: 'team-1', name: 'x' });
  assert.ok(viewer.error && viewer.text.includes('nur ansehen') && viewer.text.includes('403'));
  const revoked = await call('list_workspaces');
  assert.ok(revoked.error && revoked.text.includes('access token is not valid'));
  const invalid = await call('add_input', { process_id: '1', input_id: '2', amount: 1 });
  assert.ok(invalid.error && invalid.text.includes('amount: Input should be a valid number'));
});

test('a server that does not answer gives a clear message', async () => {
  const lw = new LcaWrench({ url: 'http://localhost:9', token: TOKEN, fetchImpl: async () => { throw new TypeError('fetch failed', { cause: { code: 'ECONNREFUSED' } }); } });
  await assert.rejects(lw.me(), /does not answer \(ECONNREFUSED\)/);
});

test('tools that change data say so in their annotations', async () => {
  const { client } = await connect({});
  const tools = Object.fromEntries((await client.listTools()).tools.map(t => [t.name, t.annotations]));
  for (const name of ['list_workspaces', 'get_project', 'list_methods', 'search', 'get_process', 'calculate', 'compare', 'list_model_processes']) {
    assert.equal(tools[name].readOnlyHint, true, name);
  }
  for (const name of ['delete_input', 'undo_last_change']) assert.equal(tools[name].destructiveHint, true, name);
  for (const name of ['create_model', 'create_process', 'add_input', 'update_input', 'open_project']) {
    assert.equal(tools[name].readOnlyHint, false, name);
  }
});
