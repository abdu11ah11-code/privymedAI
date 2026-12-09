// Post-deploy check of the public Space (release 1.2.2), in a fresh headless Edge profile:
// 1. Landing page: every image decodes, no Content Security Policy violation, the footer
//    shows the expected release. (1.1.0-1.2.1 passed a footer-only check while both
//    screenshots were blocked by CSP.)
// 2. Demo: redacts the synthetic fixture tests/fixtures/owner_test_note_2026-12-06.txt with
//    the in-browser model and checks what the Copy button copies: the first line is
//    "[HOSPITAL_1], [ADDRESS_1]", the email is one "[EMAIL_1]" (model v1.2), and there are no
//    screen-reader "[TYPE: " labels. It reads the real clipboard when headless Edge allows
//    it; otherwise it blocks both copy methods and reads the fallback box, which shows
//    exactly the text Copy would have copied.
//
// Usage: node scripts/space_check.mjs <spaceUrl> <expectedRelease>
// Prints image file names, sizes and pass/fail only (no note text).
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const [url, release] = process.argv.slice(2);
const NOTE = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "../../tests/fixtures/owner_test_note_2026-12-06.txt"), "utf8");
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const PORT = 9336;
const edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "spacecheck-"))}`, "--no-first-run", "--disable-extensions", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let target;
for (let i = 0; i < 50 && !target; i++) {
  try { target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page"); } catch { /* starting */ }
  if (!target) await sleep(200);
}
const violations = [];
function connect(wsUrl) {
  const ws = new WebSocket(wsUrl);
  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
    const text = m.params?.entry?.text ?? "";
    if (m.method === "Log.entryAdded" && /Content Security Policy/i.test(text)) violations.push(text.split("'")[0].trim());
  });
  const send = (method, params = {}) => new Promise((res) => { const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });
  return { ws, send, open: new Promise((r) => ws.addEventListener("open", r, { once: true })) };
}
const browser = connect((await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json()).webSocketDebuggerUrl);
const page = connect(target.webSocketDebuggerUrl);
await Promise.all([browser.open, page.open]);
const send = page.send;
const evaluate = async (expression) => {
  const r = (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true, userGesture: true })).result;
  if (!r || r.exceptionDetails) throw new Error(r?.exceptionDetails?.exception?.description?.split("\n")[0] ?? "evaluate failed");
  return r.result?.value;
};
const lines = [];
const report = (ok, what) => lines.push({ ok: Boolean(ok), what });

await send("Log.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send("Emulation.setFocusEmulationEnabled", { enabled: true }); // headless pages are never focused
const granted = await browser.send("Browser.grantPermissions", { origin: new URL(url).origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });

// 1. Landing page.
await send("Page.navigate", { url });
await sleep(6000);
const landing = await evaluate(`(async()=>{for(const i of document.images){i.loading="eager"; i.scrollIntoView();} await new Promise(r=>setTimeout(r,4000));
  return {images:[...document.images].map(i=>({file:i.currentSrc.split("/").pop(), ok:i.complete&&i.naturalWidth>0, w:i.naturalWidth, h:i.naturalHeight})),
    footer:(document.body.innerText.match(/PrivyMed \\d+\\.\\d+\\.\\d+ · detection model v[\\d.]+/)||[""])[0]}})()`);
for (const i of landing.images) report(i.ok, `image ${i.file} ${i.w}x${i.h}`);
if (!landing.images.length) report(false, "no images found");
report(landing.footer.startsWith(`PrivyMed ${release} `), `footer: ${landing.footer || "(not found)"}`);

// 2. Demo: redact the fixture, then take the text the Copy button gives.
let copied = null;
let how = "";
try {
  await send("Page.navigate", { url: `${url.replace(/\/$/, "")}/#/demo` });
  await sleep(3000);
  await evaluate(`(async()=>{const ta=document.querySelector("textarea[aria-label='Input text']"); if(!ta) throw new Error("no input box");
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value").set.call(ta, ${JSON.stringify(NOTE)});
    ta.dispatchEvent(new Event("input",{bubbles:true})); await new Promise(r=>setTimeout(r,300));
    [...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Redact").click();
    for(let i=0;i<480&&!document.getElementById("redacted-h");i++) await new Promise(r=>setTimeout(r,500)); // model download, once
    if(!document.getElementById("redacted-h")) throw new Error("no result after 4 minutes");})()`);
  const clickCopy = `[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Copy").click(); true`;
  if (!granted.error) {
    try {
      await evaluate(`navigator.clipboard.writeText("<empty>").then(()=>true)`);
      await evaluate(clickCopy);
      await sleep(800);
      const text = await evaluate(`navigator.clipboard.readText()`);
      if (text !== "<empty>") { copied = text; how = "clipboard"; }
    } catch { /* no clipboard access in this browser: use the fallback box */ }
  }
  if (copied === null) {
    await sleep(2600); // the "Copied" label resets
    await evaluate(`navigator.clipboard && (navigator.clipboard.writeText = () => Promise.reject(new DOMException("blocked","NotAllowedError"))); document.execCommand = () => false; ${clickCopy}`);
    await sleep(800);
    copied = await evaluate(`document.getElementById("copy-fallback-text")?.value ?? null`);
    how = "fallback box";
  }
} catch (e) {
  report(false, `demo: ${String(e.message ?? e)}`);
}
if (copied !== null) {
  const text = copied.replace(/\r\n/g, "\n"); // the Windows clipboard stores CRLF
  report(text.split("\n")[0] === "[HOSPITAL_1], [ADDRESS_1]", `copy (${how}): first line is "[HOSPITAL_1], [ADDRESS_1]"`);
  report(/^Email: \[EMAIL_1\]$/m.test(text), `copy (${how}): email line is "Email: [EMAIL_1]"`);
  report(!/\[(PATIENT|STAFF|DATE|PHONE|EMAIL|CNIC|ID|ADDRESS|HOSPITAL)(, [a-z]+)?:/.test(text) && !text.includes("]]"), `copy (${how}): no "[TYPE:" screen-reader labels`);
} else {
  report(false, "copy: no text obtained");
}
report(!violations.length, `CSP violations: ${violations.length}`);

page.ws.close();
browser.ws.close();
edge.kill();
for (const l of lines) console.log(`${l.ok ? "PASS" : "FAIL"} ${l.what}`);
process.exitCode = lines.every((l) => l.ok) ? 0 : 1;
