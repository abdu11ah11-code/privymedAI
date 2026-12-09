// Copy text to the clipboard (release 1.2.1). The public demo runs inside Hugging Face's
// iframe, which blocks the async Clipboard API; the hidden-textarea + execCommand("copy")
// fallback still works there in most browsers. Returns false when both fail, so the caller
// can show the text for manual copying.

type Doc = Pick<Document, "createElement" | "execCommand" | "body" | "activeElement">;
type Nav = { clipboard?: Pick<Clipboard, "writeText"> };

export async function copyText(text: string, doc: Doc = document, nav: Nav = navigator): Promise<boolean> {
  try {
    if (nav.clipboard) {
      await nav.clipboard.writeText(text);
      return true;
    }
  } catch {
    // blocked (permissions policy, iframe, insecure context): try the fallback
  }
  const previous = doc.activeElement as HTMLElement | null;
  const area = doc.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.setAttribute("aria-hidden", "true");
  area.style.position = "fixed";
  area.style.top = "0";
  area.style.left = "0";
  area.style.opacity = "0";
  doc.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = doc.execCommand("copy");
  } catch {
    ok = false;
  } finally {
    area.remove();
    previous?.focus?.();
  }
  return ok;
}
