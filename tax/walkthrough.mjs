// Drive the StashGamma Tax Center in a throwaway headless Chrome and save screenshots + exports.
// Node 22+ (global WebSocket and fetch), Chrome or Chromium installed, NO npm packages.
//
//   node tax/walkthrough.mjs                          # uploads tax/sample/tax-1099b-sample.csv to the live site
//   node tax/walkthrough.mjs --file my.csv            # your own file: it goes into the page in YOUR browser only
//   node tax/walkthrough.mjs --site http://localhost:3000 --out out-dir --chrome "C:/path/chrome.exe"
//
// What it proves: the page takes the file with an ordinary file input, processes it in the browser tab, and the
// downloads land in --out on your disk. The script never talks to StashGamma's API and never sends the file
// anywhere itself; the page's own copy says files are not uploaded. Watch the network tab to check that yourself.
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, existsSync, readdirSync, rmSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i > -1 ? process.argv[i + 1] : d; };
const SITE = arg("site", "https://www.stashgamma.com").replace(/\/$/, "");
const FILE = resolve(arg("file", join(here, "sample", "tax-1099b-sample.csv")));
const OUT = resolve(arg("out", join(here, "walkthrough-out")));
const CHROME = arg("chrome", [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
  "/usr/bin/google-chrome", "/usr/bin/chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
].find(existsSync));
if (!CHROME) { console.error("Chrome not found: pass --chrome <path>"); process.exit(2); }
if (!existsSync(FILE)) { console.error(`No such file: ${FILE}`); process.exit(2); }
mkdirSync(OUT, { recursive: true });

const profile = mkdtempSync(join(tmpdir(), "sg-walkthrough-"));
const chrome = spawn(CHROME, ["--remote-debugging-port=0", `--user-data-dir=${profile}`, "--headless=new",
  "--disable-gpu", "--no-first-run", "--window-size=1280,1000", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function connect() {
  // Port 0 = Chrome picks a free port and records it in DevToolsActivePort inside OUR temporary profile.
  for (let i = 0; i < 80; i++) {
    try {
      const port = readFileSync(join(profile, "DevToolsActivePort"), "utf8").split("\n")[0].trim();
      const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = pages.find((p) => p.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch { /* chrome still starting */ }
    await sleep(250);
  }
  throw new Error("Chrome did not start");
}

let ws, seq = 0;
const pending = new Map();
function send(method, params = {}) {
  return new Promise((res, rej) => { const id = ++seq; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
}
const evalJs = async (expr) => (await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true })).result.value;
const bodyHas = (re) => evalJs(`new RegExp(${JSON.stringify(re)}, "i").test(document.body.innerText)`);
async function waitFor(re, ms = 30000) { const t = Date.now(); while (Date.now() - t < ms) { if (await bodyHas(re)) return true; await sleep(300); } return false; }
// Scroll so the smallest element whose text is exactly `text` sits near the top of the viewport.
const scrollToText = (text, above = 0) => evalJs(`(() => { const t = ${JSON.stringify(text)};
  const hit = [...document.querySelectorAll("h1,h2,h3,h4,summary,div,span,p,button")].filter(e => (e.innerText || "").trim() === t).pop();
  if (!hit) return false; hit.scrollIntoView({ block: "start" }); window.scrollBy(0, -24 - ${above}); return true; })()`);
async function shot(name, full = false) {
  const opts = { format: "png" };
  if (full) {
    const h = await evalJs("Math.min(document.documentElement.scrollHeight, 4000)");
    Object.assign(opts, { captureBeyondViewport: true, clip: { x: 0, y: 0, width: 1280, height: h, scale: 1 } });
  }
  const { data } = await send("Page.captureScreenshot", opts);
  writeFileSync(join(OUT, name), Buffer.from(data, "base64"));
  console.log("  saved", name);
}

try {
  ws = new WebSocket(await connect());
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result); }
  });
  await send("Page.enable"); await send("DOM.enable"); await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send("Page.setDownloadBehavior", { behavior: "allow", downloadPath: OUT });

  console.log(`1. open ${SITE}/tax-1099b`);
  await send("Page.navigate", { url: `${SITE}/tax-1099b` });
  if (!(await waitFor("choose files"))) throw new Error("The upload box did not appear");
  await sleep(1500);
  await shot("01-landing.png");

  console.log(`2. choose the file: ${FILE}`);
  const { root } = await send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: 'input[type="file"]' });
  await send("DOM.setFileInputFiles", { files: [FILE], nodeId });
  if (!(await waitFor("Add this file", 30000))) throw new Error("The page did not offer 'Add this file' (file rejected?)");
  await sleep(1000);
  writeFileSync(join(OUT, "page-text-1-mapping.txt"), await evalJs("document.body.innerText"));
  await scrollToText("Check column mapping", 330);
  await sleep(500);
  await shot("02-check-column-mapping.png");

  console.log("3. click 'Add this file'");
  await evalJs(`[...document.querySelectorAll("button")].find(b => /add this file/i.test(b.innerText))?.click()`);
  await sleep(3000);
  writeFileSync(join(OUT, "page-text-2-combined.txt"), await evalJs("document.body.innerText"));
  await scrollToText("Imported forms");
  await sleep(500);
  await shot("03-imported-forms.png");
  await scrollToText("Schedule D summary");
  await sleep(500);
  await shot("04-schedule-d-summary.png");
  await shot("05-full-page.png", true);

  console.log("4. look for the export buttons");
  const labels = await evalJs(`[...document.querySelectorAll("button,a")].map(b => b.innerText.trim()).filter(t => /8949|txf|csv|schedule|download|export|save/i.test(t) && t.length < 80 && !/^\d+:\d+/.test(t))`);
  console.log("  export-like controls:", JSON.stringify([...new Set(labels)]));
  for (const re of [/8949.*csv|csv.*8949/i, /^\s*(download )?txf|txf file|export.*txf/i]) {
    const clicked = await evalJs(`(() => { const re = ${re}; const b = [...document.querySelectorAll("button,a")].find(x => re.test(x.innerText) && !/sample|tutorial|watch|free 1099/i.test(x.innerText)); if (b) { b.click(); return b.innerText.trim(); } return null; })()`);
    console.log(`  click ${re}:`, clicked ?? "(not found)");
    await sleep(2000);
  }
  for (const f of readdirSync(OUT)) if (f.endsWith(".crdownload")) rmSync(join(OUT, f), { force: true });  // Chrome's half-finished download stub
  console.log("files in", OUT, ":", readdirSync(OUT).join(", "));
} finally {
  try { ws?.close(); } catch { /* ignore */ }
  chrome.kill();
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true }); } catch { /* chrome may still hold a lock; the OS temp cleaner takes it */ }
}
