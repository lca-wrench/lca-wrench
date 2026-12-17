// The tools Claude gets: the LCA Wrench API, in compact answers (no UI-only fields, numbers rounded).
import { z } from 'zod';
import { LcaWrenchError } from './client.js';

export const INSTRUCTIONS = `LCA Wrench: life cycle assessment (Brightway) on the user's LCA Wrench server.
Start with list_workspaces. "me" holds the user's private projects; "team-<id>" is a team project shared with
colleagues: changes there are seen by all its members at once, and viewers can only read and calculate.
Ids of processes and flows are strings; impact methods are arrays of strings (see list_methods). Without a method
the project's default method is used. Own models (writable databases) can be changed; background databases
(BAFU, ecoinvent) only read. Every change is in the project's journal; undo_last_change takes back the latest one.
Say which background database and method a result comes from.`;

const ws = z.string().regex(/^(me|team-\d+)$/).default('me')
  .describe('Workspace: "me" (private projects) or "team-<id>" (from list_workspaces)');
const id = z.string().regex(/^\d+$/).describe('Process or flow id (a string of digits, from search or get_process)');
const method = z.array(z.string()).min(1).max(12).optional()
  .describe('Impact method id as an array of strings (from list_methods); omitted: the project\'s default method');

const r4 = x => (typeof x === 'number' && Number.isFinite(x) ? Number(x.toPrecision(4)) : x);
const cut = (s, n) => (s && s.length > n ? `${s.slice(0, n)} …` : s);
const pick = (o, keys) => Object.fromEntries(keys.filter(k => o[k] !== undefined && o[k] !== null).map(k => [k, o[k]]));

const ok = data => ({ content: [{ type: 'text', text: JSON.stringify(data) }] });
const fail = e => ({ isError: true, content: [{ type: 'text', text: e instanceof LcaWrenchError ? e.message : `Error: ${e.message}` }] });

const READ = { readOnlyHint: true, openWorldHint: false };
const WRITE = { readOnlyHint: false, destructiveHint: false, openWorldHint: false };

export function registerTools(server, lw) {
  const states = new Map(); // workspace -> {at, state}: method units and the default method
  async function state(w, fresh = false) {
    const c = states.get(w);
    if (!fresh && c && Date.now() - c.at < 60_000) return c.state;
    const s = await lw.api(w, 'state');
    states.set(w, { at: Date.now(), state: s });
    return s;
  }
  const changed = w => states.delete(w);
  async function methodOf(w, m) {
    const s = await state(w);
    const mid = m || s.default_method;
    if (!mid) throw new LcaWrenchError('This project has no impact method yet; give one (list_methods).');
    const info = s.methods.find(x => JSON.stringify(x.id) === JSON.stringify(mid));
    return { id: mid, unit: info?.unit };
  }
  const tool = (name, config, fn) => server.registerTool(name, config, async args => {
    try {
      return ok(await fn(args));
    } catch (e) {
      return fail(e);
    }
  });

  tool('list_workspaces', {
    title: 'List workspaces',
    description: 'The user\'s workspaces on the LCA Wrench server: private projects ("me") and team projects with the user\'s role.',
    annotations: READ,
  }, async () => {
    const me = await lw.me();
    return {
      server: lw.origin, user: me.user.username,
      workspaces: [{ workspace: 'me', name: 'My projects (private)', role: 'owner' },
        ...me.teams.map(t => ({ workspace: `team-${t.id}`, name: t.name, project: t.project, role: t.role }))],
    };
  });

  tool('get_project', {
    title: 'Open project overview',
    description: 'The open project of a workspace: its databases (background and own models), the default method, method families, saved calculation setups and the latest changes.',
    inputSchema: { workspace: ws },
    annotations: READ,
  }, async ({ workspace }) => {
    const s = await state(workspace, true);
    const families = {};
    for (const m of s.methods) families[m.family] = (families[m.family] || 0) + 1;
    return {
      project: s.project,
      other_projects: workspace === 'me' ? s.projects.map(p => p.name).filter(n => n !== s.project) : undefined,
      databases: s.databases.map(d => ({ name: d.name, role: d.role, processes: d.count, writable: d.writable })),
      default_method: s.default_method,
      method_families: families,
      setups: s.setups,
      recent_changes: (s.journal || []).slice(0, 8).map(j => ({ change: j.label, time: j.time })),
      problems: s.model_errors?.length ? s.model_errors : undefined,
    };
  });

  tool('open_project', {
    title: 'Open another private project',
    description: 'Opens another of the user\'s private projects in the "me" workspace (get_project lists them). Team workspaces have one fixed project.',
    inputSchema: { name: z.string().min(1).max(100) },
    annotations: { ...WRITE, idempotentHint: true },
  }, async ({ name }) => {
    const s = await lw.api('me', 'project', { name });
    changed('me');
    return { project: s.project, databases: s.databases.map(d => d.name) };
  });

  tool('list_methods', {
    title: 'List impact methods',
    description: 'Impact assessment methods of the open project, optionally filtered by words in family or name (e.g. "climate", "EF 3.1", "UBP").',
    inputSchema: { workspace: ws, query: z.string().max(100).optional(), limit: z.number().int().min(1).max(300).default(60) },
    annotations: READ,
  }, async ({ workspace, query, limit }) => {
    const s = await state(workspace);
    const words = (query || '').toLowerCase().split(/\s+/).filter(Boolean);
    const found = s.methods.filter(m => words.every(w => `${m.id.join(' ')} ${m.topic || ''}`.toLowerCase().includes(w)));
    return { count: found.length, default_method: s.default_method, methods: found.slice(0, limit).map(m => ({ id: m.id, unit: m.unit, topic: m.topic })) };
  });

  tool('search', {
    title: 'Search processes or flows',
    description: 'Search processes (kind "process") or elementary flows (kind "flow") in the project\'s databases by name.',
    inputSchema: {
      workspace: ws, query: z.string().min(1).max(200),
      kind: z.enum(['process', 'flow']).default('process'),
      location: z.string().max(40).optional().describe('Location code, e.g. CH, RER, GLO'),
      database: z.string().max(200).optional(),
      limit: z.number().int().min(1).max(100).default(20),
    },
    annotations: READ,
  }, async ({ workspace, query, kind, location, database, limit }) => {
    const q = new URLSearchParams({ q: query, limit: String(limit), kind });
    if (location) q.set('loc', location);
    if (database) q.set('db', database);
    const rows = await lw.api(workspace, `search?${q}`);
    return rows.map(r => pick(r, ['id', 'name', 'location', 'unit', 'database', 'role', 'categories']));
  });

  tool('get_process', {
    title: 'Show a process',
    description: 'A process with its inputs and emissions (exchanges with amounts and their contribution to the score with the method), description and location.',
    inputSchema: { workspace: ws, id, method },
    annotations: READ,
  }, async ({ workspace, id: pid, method: m }) => {
    const mt = await methodOf(workspace, m);
    const a = await lw.api(workspace, 'activity', { id: pid, method: mt.id });
    const exch = list => (list || []).map(e => pick({ ...e, amount: r4(e.amount), contribution: r4(e.contribution) },
      ['exchange', 'id', 'name', 'location', 'unit', 'database', 'categories', 'amount', 'formula', 'contribution']));
    const out = {
      ...pick(a, ['id', 'name', 'product', 'location', 'unit', 'database', 'categories']),
      description: cut(a.comment, 800), method: mt.id, method_unit: mt.unit, score: r4(a.score), direct: r4(a.direct),
    };
    for (const k of ['technosphere', 'substitution', 'biosphere']) if (a[k]?.length) out[k] = exch(a[k]);
    return out;
  });

  tool('calculate', {
    title: 'Calculate impact',
    description: 'The LCA score of an amount of a product with one method, with the processes and elementary flows contributing most.',
    inputSchema: {
      workspace: ws, id, amount: z.number().positive().default(1), method,
      top: z.number().int().min(1).max(50).default(10).describe('How many contributing processes and flows'),
    },
    annotations: READ,
  }, async ({ workspace, id: pid, amount, method: m, top }) => {
    const mt = await methodOf(workspace, m);
    const c = await lw.api(workspace, 'calc', { id: pid, amount, method: mt.id });
    const rows = list => (list || []).slice(0, top).map(x => pick({ ...x, value: r4(x.value) }, ['id', 'name', 'location', 'categories', 'database', 'value']));
    return {
      product: pick(c, ['id', 'name', 'location', 'unit', 'database']), amount,
      method: mt.id, unit: mt.unit, score: r4(c.score),
      top_processes: rows(c.by_activity), rest_of_processes: r4(c.by_activity_rest),
      top_flows: rows(c.by_flow), rest_of_flows: r4(c.by_flow_rest),
    };
  });

  tool('compare', {
    title: 'Compare products',
    description: 'Scores of several products (each with an amount) for one or more methods, as a table.',
    inputSchema: {
      workspace: ws,
      items: z.array(z.object({ id, amount: z.number().positive().default(1) })).min(1).max(30),
      methods: z.array(z.array(z.string()).min(1).max(12)).min(1).max(20).optional().describe('Method ids; omitted: the default method'),
    },
    annotations: READ,
  }, async ({ workspace, items, methods }) => {
    const ms = methods || [(await methodOf(workspace)).id];
    const r = await lw.api(workspace, 'results', { fus: items, methods: ms });
    return {
      products: r.fus.map(f => pick(f, ['id', 'name', 'location', 'unit', 'database', 'amount'])),
      results: r.methods.map((m, i) => ({ method: m.id, unit: m.unit, scores: r.scores[i].map(r4) })),
    };
  });

  tool('list_model_processes', {
    title: 'List processes of a database',
    description: 'The processes of a database, mostly an own model (get_project lists the databases).',
    inputSchema: { workspace: ws, database: z.string().min(1).max(200) },
    annotations: READ,
  }, async ({ workspace, database }) => {
    const rows = await lw.api(workspace, `models/processes?${new URLSearchParams({ db: database })}`);
    return rows.map(r => pick(r, ['id', 'name', 'location', 'unit', 'product']));
  });

  tool('create_model', {
    title: 'Create a model',
    description: 'A new own model (an empty, writable database) in the open project.',
    inputSchema: { workspace: ws, name: z.string().min(1).max(120) },
    annotations: WRITE,
  }, async ({ workspace, name }) => {
    const s = await lw.api(workspace, 'models/db', { name });
    changed(workspace);
    return { created: name, models: s.databases.filter(d => d.writable).map(d => d.name) };
  });

  tool('create_process', {
    title: 'Create a process',
    description: 'A new process in an own model, producing one unit of its product. Add its inputs with add_input.',
    inputSchema: {
      workspace: ws, database: z.string().min(1).max(200).describe('An own model (writable database)'),
      name: z.string().min(1).max(200), unit: z.string().max(40).default('unit').describe('e.g. kg, kWh, unit, km, tkm, m3'),
      location: z.string().max(40).default('CH'), product: z.string().max(200).optional().describe('Product name, if not the process name'),
      comment: z.string().max(4000).optional(),
    },
    annotations: WRITE,
  }, async ({ workspace, database, name, unit, location, product, comment }) => {
    const r = await lw.api(workspace, 'models/process', { database, name, unit, location, product: product || null, comment: comment || '' });
    changed(workspace);
    return { id: r.id, name, database };
  });

  tool('add_input', {
    title: 'Add an input or emission',
    description: 'Adds an exchange to a process of an own model: a product from any database (technosphere), an elementary flow (biosphere, an emission or resource), or a substitution (avoided product).',
    inputSchema: {
      workspace: ws, process_id: id.describe('The process of the own model that receives the input'),
      input_id: id.describe('The product (process) or elementary flow to add'),
      amount: z.number().describe('Amount per unit of the process\'s product, in the input\'s unit'),
      kind: z.enum(['technosphere', 'biosphere', 'substitution']).optional().describe('Omitted: from the input\'s database'),
    },
    annotations: WRITE,
  }, async ({ workspace, process_id, input_id, amount, kind }) => {
    const r = await lw.api(workspace, 'models/exchange/add', { id: process_id, input: input_id, amount, kind: kind || null });
    return { exchange: r.exchange };
  });

  tool('update_input', {
    title: 'Change an amount',
    description: 'Changes the amount of an exchange of an own model (the exchange id from get_process).',
    inputSchema: { workspace: ws, exchange: z.string().regex(/^\d+$/), amount: z.number() },
    annotations: { ...WRITE, idempotentHint: true },
  }, async ({ workspace, exchange, amount }) => {
    await lw.api(workspace, 'models/exchange/update', { exchange, amount });
    return { exchange, amount };
  });

  tool('delete_input', {
    title: 'Remove an input or emission',
    description: 'Removes an exchange from a process of an own model (undo_last_change brings it back).',
    inputSchema: { workspace: ws, exchange: z.string().regex(/^\d+$/) },
    annotations: { readOnlyHint: false, destructiveHint: true, openWorldHint: false },
  }, async ({ workspace, exchange }) => {
    await lw.api(workspace, 'models/exchange/delete', { exchange });
    return { removed: exchange };
  });

  tool('undo_last_change', {
    title: 'Undo the last change',
    description: 'Takes back the latest change of the project\'s journal (in a team project: the latest change by anyone).',
    inputSchema: { workspace: ws },
    annotations: { readOnlyHint: false, destructiveHint: true, openWorldHint: false },
  }, async ({ workspace }) => {
    const r = await lw.api(workspace, 'models/undo', {});
    changed(workspace);
    return { undone: r.undone };
  });
}
