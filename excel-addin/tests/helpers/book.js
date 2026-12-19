// Test doubles built from a book fixture (tests/fixtures/*-book.json): the Facts detect sees and an X whose reads
// answer from the fixture's sheets. No Office.js.
import { readFileSync } from "node:fs";

/** The parsed fixture at tests/fixtures/<name>. */
export const loadBook = (name = "heavybook-book.json") =>
  JSON.parse(readFileSync(new URL(`../fixtures/${name}`, import.meta.url), "utf8"));

/** Facts from the fixture; `overrides` replaces props, cells or activeSheet whole. */
export function factsOf(fixture, overrides = {}) {
  return {
    props: overrides.props ?? { ...fixture.props },
    cells: overrides.cells ?? { ...fixture.cells },
    sheetNames: [...fixture.sheetNames],
    activeSheet: overrides.activeSheet ?? fixture.sheetNames[0],
  };
}

/** {last, truncated, columns} for one tab, or null without it. */
export function columnsOf(fixture, tab) {
  const s = fixture.sheets?.[tab];
  return s ? { last: s.last, truncated: !!s.truncated, columns: s.columns } : null;
}

function pick(fixture, tab, cols) {
  const s = columnsOf(fixture, tab);
  if (!s) return null;
  const columns = {};
  for (const c of cols) columns[c] = s.columns[c] ?? [];
  return { last: s.last, truncated: s.truncated, columns };
}

/** The reads of X (core/adapter.js) that the exchange adapter uses, answered from the fixture. */
export function fakeX(fixture, { dirty = false, url = "https://example.test/book.xlsx", props } = {}) {
  const x = {
    active: { sheet: fixture.sheetNames[0], row: 1 },
    readColumns: async (sheet, cols) => pick(fixture, sheet, cols),
    readActiveColumns: async (cols) => ({ sheet: x.active.sheet, row: x.active.row, ...pick(fixture, x.active.sheet, cols) }),
    readProperty: async (name) => (props ?? fixture.props)[name] ?? null,
    readDirty: async () => dirty,
    documentUrl: () => url,
    current: () => true,
  };
  return x;
}
