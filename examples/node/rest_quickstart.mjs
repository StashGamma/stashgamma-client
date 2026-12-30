// REST quickstart in Node 18+ (built-in fetch, no dependencies).
//   STASHGAMMA_API_KEY=sg_live_... node examples/node/rest_quickstart.mjs QQQ 2026-12-01 2026-12-28
// Against the local demo server:
//   python -m stashgamma demo-server --port 8787
//   STASHGAMMA_API_KEY=sg_demo_0000000000000000demo STASHGAMMA_BASE_URL=http://127.0.0.1:8787/api/dataapi/v1 node examples/node/rest_quickstart.mjs

const BASE = process.env.STASHGAMMA_BASE_URL ?? "https://www.stashgamma.com/api/dataapi/v1";
const KEY = process.env.STASHGAMMA_API_KEY;
if (!KEY) { console.error("Set STASHGAMMA_API_KEY (free key: Profile > Developer API)."); process.exit(2); }

const [symbol = "QQQ", from = "2026-12-01", to = "2026-12-28"] = process.argv.slice(2);

async function eod(sym, params, retries = 2) {
  const url = `${BASE}/eod/${encodeURIComponent(sym)}?${new URLSearchParams(params)}`;
  for (let attempt = 0; ; attempt++) {
    const res = await fetch(url, { headers: { "X-Api-Key": KEY } });   // header, never the URL
    if (res.status === 429 && attempt < retries) {
      const wait = Math.min(Number(res.headers.get("Retry-After") ?? 5), 30);
      console.error(`rate limited, retrying in ${wait}s`);
      await new Promise((r) => setTimeout(r, wait * 1000));
      continue;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}: ${(await res.json().catch(() => ({}))).error ?? res.statusText}`);
    return { body: await res.json(), left: res.headers.get("X-RateLimit-Remaining-Hour") };
  }
}

const { body, left } = await eod(symbol, { from, to });
console.log(`${body.symbol}: ${body.count} ${body.interval} bars, ${body.from} -> ${body.to}  (${left ?? "?"} requests left this hour)`);
for (const bar of body.bars.slice(0, 5)) console.log(" ", JSON.stringify(bar));
