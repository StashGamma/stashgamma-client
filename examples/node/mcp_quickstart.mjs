// MCP in Node 18+: raw JSON-RPC over HTTP (the endpoint is stateless; no SDK needed).
//   node examples/node/mcp_quickstart.mjs                      # keyless: handshake + tool menu on the LIVE server
//   STASHGAMMA_API_KEY=sg_live_... node examples/node/mcp_quickstart.mjs QQQ   # also calls get_eod_data
// Local demo: STASHGAMMA_MCP_URL=http://127.0.0.1:8787/api/dataapi/mcp STASHGAMMA_API_KEY=sg_demo_0000000000000000demo node ...

const URL_ = process.env.STASHGAMMA_MCP_URL ?? "https://www.stashgamma.com/api/dataapi/mcp";
const KEY = process.env.STASHGAMMA_API_KEY;
let id = 0;

async function rpc(method, params = {}) {
  const res = await fetch(URL_, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream", ...(KEY ? { "X-Api-Key": KEY } : {}) },
    body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method, params }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const msg = await res.json();
  if (msg.error) throw new Error(`${msg.error.message} (${msg.error.code})`);
  return msg.result;
}

const init = await rpc("initialize", { protocolVersion: "2025-03-26", capabilities: {}, clientInfo: { name: "node-demo", version: "0.1.0" } });
console.log(`server: ${init.serverInfo.name} ${init.serverInfo.version}`);

const { tools } = await rpc("tools/list");
for (const t of tools) console.log(`  ${t.annotations?.readOnlyHint ? "read-only " : "WRITES    "} ${t.name}`);

const symbol = process.argv[2];
if (symbol && KEY) {
  const readOnly = tools.find((t) => t.name === "get_eod_data")?.annotations?.readOnlyHint === true;   // never call a tool you have not checked
  if (!readOnly) throw new Error("get_eod_data is not marked read-only; refusing");
  const out = await rpc("tools/call", { name: "get_eod_data", arguments: { symbol, interval: "weekly" } });
  if (out.isError) throw new Error(out.content[0].text);
  const data = JSON.parse(out.content[0].text);
  console.log(`\nget_eod_data ${data.symbol}: ${data.count} ${data.interval} bars, last close ${data.bars.at(-1).close}`);
}
