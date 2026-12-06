// Accessibility and layout scan (redesign Phase 7): axe-core (WCAG 2.x A/AA) plus a
// horizontal-overflow check on every page, at three widths, in light and dark mode.
// Drives headless Edge over the Chrome DevTools Protocol against a running server.
//
// Usage: node scripts/a11y.mjs <baseUrl> <passwordFile|-> <out.json>
//   Signed-in pages need accounts demo_owner, demo_admin, demo_reviewer, demo_researcher,
//   demo_viewer sharing the password in <passwordFile> (use a throwaway PRIVYMED_DB).
// Writes rule ids, impacts, counts and CSS selectors only (no page text).
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [base, pwFile, outFile] = process.argv.slice(2);
const password = pwFile && pwFile !== "-" ? readFileSync(pwFile, "utf8").trim() : null;
const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const EDGE = process.env.EDGE || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const PORT = 9334;
const SIZES = { desktop: [1440, 900], tablet: [834, 1112], mobile: [390, 844] };
const SCHEMES = ["light", "dark"];
const PUBLIC = [
  "/", "/demo", "/demo?result", "/datasets", "/datasets/v1-dev", "/datasets/families/adm_form",
  "/security", "/docs", "/legal/privacy", "/legal/terms", "/legal/data-handling", "/signin",
  "/apply", "/apply/status", "/no-such-page",
];
const GROUPS = [
  { as: null, routes: PUBLIC },
  { as: "demo_owner", routes: ["/workspace", "/workspace/process", "/workspace/process?result", "/workspace/activity", "/workspace/datasets", "/workspace/reports", "/workspace/audit", "/workspace/users", "/workspace/settings", "/workspace/help",
    // plan 005; "?first" opens the first dataset listed (ids differ between databases)
    "/workspace/explore", "/workspace/explore?first", "/workspace/saved", "/workspace/requests", "/workspace/upload", "/workspace/files", "/workspace/files?tab=datasets"] },
  { as: "demo_admin", routes: ["/workspace"] },
  { as: "demo_reviewer", routes: ["/workspace"] },
  { as: "demo_researcher", routes: ["/workspace", "/workspace/explore?first", "/workspace/saved", "/workspace/requests"] },
  { as: "demo_viewer", routes: ["/workspace"] },
];

const edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "a11y-"))}`, "--no-first-run", "--disable-extensions", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let wsUrl;
for (let i = 0; i < 50 && !wsUrl; i++) {
  try { wsUrl = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page")?.webSocketDebuggerUrl; } catch { /* starting */ }
  if (!wsUrl) await sleep(200);
}
const ws = new WebSocket(wsUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let seq = 0;
const pending = new Map();
ws.addEventListener("message", (ev) => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((res) => { const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });
// Throws if the page script threw, so a failed scan can never count as a clean one.
const evaluate = async (expression) => {
  const r = (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result;
  if (!r || r.exceptionDetails) throw new Error(r?.exceptionDetails?.exception?.description?.split("\n")[0] ?? "evaluate failed");
  return r.result?.value;
};
await send("Page.enable");

async function signIn(username) {
  await send("Page.navigate", { url: `${base}/#/signin` });
  await sleep(800);
  const status = await evaluate(`fetch('/api/auth/logout',{method:'POST'}).catch(()=>0).then(()=>fetch('/api/auth/login',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({username:${JSON.stringify(username)},password:${JSON.stringify(password)}})})).then(r=>r.status)`);
  if (status !== 200) return `sign-in ${status}`;
  const me = await evaluate(`fetch('/api/me').then(r=>r.json())`);
  if (me?.user?.username !== username) return "not signed in after login";
  if (me.user.must_change_password) return "account must change its password first";
  return null;
}

const SCAN = `(async () => {
  const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] }, resultTypes: ["violations"] });
  const vw = document.documentElement.clientWidth;
  const wide = [...document.querySelectorAll("body *")].filter((e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.right > vw + 1; })
    .slice(0, 5).map((e) => e.tagName.toLowerCase() + (e.className && typeof e.className === "string" ? "." + e.className.trim().split(/\\s+/).join(".") : ""));
  return { overflow: document.documentElement.scrollWidth > vw + 1 ? wide : [],
    violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, targets: v.nodes.slice(0, 3).map((n) => n.target.join(" ")) })) };
})()`;

const results = [];
for (const group of GROUPS) {
  if (group.as) {
    if (!password) { results.push({ as: group.as, error: "skipped: no password file" }); continue; }
    const problem = await signIn(group.as);
    if (problem) { results.push({ as: group.as, error: problem }); continue; }
  }
  for (const route of group.routes) for (const [size, [w, h]] of Object.entries(SIZES)) for (const scheme of SCHEMES) {
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: size === "mobile" });
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
    await send("Page.navigate", { url: `${base}/?r=${Date.now()}#${route.replace(/\?(result|first)$/, "")}` });
    await sleep(1500);
    try {
      // A page that did not render (empty root, error screen) must not pass as clean.
      if (!(await evaluate(`!!document.querySelector("#root h1, #root h2")`))) throw new Error("page did not render a heading");
      if (route.endsWith("?result")) { // the review panes only exist after a redaction
        await evaluate(`(async()=>{const ex=document.querySelector(".examples button"); if(ex) ex.click(); await new Promise(r=>setTimeout(r,300));[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Redact").click();for(let i=0;i<40&&!document.getElementById("detected-h");i++) await new Promise(r=>setTimeout(r,250));})()`);
        if (!(await evaluate(`!!document.getElementById("detected-h")`))) throw new Error("no result after Redact");
      }
      if (route.endsWith("?first")) { // plan 005: a dataset detail page
        await evaluate(`(async()=>{const a=document.querySelector(".ds-row a"); if(!a) throw new Error("no dataset listed"); a.click(); for(let i=0;i<40&&!document.querySelector("[role=tablist]");i++) await new Promise(r=>setTimeout(r,250));})()`);
        if (!(await evaluate(`!!document.querySelector("[role=tablist]")`))) throw new Error("dataset detail did not open");
      }
      await evaluate(AXE);
      const res = await evaluate(SCAN);
      if (!res?.violations) throw new Error("axe returned no result");
      results.push({ as: group.as, route, size, scheme, ...res });
    } catch (e) {
      results.push({ as: group.as, route, size, scheme, error: String(e.message ?? e) });
    }
  }
}
ws.close();
edge.kill();
writeFileSync(outFile, JSON.stringify(results, null, 1));
const byRule = {};
for (const r of results) for (const v of r.violations ?? []) (byRule[`${v.id} (${v.impact})`] ??= new Set()).add(`${r.as ?? "public"} ${r.route}`);
const ok = results.filter((r) => !r.error);
console.log(`${ok.length} scans; ${results.length - ok.length} errors; overflow on ${ok.filter((r) => r.overflow.length).length}; violations on ${ok.filter((r) => r.violations.length).length}`);
for (const [rule, pages] of Object.entries(byRule)) console.log(`${rule}: ${pages.size} page(s), e.g. ${[...pages].slice(0, 3).join(", ")}`);
for (const r of results.filter((x) => x.error)) console.log(`ERROR ${r.as ?? "public"} ${r.route ?? ""} ${r.size ?? ""} ${r.scheme ?? ""}: ${r.error}`);
process.exitCode = results.length > ok.length ? 1 : 0;
