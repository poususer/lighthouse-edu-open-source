import { writeFile } from "node:fs/promises";
import openapiTS, { astToString, COMMENT_HEADER } from "openapi-typescript";

const root = new URL("../../", import.meta.url);
const source = new URL("docs/04-api-contract.yaml", root);
let resolve;
const ast = await openapiTS(source, {
  transform(_schema, { ctx }) {
    resolve ??= ctx.resolve;
  },
});

const paths = resolve("#/paths");
const tools = {
  openapi: resolve("#/openapi"),
  info: resolve("#/info"),
  servers: resolve("#/servers"),
  paths: {},
  components: { securitySchemes: { agentAuth: resolve("#/components/securitySchemes/agentAuth") } },
};

// Keep the tool specification self-contained, including recursive component references.
function includeReferences(node) {
  if (!node || typeof node !== "object") return;
  if (node.$ref) {
    const match = /^#\/components\/([^/]+)\/([^/]+)$/.exec(node.$ref);
    const target = resolve(node.$ref);
    if (!match || !target) throw new Error(`Unresolved tool reference: ${node.$ref}`);
    const [, group, key] = match;
    const entries = tools.components[group] ??= {};
    if (!(key in entries)) {
      entries[key] = target;
      includeReferences(target);
    }
  }
  for (const child of Object.values(node)) includeReferences(child);
}

const publicOperations = {};
const toolIds = new Set();
for (const [path, methods] of Object.entries(paths)) {
  for (const [method, op] of Object.entries(methods)) {
    if (!op.operationId) continue;
    if (path.startsWith("/api/v1/internal/ai/")) {
      (tools.paths[path] ??= {})[method] = op;
      includeReferences(op);
      toolIds.add(op.operationId);
    } else {
      publicOperations[op.operationId] = { method, path };
    }
  }
}
if (toolIds.size !== 29) throw new Error(`Expected 29 internal tools, found ${toolIds.size}`);

const client = `// Generated from docs/04-api-contract.yaml.
import axios, { type AxiosRequestConfig } from "axios";

export const endpoints = ${JSON.stringify(publicOperations, null, 2)} as const;

export const api = axios.create();

export function request<T = unknown>(
  operation: keyof typeof endpoints,
  options: AxiosRequestConfig & { path?: Record<string, string | number> } = {},
) {
  const { path, ...config } = options;
  const endpoint = endpoints[operation];
  const url = endpoint.path.replace(/\\{([^}]+)\\}/g, (_, key: string) => {
    if (path?.[key] == null) throw new Error("Missing path parameter: " + key);
    return encodeURIComponent(String(path[key]));
  });
  return api.request<T>({ ...config, method: endpoint.method, url });
}
`;
await writeFile(new URL("web/src/shared/api-types.ts", root), COMMENT_HEADER + astToString(ast));
await writeFile(new URL("web/src/shared/api-client.ts", root), client);
await writeFile(new URL("dify/tools.json", root), JSON.stringify(tools, null, 2) + "\n");
console.log(`Generated API types, public client and ${toolIds.size} Dify tools.`);
