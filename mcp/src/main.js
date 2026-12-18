#!/usr/bin/env node
// MCP server (stdio) for Claude Desktop: the user's projects on an LCA Wrench server, with an access token.
// Settings come from the environment (the extension's settings in Claude Desktop):
//   LCA_WRENCH_URL    the server, e.g. https://lca.example.org
//   LCA_WRENCH_TOKEN  an access token (lcaw_…), created on the server's start page
//   LCA_WRENCH_LANG   de (default) or en: the language of the server's messages
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { LcaWrench } from './client.js';
import { createServer } from './server.js';

let lw;
try {
  lw = new LcaWrench({ url: process.env.LCA_WRENCH_URL, token: process.env.LCA_WRENCH_TOKEN, lang: process.env.LCA_WRENCH_LANG });
} catch (e) {
  console.error(`LCA Wrench: ${e.message}`); // Claude Desktop shows this in the extension's log
  process.exit(1);
}
await createServer(lw).connect(new StdioServerTransport());
