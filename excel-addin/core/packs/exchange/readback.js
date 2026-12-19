/**
 * Read back for exchange-stamped books: the book is ready when it is saved and
 * no unverified patch has marked it stale, and the command is
 * `est-estimate apply`, which reads the book and dry-runs it in one step.
 * The old stray-row scan is dropped: the generic reader reports those itself.
 */
import { STALE } from "./layout.js";
import { SAFE_WORKBOOK } from "../fieldbook.js";

const NO_COMMAND = "Save the workbook to a folder on this computer first (a workbook on OneDrive or SharePoint must be synced), and use a file name without quotes, $, backticks or %. Or run est-estimate apply by hand.";
const NOTE = "This is a dry run: it reads the workbook and shows the plan without changing anything. Add --commit to apply it. Paste it into a terminal in the workbook's folder. An add-in can't run it for you.";

/** The stale marker an unverified patch set, or null. */
export async function scan(x) {
  const v = await x.readProperty(STALE);
  return { stale: v === null || v === undefined || v === "" ? null : String(v) };
}

export function readiness(layout, { dirty, scan: got }) {
  const stale = got?.stale ?? null;
  return [
    stale
      ? { ok: false, text: "The book was patched without verifying", sub: `${stale}. Every read refuses it; rebuild the book from BidSheet.ai.` }
      : { ok: true, text: "No unverified patch", sub: "" },
    dirty === false
      ? { ok: true, text: "No unsaved changes", sub: "" }
      : dirty === true
        ? { ok: false, text: "Unsaved changes", sub: "Save the workbook first, then check again." }
        : { ok: false, advisory: true, text: "Save the workbook first", sub: "Excel here cannot say whether it has unsaved changes." },
  ];
}

export function readbackCommand(layout, file) {
  const ok = file && !file.cloud && SAFE_WORKBOOK.test(file.name || "");
  return { command: ok ? `est-estimate apply "${file.name}"` : null, why: NO_COMMAND, note: NOTE };
}
