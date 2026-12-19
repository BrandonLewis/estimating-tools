import { test } from "node:test";
import assert from "node:assert/strict";
import { layoutOf, STALE } from "../core/packs/exchange/layout.js";
import { scan, readiness, readbackCommand } from "../core/packs/exchange/readback.js";
import { loadBook, fakeX } from "./helpers/book.js";

const book = loadBook();
const layout = layoutOf(JSON.parse(book.cells["exchange.stamp"]));
const fresh = { stale: null };
const file = (name, cloud = false) => ({ name, cloud });

test("scan: reads the exchange_stale property, null when unset", async () => {
  assert.deepEqual(await scan(fakeX(book), layout), { stale: null });
  const x = fakeX(book, { props: { ...book.props, [STALE]: "unverified patch" } });
  assert.deepEqual(await scan(x, layout), { stale: "unverified patch" });
});

test("readiness: saved and not stale is ready", () => {
  const rows = readiness(layout, { dirty: false, scan: fresh });
  assert.ok(rows.length > 0);
  assert.ok(rows.every((r) => r.ok && !r.advisory));
});

test("readiness: unsaved changes hold the command", () => {
  const rows = readiness(layout, { dirty: true, scan: fresh });
  const bad = rows.filter((r) => !r.ok && !r.advisory);
  assert.equal(bad.length, 1);
  assert.match(bad[0].sub, /Save the workbook first/);
});

test("readiness: a stale book holds the command", () => {
  const rows = readiness(layout, { dirty: false, scan: { stale: "patched without verifying" } });
  const bad = rows.filter((r) => !r.ok && !r.advisory);
  assert.equal(bad.length, 1);
  assert.match(bad[0].sub, /patched without verifying/);
  assert.match(bad[0].sub, /rebuild the book from BidSheet\.ai/);
});

test("readiness: an unknown dirty state is advisory, not blocking", () => {
  const rows = readiness(layout, { dirty: null, scan: fresh });
  assert.ok(rows.every((r) => r.ok || r.advisory));
  assert.ok(rows.some((r) => r.advisory));
});

test("readbackCommand: a saved local book gives est-estimate apply \"<name>\"", () => {
  const c = readbackCommand(layout, file("Job 1.xlsx"));
  assert.equal(c.command, 'est-estimate apply "Job 1.xlsx"');
  assert.match(c.note, /dry run/);
  assert.match(c.note, /--commit/);
  assert.match(c.note, /terminal in the workbook's folder/);
});

test("readbackCommand: another pack word still gets the same command", () => {
  assert.equal(readbackCommand({ ...layout, pack: "otherpack" }, file("Job.xlsx")).command, 'est-estimate apply "Job.xlsx"');
});

test("readbackCommand: unsaved and cloud books give no command", () => {
  for (const f of [file(""), file("Job.xlsx", true)]) {
    const c = readbackCommand(layout, f);
    assert.equal(c.command, null);
    assert.ok(c.why && c.note);
  }
});

test("readbackCommand: a name with unsafe characters gives no command", () => {
  for (const n of ['a"b.xlsx', "$(x).xlsx", "a`b.xlsx", "50%.xlsx", "../a.xlsx"]) {
    assert.equal(readbackCommand(layout, file(n)).command, null, n);
  }
});
