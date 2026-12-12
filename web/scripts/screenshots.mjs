// Full-page screenshots of the app for UI reviews (release 1.2.4): main pages at desktop,
// tablet and phone sizes, light and dark. Drives headless Edge over the Chrome DevTools Protocol.
//
// Usage: node scripts/screenshots.mjs <baseUrl> <passwordFile> <outDir>
//   Signs in as demo_owner (use a throwaway PRIVYMED_DB; see docs/WEB.md). Writes PNG files
//   named <page>-<size>-<scheme>.png. Prints file names only, never page text.
//   SIZES=desktop,mobile and SCHEMES=light limit the run.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [base, pwFile, outDir] = process.argv.slice(2);
if (!base || !pwFile || !outDir) {
  console.error("usage: node scripts/screenshots.mjs <baseUrl> <passwordFile> <outDir>");
  process.exit(2);
}
const password = readFileSync(pwFile, "utf8").trim();
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const PORT = 9336;
const ALL_SIZES = { desktop: [1440, 900], tablet: [834, 1112], mobile: [390, 844] };
const sizes = (process.env.SIZES || "desktop,tablet,mobile").split(",");
const schemes = (process.env.SCHEMES || "light,dark").split(",");
const MAX_HEIGHT = 4000;
// Loads the first example note and presses Redact, so the result panes are on screen.
const REDACT = `(async()=>{const ex=document.querySelector(".examples button"); if(ex) ex.click();
  await new Promise(r=>setTimeout(r,300));
  [...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Redact").click();
  for(let i=0;i<40&&!document.getElementById("detected-h");i++) await new Promise(r=>setTimeout(r,250));})()`;
const PAGES = [
  { name: "home", route: "/" },
  { name: "signin", route: "/signin" },
  { name: "overview", route: "/workspace", signedIn: true },
  { name: "process-result", route: "/workspace/process", signedIn: true, act: REDACT },
  { name: "activity", route: "/workspace/activity", signedIn: true },
  { name: "audit", route: "/workspace/audit", signedIn: true },
  { name: "users", route: "/workspace/users", signedIn: true },
  { name: "settings", route: "/workspace/settings", signedIn: true },
];

mkdirSync(outDir, { recursive: true });
const edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "shots-"))}`,
  "--no-first-run", "--disable-extensions", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let wsUrl;
for (let i = 0; i < 50 && !wsUrl; i++) {
  try { wsUrl = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page")?.webSocketDebuggerUrl; } catch { /* starting */ }
  if (!wsUrl) await sleep(200);
}
if (!wsUrl) { edge.kill(); throw new Error("Edge did not start"); }
const ws = new WebSocket(wsUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let seq = 0;
const pending = new Map();
ws.addEventListener("message", (ev) => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((res) => { const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.result?.value;
await send("Page.enable");

let count = 0;
async function shootAll(pages) {
  for (const scheme of schemes) {
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
    for (const size of sizes) {
      const [w, h] = ALL_SIZES[size];
      await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: size === "mobile" });
      for (const page of pages) {
        await send("Page.navigate", { url: `${base}/?r=${Date.now()}#${page.route}` });
        await sleep(1400);
        if (page.act) { await evaluate(page.act); await sleep(1000); }
        const height = await evaluate("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)");
        const clipH = Math.min(Math.max(height || h, h), MAX_HEIGHT);
        const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { x: 0, y: 0, width: w, height: clipH, scale: 1 } });
        const file = `${page.name}-${size}-${scheme}.png`;
        writeFileSync(join(outDir, file), Buffer.from(shot.result.data, "base64"));
        console.log(file);
        count++;
      }
    }
  }
}

// Public pages first, signed out; then sign in once for the workspace pages.
await shootAll(PAGES.filter((p) => !p.signedIn));
await send("Page.navigate", { url: `${base}/#/signin` });
await sleep(800);
const status = await evaluate(`fetch('/api/auth/login',{method:'POST',headers:{'content-type':'application/json'},
  body:JSON.stringify({username:'demo_owner',password:${JSON.stringify(password)}})}).then(r=>r.status)`);
if (status !== 200) { ws.close(); edge.kill(); throw new Error(`sign-in failed: HTTP ${status}`); }

await shootAll(PAGES.filter((p) => p.signedIn));
ws.close();
edge.kill();
console.log(`${count} screenshots in ${outDir}`);
