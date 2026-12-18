// The MCP server: its tools on an LcaWrench client (main.js starts it on stdio).
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { INSTRUCTIONS, registerTools } from './tools.js';

export const VERSION = '0.1.0';

export function createServer(lw) {
  const server = new McpServer({ name: 'lca-wrench', version: VERSION }, { instructions: INSTRUCTIONS });
  registerTools(server, lw);
  return server;
}
