// Copy, manual selection and Download in a real browser engine (release 1.2.1).
// Drives headless Edge over the Chrome DevTools Protocol against a running app, redacts the
// first example on /demo and reads the real clipboard after each way of taking the text out:
//   1. manual selection of the Redacted pane (screen-reader labels must not come along);
//   2. manual selection of the Detected pane (must equal the input note);
//   3. Copy with the Clipboard API blocked, as in Hugging Face's iframe (textarea fallback);
//   4. Copy with both methods blocked (the plain-text fallback box);
//   5. Download .txt.
// It also checks that screen readers still get the labels and records a hash of the
// accessibility tree's names, to compare with the previous release.
//
// Usage: node scripts/copy_check.mjs <baseUrl> <out.json>
// Writes pass/fail results and counts only (no page text).
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [base, outFile] = process.argv.slice(2);
const EDGE = process.env.EDGE || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const PORT = 9335;
const downloads = mkdtempSync(join(tmpdir(), "copycheck-dl-"));
const edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "copycheck-"))}`, "--no-first-run", "--disable-extensions", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let target;
for (let i = 0; i < 50 && !target; i++) {
  try { target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page"); } catch { /* starting */ }
  if (!target) await sleep(200);
}
const browserWs = (await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json()).webSocketDebuggerUrl;
function connect(url) {
  const ws = new WebSocket(url);
  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (ev) => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
  const send = (method, params = {}) => new Promise((res) => { const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });
  return { ws, send, open: new Promise((r) => ws.addEventListener("open", r, { once: true })) };
}
const browser = connect(browserWs);
const page = connect(target.webSocketDebuggerUrl);
await Promise.all([browser.open, page.open]);
const send = page.send;
const evaluate = async (expression) => {
  const r = (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true, userGesture: true })).result;
  if (!r || r.exceptionDetails) throw new Error(r?.exceptionDetails?.exception?.description?.split("\n")[0] ?? "evaluate failed");
  return r.result?.value;
};
const origin = new URL(base).origin;
await browser.send("Browser.grantPermissions", { origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });
await browser.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: downloads });
await send("Page.enable");
await send("Accessibility.enable");
await send("Emulation.setFocusEmulationEnabled", { enabled: true }); // headless pages are never focused
await send("Page.navigate", { url: `${base}/?r=${Date.now()}#/demo` });
await sleep(1500);

const firstDiff = (a, b) => { let i = 0; while (i < a.length && a[i] === b[i]) i++; return { at: i, len_a: a.length, len_b: b.length, a: [...a.slice(Math.max(0, i - 2), i + 3)].map((c) => c.codePointAt(0)), b: [...b.slice(Math.max(0, i - 2), i + 3)].map((c) => c.codePointAt(0)) }; };
const results = {};
// Where two texts first differ (a few character codes) is kept only for a failed check.
const check = (name, ok, detail = {}) => {
  const { at, len_a, len_b, a, b, ...rest } = detail;
  results[name] = ok ? { ok: true, ...rest } : { ok: false, ...detail };
};
try {
  await evaluate(`(async()=>{const ex=document.querySelector(".examples button"); if(!ex) throw new Error("no example"); ex.click(); await new Promise(r=>setTimeout(r,300));[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Redact").click();for(let i=0;i<80&&!document.getElementById("redacted-h");i++) await new Promise(r=>setTimeout(r,250));if(!document.getElementById("redacted-h")) throw new Error("no result");})()`);
  // Helpers in the page: the real clipboard, and the text of a manual selection after copy.
  await evaluate(`window.__read = navigator.clipboard.readText.bind(navigator.clipboard);
    window.__write = navigator.clipboard.writeText.bind(navigator.clipboard);
    window.__copySelection = async (selector) => {
      await window.__write("<empty>");
      const r = document.createRange(); r.selectNodeContents(document.querySelector(selector));
      const s = getSelection(); s.removeAllRanges(); s.addRange(r);
      document.execCommand("copy"); s.removeAllRanges();
      return window.__read();
    }; true`);
  // The Windows clipboard stores line breaks as CRLF; compare the text, not the line endings.
  const lf = (t) => t.replace(/\r\n/g, "\n");
  const input = await evaluate(`document.querySelector("textarea[aria-label='Input text']").value`);
  const labels = await evaluate(`document.querySelectorAll(".output mark .sr-label").length`);
  const marks = await evaluate(`document.querySelectorAll(".output mark").length`);

  // Screen-reader output, before anything else changes the page: the labels must still be
  // announced (the Detected highlights are buttons named "[PATIENT, detected: ...]"), and
  // ax_labels_sha256 (the announced label names, in order) must equal the previous release's.
  const labelPattern = /\[(PATIENT|STAFF|DATE|PHONE|EMAIL|CNIC|ID|ADDRESS|HOSPITAL)(, (detected|removed|added))?: /;
  const { nodes } = await send("Accessibility.getFullAXTree").then((m) => m.result);
  const named = nodes.filter((n) => !n.ignored).map((n) => `${n.role?.value}|${n.name?.value ?? ""}`);
  const labelNames = named.filter((x) => labelPattern.test(x));
  const sha = createHash("sha256").update(labelNames.join("\n")).digest("hex");
  check("screen_reader_labels_present", labelNames.length >= marks / 2, { ax_label_nodes: labelNames.length, marks, ax_labels_sha256: sha });

  // 1-2. Manual selection.
  const redactedSel = lf(await evaluate(`window.__copySelection("pre[aria-labelledby='redacted-h']")`));
  const detectedSel = lf(await evaluate(`window.__copySelection("pre[aria-labelledby='detected-h']")`));
  check("manual_selection_redacted_has_no_sr_labels", redactedSel !== "<empty>" && !labelPattern.test(redactedSel) && !redactedSel.includes("]]"), { marks, labels });
  check("manual_selection_detected_equals_input", detectedSel.trim() === input.trim(), firstDiff(detectedSel, input));

  // 5. Download (the reference text for the Copy checks).
  await evaluate(`[...document.querySelectorAll("button")].find(b=>b.textContent.trim()===".txt").click(); true`);
  let file;
  for (let i = 0; i < 40 && !file; i++) { file = readdirSync(downloads).find((f) => f.endsWith(".txt")); if (!file) await sleep(250); }
  const downloaded = file ? readFileSync(join(downloads, file), "utf8") : "";
  check("download_is_clean", file && downloaded.length > 0 && !labelPattern.test(downloaded) && !downloaded.includes("]]"));
  check("manual_selection_redacted_equals_download", redactedSel.trim() === downloaded.trim(), firstDiff(redactedSel, downloaded));

  // 3. Clipboard API blocked (as in the Hugging Face iframe): the textarea fallback copies.
  await evaluate(`window.__write("<empty>").then(()=>{navigator.clipboard.writeText = () => Promise.reject(new DOMException("blocked", "NotAllowedError")); return true;})`);
  await evaluate(`[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Copy").click(); true`);
  await sleep(500);
  const copied = lf(await evaluate(`window.__read()`));
  const copiedMsg = await evaluate(`[...document.querySelectorAll("button")].some(b=>b.textContent.trim()==="Copied")`);
  check("copy_with_clipboard_api_blocked", copied === downloaded && copiedMsg, { copied_msg: copiedMsg, ...firstDiff(copied, downloaded) });

  // 4. Both blocked: the redacted text appears selected in a plain-text box.
  await sleep(2600); // the "Copied" message resets the button label
  await evaluate(`document.execCommand = () => false; [...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="Copy").click(); true`);
  await sleep(500);
  const box = await evaluate(`(()=>{const t=document.getElementById("copy-fallback-text"); return t && {value:t.value, focused:document.activeElement===t, selected:t.selectionStart===0&&t.selectionEnd===t.value.length, readOnly:t.readOnly};})()`);
  check("copy_both_blocked_shows_selected_plain_text", box && box.value === downloaded && box.focused && box.selected && box.readOnly);

} catch (e) {
  results.error = String(e.message ?? e);
}
page.ws.close();
browser.ws.close();
edge.kill();
writeFileSync(outFile, JSON.stringify(results, null, 1));
for (const [k, v] of Object.entries(results)) console.log(`${typeof v === "object" && v.ok ? "PASS" : "FAIL"} ${k}${typeof v === "string" ? ": " + v : ""}`);
process.exitCode = Object.values(results).every((v) => typeof v === "object" && v.ok) ? 0 : 1;
