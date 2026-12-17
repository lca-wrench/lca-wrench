# LCA Wrench for Claude Desktop (MCP server)

An extension for Claude Desktop: Claude works in your projects on an LCA Wrench **server** (server mode, see
`../SERVER.md`). It searches processes and flows, shows processes with their contributions, calculates and compares
products, builds own models (processes, inputs, emissions) and takes changes back. It acts with your rights: in a
team project where you are a viewer it can only read and calculate.

The server does not need to be on the internet: the extension runs on your computer and talks to the server
directly, as your browser does (in the institution's network or over VPN).

## Install (users)

1. On the server's start page, section **Claude Desktop**: download the extension (`lca-wrench.mcpb`) and create an
   access token. The token is shown once; copy it.
2. Open the file with Claude Desktop (double click, or Settings → Extensions → drag it in) and install it.
3. In the extension's settings enter the **server address** (as in the browser, e.g. `https://lca.example.org`) and
   the **access token**. Plain `http://` is accepted only for addresses in a local network.
4. Ask Claude, e.g. «Which of my workspaces are there?» or «Compare 1 kg of primary and recycled aluminium with the
   default method and show what contributes most.»

**Server not reachable (`EHOSTUNREACH`) on a Mac:** macOS lets an app into the local network only after asking.
Allow Claude in System Settings → Privacy & Security → Local Network and restart Claude. Outside the network
(at home, travelling) the computer needs the VPN.

Revoke the token on the start page when you no longer need it; an administrator's password reset revokes all
tokens of the account.

**Data:** when Claude uses these tools, the data they return (process names, amounts, results) goes to Claude.
Check the licence of the background data before using it with Claude (ecoinvent's licence may not allow passing
its data on); BAFU data is published openly. Claude Desktop asks before it uses a tool, unless you allow the tool
for good.

## Tools

| Tool | Does |
|---|---|
| `list_workspaces` | private projects (`me`) and team projects (`team-<id>`) with your role |
| `get_project` | databases, default method, method families, setups, latest changes |
| `open_project` | open another private project |
| `list_methods` | impact methods, filtered by words |
| `search` | processes or elementary flows by name, location, database |
| `get_process` | a process with its exchanges and their contributions |
| `calculate` | score of an amount of a product, top processes and flows |
| `compare` | several products × several methods |
| `list_model_processes` | the processes of a model |
| `create_model`, `create_process` | a new own model, a new process in it |
| `add_input`, `update_input`, `delete_input` | exchanges of a process of an own model |
| `undo_last_change` | takes back the latest change of the project's journal |

## Develop

Node 20 or later (Claude Desktop brings its own Node to run the extension).

```bash
npm ci
npm test                 # without a server: a fake gateway
npm run pack             # builds extension/ (one bundled file, manifest, icon) and lca-wrench.mcpb
```

The tool list in the manifest is taken from the server itself at build time. To try the server without Claude
Desktop, run it with `LCA_WRENCH_URL` and `LCA_WRENCH_TOKEN` set and talk MCP on stdin/stdout, e.g. with
`npx @modelcontextprotocol/inspector node src/main.js`.

To offer the extension on the server's start page, put the built file at `data/downloads/lca-wrench.mcpb`.
