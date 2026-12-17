// Builds the Claude Desktop extension in extension/: the server as one file (no node_modules to ship), the
// manifest with the tool list taken from the server itself, and the icon. `npm run pack` then makes the .mcpb.
import { mkdirSync, copyFileSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { build } from 'esbuild';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { createServer, VERSION } from '../src/server.js';

const pkg = JSON.parse(readFileSync(new URL('../package.json', import.meta.url)));
if (pkg.version !== VERSION) throw new Error(`package.json ${pkg.version} and server.js ${VERSION} differ`);
const out = new URL('../extension/', import.meta.url);
rmSync(out, { recursive: true, force: true });
mkdirSync(new URL('server/', out), { recursive: true });

await build({
  entryPoints: [new URL('../src/main.js', import.meta.url).pathname], outfile: new URL('server/index.js', out).pathname,
  bundle: true, platform: 'node', format: 'esm', target: 'node20', legalComments: 'external',
  banner: { js: "import { createRequire } from 'module'; const require = createRequire(import.meta.url);" },
});

// the tools, as the server lists them (the token is never used here)
const [a, b] = InMemoryTransport.createLinkedPair();
await createServer({ origin: 'https://example.org' }).connect(a);
const client = new Client({ name: 'build', version: VERSION });
await client.connect(b);
const tools = (await client.listTools()).tools.map(t => ({ name: t.name, description: t.description }));
await client.close();

const manifest = {
  manifest_version: '0.3',
  name: 'lca-wrench',
  display_name: 'LCA Wrench',
  version: VERSION,
  description: 'Life cycle assessment in your LCA Wrench projects: search processes, build models, calculate and compare.',
  long_description: 'Connects Claude Desktop to an LCA Wrench server (the multi-user server of LCA Wrench, Brightway-based). '
    + 'Claude works in your private projects and in the team projects you belong to, with your rights there: viewers '
    + 'only read and calculate. You need the server address and an access token, which you create on the server\'s '
    + 'start page and can revoke there. Data from your projects goes to Claude when it uses these tools; mind the '
    + 'licences of the background data (e.g. ecoinvent) before using them with Claude.',
  author: { name: 'LCA Wrench', url: 'https://github.com/lca-wrench/lca-wrench' },
  repository: { type: 'git', url: 'https://github.com/lca-wrench/lca-wrench' },
  homepage: 'https://github.com/lca-wrench/lca-wrench',
  icon: 'icon.png',
  server: {
    type: 'node',
    entry_point: 'server/index.js',
    mcp_config: {
      command: 'node',
      args: ['${__dirname}/server/index.js'],
      env: {
        LCA_WRENCH_URL: '${user_config.server_url}',
        LCA_WRENCH_TOKEN: '${user_config.access_token}',
        LCA_WRENCH_LANG: '${user_config.language}',
      },
    },
  },
  tools,
  keywords: ['lca', 'life cycle assessment', 'brightway', 'sustainability', 'ecobalance'],
  license: 'MIT',
  compatibility: { platforms: ['darwin', 'win32', 'linux'], runtimes: { node: '>=20.0.0' } },
  user_config: {
    server_url: {
      type: 'string', title: 'Server address', required: true,
      description: 'The address of your LCA Wrench server, as in the browser, e.g. https://lca.example.org',
    },
    access_token: {
      type: 'string', title: 'Access token', required: true, sensitive: true,
      description: 'Created on the start page of the LCA Wrench server (section Claude Desktop). Starts with lcaw_.',
    },
    language: {
      type: 'string', title: 'Language of server messages', required: false, default: 'de',
      description: 'de or en',
    },
  },
};
writeFileSync(new URL('manifest.json', out), JSON.stringify(manifest, null, 2) + '\n');
copyFileSync(new URL('../assets/icon.png', import.meta.url), new URL('icon.png', out));
console.log(`extension/ built: ${tools.length} tools, version ${VERSION}`);
