# estimating-plugin roadmap

**Canonical as of 2026-12-24, main `c2dc7a94` (v0.1.107 released 2026-12-22; 0.1.108 open, with contract 1.10 on main).** This file is the one
place that records what is built and what remains for the estimating platform: the `estimating_tools`
and `bimforge` packages, the `estimating-core` and `calc-bim` plugins, the Estimate Navigator add-in,
and the OpenWorker, OpenCode and public-repository ports. Specs and plans under `docs/superpowers/`
describe intent; they stay in the private monorepo and the public export omits them, so this file
states what each plan decides rather than linking it. This file records status.

**Destination:** an estimator at a firm other than the founder's installs the plugin, signs in to
BidSheet.ai, and takes a bid from plan sheets to a priced, reviewed estimate and back into BidSheet.ai
without the founder's help, in whatever surface they choose to work in.

**How this was built:** a survey on 2026-10-28 of every open issue (28), every open pull request (2),
every local branch and worktree, the 2026-08-01 BIM integration roadmap (phases 0 to 6, all shipped),
the deferred and out-of-scope sections of the last ten design specs, and the plugin-facing items of
BidManager epic #1486 and the roadmap `docs/ROADMAP.md` there. Revised 2026-10-29 after the owner's
ruling on D1, and 2026-11-04 after the quote sync (#416), the first exchange step (#425) and the
BIMForge 0.1.96 and 0.1.97 releases, which were made in the public repository (D7). Refreshed 2026-11-22 after contracts 1.1 to 1.5 (#479, #482, #494, #499, #502, #507), the markup refusal (#504), the platform plugin publishing (#486) and the MCP URL fix (#487); 2026-12-06 after contracts 1.6 (#515) and 1.7 (#525), the timed non-labor lines (#520), the move ops (#521) and bond (#522); 2026-12-13 after contract 1.8 (#535), bimforge 0.1.138 (#527) with its `ids` extra (#529, #531), the apply's conflict rows (#528), the fieldbook refusals (#533) and the SessionStart race (#534); 2026-12-24 after the Navigator's exchange adapter (#538), the schedule page (#540, #543), local setup (#542, #546), bimforge 0.1.144 (#548), the public CI's pillow ignore (#550) and contract 1.10 (#553).

Sizes: **S** < 1 day · **M** 1–3 days · **L** 1–2 weeks · **XL** more.

Phase order is a recommendation for discussion, not a ruling.

---

## Order of work

The single list to pick the next task from. Phases below hold the detail; this section only orders it.
Update it in the same PR that finishes or adds an item.

**Now** (in flight or blocking a release; refreshed 2026-12-24)

1. #551, bimforge 0.1.145 into 0.1.108 (upright members' Height; `OuterSurfaceArea` paid as SF or SY).
2. A scheduled bimforge bump: one bot PR whenever PyPI's bimforge passes the floor, with the takeoff quantities of the shipped examples diffed against the previous bimforge's.
3. 2.2, the online setup record. BidSheet.ai shipped #2012 (`SetupRecord`) and #2013 (`OrganizationProfile`) to production (master `920c1561`); a short design addendum (online record versus local, and how they sync) goes to the owner first.
4. 1.10, the Navigator store listing. D5 is unblocked now that 1.6 is done (#538); when to submit is the owner's decision.
5. Small fixes, any time: #541 (fieldbook in the Navigator: a new task is left out of its item's summary and total until read-back), #539 (the markup-by-cost-type refusal names no pack), #476 (crew variance on the Crews sheet), #463 (public docstrings cite private issue numbers).
6. Gated on BidSheet.ai: the schedule page's extras, one small PR as each field ships (BidManager #1986 to #1990 open; #1995, `wbs` on schedule activities, shipped); 1.12 (b) whole-crew create and delete (BidManager #1735) and (c) a quantity conflict's key (BidManager #1734).
7. **Web estimate first (D11, 2026-11-11).** BidSheet.ai must price an estimate end to end on the web; that work is tracked in BidManager's roadmap. The test is the owner's next bid: prepared on the web, leaving only to hand off a workbook and to import the changes that come back. The workbook exchange engine is in maintenance until then.

**Next** (in this order)

1. Contract follow-ups as BidManager ships them (maintenance under D11: the document, goldens and reader carry new keys and ops; no new pack features).
2. Phase 1 engine step 6, fieldbook on the contract (1.11): **paused (D11)** after deliveries 1 and 2 of 5; do not start delivery 3.
3. The open BidManager change-set ops (1.4): #1734 quantity conflict key, #1735 crew create and delete, #1736 crew-priced labor line. Tracked by the BidManager lead.

**Done** (the earlier Now and Next lists, kept as history)

*Now, 2026-11 to 2026-12:*

1. ~~Move bimforge upstream (D7): BIMForge PR #4 (the contour work), bimforge 0.1.98 on PyPI, and the plugin taking it from PyPI.~~ **Done 2026-11-03: BIMForge #4, bimforge 0.1.98, #433.**
2. ~~Merge #430 (the #425 review fixes) and #429 (false pin-override notice, #427).~~ **Done: #430, #429.**
3. ~~Cut v0.1.96 (D8): carries the quote sync (#416, #422, #429, #432), the exchange step 1 (#425, #430) and the `bimforge>=0.1.99` dependency.~~ **Done: #434.** ~~The next release (0.1.97) carries exchange step 2 (#437, #440) and the Phase 0 fixes; the bundled wheels were rebuilt in place at 0.1.96 since, so the release must bump the version.~~ **Done: #449** (also carries exchange step 3, #444 and #446, and #436).
4. ~~Move the open `bimforge` issues to BIMForge's tracker (D3), and port the catalog tests there (BIMForge #5).~~ **Done 2026-11-07:** the catalog tests and their scripts in BIMForge #16; nine issues moved to BIMForge #17 to #25, and four unlabelled ones (#309, #310, #144, #145) to #26 to #29 (each original closed with a link). #281 stays here: it is calc-bim's, not bimforge's.
5. ~~Model exchange (4.12 to 4.14): the takeoff contract as IDS, the draft family dictionary and the IFC2X3 refusal.~~ **Done 2026-11-11: BIMForge #48.** Detail and next steps are in BIMForge's `ROADMAP.md`.
6. **Web estimate first (D11, 2026-11-11), carried into Now above.** BidSheet.ai must price an estimate end to end on the web; that work is tracked in BidManager's roadmap. The test is the owner's next bid: prepared on the web, leaving only to hand off a workbook and to import the changes that come back. The workbook exchange engine is in maintenance until then.

*Next, 2026-11 to 2026-12:*

1. ~~Phase 0 field defects: 0.1 cached values (#370), 0.2 apply-takeoff merge (#376), 0.5 (#407), 0.6 modelling routes at briefing (#304).~~ **Done: #370 via #443, #445 and #448 (built-in cached values; the Excel pass is opt-in); #376 via #441; #407 closed; #304 via #447.** The takeoff workbook's cached values are upstream as BIMForge #11. The bimforge defects 0.3 and 0.4 are BIMForge's (D7), tracked there as BIMForge #24 and #17.
2. Phase 1 engine: 1.3 steps 4 and 5 done (template fill, with HeavyBook's Cost Report as the first template pack; then the surfaces: the generic CLI verbs, one apply-estimate-workbook skill, `heavycivil` retired, #439 closed; the implementation plans are private design docs, not in the public export). Step 6, fieldbook on the contract (1.11), is paused: deliveries 1 (identity and declaration) and 2 (build from the read model, #469) of 5 done. **Paused 2026-11-11 (D11) after delivery 2 (amended 2026-11-13: delivery 2 was already built and lands as #474); do not start delivery 3.**
3. ~~1.1 the contract document, written as 1.3 lands so the two cannot disagree.~~ **Done: #465** (`docs/estimate-exchange-contract.md`, contract 1.0, verified against BidManager master `dfa841ea`; goldens and BidSheet.ai's plans in `docs/estimate-exchange-contract/`; BidManager #1737 (the golden-plan test), #1744 (fixes #1743) and #1742 (the regenerated plans), all merged first). Gaps filed: #458-#460 (fixed by #461), #463; BidSheet.ai #1733-#1736.
4. BidManager ops for 1.4: ~~#1676 request_id~~ (BidManager #1712), ~~#1680 contract_version~~, ~~#1681 sort_order~~, ~~#1682 move ops~~, ~~#1704 member ids~~, ~~#1701 equipment over time~~, ~~#1733 plan ref~~ (all closed; the contract document follows each: 1.1 #479, contract_version sent with the apply #482, 1.2 #494, 1.3 #499); #1699 markup and bond partly (BidSheet.ai #1794, contract 1.4 #502; the packs refuse a lines-mode estimate, #504, and price bond, #500 via #522); item 2, per-item unbalance, is contract 1.7 (BidManager #1859; done here in #525). Open in BidManager: #1734 quantity conflict key, #1735 crew create and delete, #1736 crew-priced labor line. Tracked by the BidManager lead.
5. **Estimate Navigator (ruled to continue 2026-11-12, D11):** ~~1.5 PR 3, the HeavyBook adapter and tree panes~~ **done: #538**, ~~then 1.6~~ **done: #538**, then 1.10 (the store listing; live in Now). The old PR 3 plan (2026-10-26) was superseded by `docs/superpowers/plans/2026-12-13-navigator-exchange-adapter.md`, which built one declaration-driven `exchange` adapter that serves HeavyBook and any pack whose stamp carries a `navigator` section.
6. Contract follow-ups as BidManager ships them (maintenance under D11: the document, goldens and reader carry new keys and ops; no new pack features): ~~1.6~~ **done: #515** (#508; BidManager #1810: shift schedule, work rules, `crew.update`, equipment following a crew member; the reader sends none of the new ops yet). ~~1.7~~ **done: #525** (#517; BidManager #1859: per-item `unbalance_amount`, added to each bid after markup and before bond; both books price it read-only, since the field sits outside `item_v` and a stale book could overwrite it unseen; sending it from a book needs its own staleness check). ~~1.8~~ **done: #535** (BidManager #1948: opt-in estimate packages on the read and four package ops; the reader sends none, and editing packages from a book would be a pack feature, held by D11). ~~1.9~~ **done: #543, #545** (BidManager #1985, #1992, #1993: the schedule read and its four ops; the schedule page writes them). ~~1.10~~ **done: #553** (#552; BidManager #1938: `markup_line.update` and `estimate.update`'s `bond_percentage`; the books keep markup lines read-only and send neither). Pack fixes that make the books price as the server does: ~~#498 (non-labor over time)~~ **done: #520**; ~~#495 (send the move ops)~~ **done: #521** (its `cut-resource` plan arrived from BidManager #1944 with #528); ~~#500 bond~~ **done: #522**; markup lines still refused. Fieldbook refuses what its Bid Form has no row for, until 1.11 prices it: a typed bid price (#522) and a flat markup or indirect cost (#532, #533). 1.12 (HeavyBook read-back, from BidManager 5.29): ~~map each apply conflict to its book row~~ **done: #528**; whole-crew create and delete when BidManager #1735 ships.

**Later**

- Small fixes, any time: ~~#503 (the wheel tests build into a shared `build/`: a stray folder defeats their guard, and parallel workers collide)~~ **closed 2026-12-14**; #463 and #476 **moved to Now**; ~~#322 (fixtures carry real project identity)~~ **closed: D6, #547**.

- **Paused (D11):** 1.7 quotes in the contract, after 1.11 (fieldbook on the contract, engine step 6 in Next, itself paused), which retires the fieldbook sidecar sync from #416.
- Plugin layering and the public demo (6.6, 6.7), after the web can price an estimate.
- ~~Phase 2 onboarding; it gates the destination sentence and D2.~~ **The local part shipped in 0.1.107 (#542, #546); 2.2 is in Now.**
- Phases 3 to 6 in their listed order, bimforge rows after D7 says where they are built.

## Where we are

| Area | State | Notes |
|---|---|---|
| Project intake and briefing | Built | `est-intake`, `intake-project`, `project-briefing`. The briefing records each structure's modelling route: a bimforge family, federated, or bespoke (0.6). |
| Plan-sheet measurement | Built | `est-bim calibrate/vectors/measure/contours`, geometric plus vision-hinted calibration, contour-to-terrain. Clip-path bug 0.4. |
| Sheet production | Built | Control, layout and structure sheets as DXF, PDF, KML. |
| BIM spine | Built, exactness partial | DXF to IFC to takeoff, KMZ, 4D staging, cost-loaded schedule, estimate-model round trip. The plugin bundles bimforge 0.1.144 (from v0.1.107), released from BIMForge (D7); BIMForge 0.1.96 added shared alignments, placement, station and offset in the IFC, barrier runs on a project line, developed elevations and true arcs, and 0.1.97 section DXF with hatching and Blender sliders. Square-ended sweeps are exact; skewed ends and lofts are still meshes (4.5, 4.6). |
| Standard-plan families | 14 built | Bridge, barriers (842, 732SW, handrail), box culverts, wingwalls, headwalls, approach slab, retaining walls, pipe supports. B11 barriers (4.1) and sheet piles (4.4) are not. |
| Estimate scaffold, historicals, templates | Built | Phases 4 and 5 of the BIM roadmap. BidManager's as-of rate query (#1018) shipped; repricing on it is unscheduled (3.6). |
| Estimate exchange contract | Specified; interface built | BidManager exposes the estimate read model (`get_estimate_workbook`, row fingerprints) and an all-or-nothing change set (`apply_estimate_workbook_changes`, dry run, 409 conflicts) over MCP and REST. Specs merged (#415, #418). Step 1 merged (#425): the pack interface, the REST client and HeavyBook as a code pack; review fixes merged (#430). Step 2 (follow-ups, declaration, generic reader) planned 2026-11-04: the declaration and the generic stamp shipped (step 2a, PR A); the generic reader reads HeavyBook from its declaration (step 2b, PR B). Published as docs/estimate-exchange-contract.md, contract 1.0 (1.1); contract_version in the payload is BidManager #1680; the declarative engine is 1.3. Step 3 shipped: patch is the engine's, and est-estimate refresh brings server changes into a book in place. Step 4 done: template fill; HeavyBook is a template pack (`heavybook` 2, built from its `template.xlsx`). Step 5 done: the generic CLI verbs (`build` tells a spec from a payload) and one apply-estimate-workbook skill; #439 closed. The document is at contract 1.10, pinned to BidManager master: 1.1 positions (#479), 1.2 member ids in the plan (#494), 1.3 move ops (#499; the reader sends them since #521), 1.4 markup mode, markup lines and bond, read-only (#502), 1.5 `crew.fork` (#507), 1.6 shift schedule, work rules and `crew.update` (#515), 1.7 per-item unbalance, read-only in both books (#525), 1.8 estimate packages, an opt-in read and four package ops (#535), 1.9 the schedule, an opt-in read and four schedule ops (#543, #545), 1.10 markup line rates and the bond (#553; the books keep both read-only); the apply sends the book's `contract_version` (#482). |
| Reference packs: fieldbook, HeavyBook | Built | Fieldbook: `est-estimate build`, sub-spreads, work packages and the carried-vendor choice in the spec and the book. HeavyBook (renamed from HeavyCivil in #425; the `heavycivil` alias and import shim retired in step 5): render (0.1.95), read-back (0.1.96), and the generic reader, patch and refresh (0.1.97); two builds from one payload differ only in the export timestamp. Both are reference packs of the contract, not products (D1). Cached-value bug 0.1 fixed (#443, #445, #448). |
| Quote space | Built, both directions (unreleased) | Solicit, coverage, capture, compare, apply, directory sync; quote intake from a watched folder (0.1.95). Fieldbook quote push and pull against BidSheet.ai's carried quote, and the assembly generator (#416, fixes #422, #429): first live push on a bid 2026-11-01. This sidecar sync is the interim path until 1.7 puts quotes in the contract. |
| Estimate Navigator add-in | Pack adapters and exchange adapter built | Reads a stamped workbook, panes and checks. Pack adapters (#411) and HeavyBook insert templates (#412) merged; the `exchange` adapter (#538) reads HeavyBook and any stamped pack from its declaration, which closes 1.5 PR 3 and 1.6. No store listing yet (1.10): D5 is unblocked now that 1.6 is done, and when to submit is the owner's decision. |
| Live pages (claude.ai) | Review Desk and schedule page shipped | The Review Desk (`review-estimate-live`) shipped: review and save unit prices and quantity overrides as the viewer. The schedule page (`schedule-live`, #540) reads an estimate's schedule through BidSheet.ai's workbook contract 1.9, draws the CPM Gantt, edits durations, start pins and links, reviews the change as a dry run with the new finish and saves it atomically as the viewer, copies the changes, and downloads Excel and PDF; it shipped in 0.1.106 (#543). Next: the schedule extras, one small PR as each BidSheet.ai field ships. |
| Plugin runtime and distribution | Built | Platform plugins publish to `estimating-plugins` (#486). MCP server URLs match the servers' OAuth `resource`, no trailing slash (#487). One manifest, per-client configs, managed-settings templates, SessionStart hooks, bundled wheels, OpenWorker and OpenCode ports. The runtime installs `bimforge[bim,draw,ids]` and records each wheel's base extras, so a new extra reaches an existing runtime (#529); OpenWorker installs the same extras (#531); the two plugins' hooks write the runtime's files through per-writer temp files (#534). Codex and Gemini adapters for `calc-bim` are not (6.1). |
| Public repositories | Built | Every merge to `main` opens or updates one export PR on `estimating-tools`, and it is merged on every release (#22 on 2026-12-13, #23 on 2026-12-19, #24 on 2026-12-23; #25 is open for contract 1.10); the daily Marketplace sync check (0.1.101) flags a lag over 24 hours. Its Release workflow (PyPI `estimating_tools` and the public GitHub release) ran for v0.1.107 on 2026-12-23: PyPI is current at 0.1.107. The public CI ignores pillow's CVE-2026-137940 until pillow ships a fix (#549, #550). `BIMForge` is upstream: bimforge is developed, tracked and released there, and the plugin bundles its released wheel (D7, D3, 6.3). |
| Onboarding | Local part released (0.1.107) | `est-setup` and the `setup` skill (2.1, local part), and first-run guidance across the skills (2.3), #542 via #546. The online record (2.2) is next: BidSheet.ai shipped its `SetupRecord` (#2012) and `OrganizationProfile` (#2013) to production, and #2011 seeded the standard cost-code systems. |

## Decisions

| ID | Decision | Ruling, or options and recommendation |
|---|---|---|
| D1 | What the product is | **Decided 2026-10-29.** The product is the exchange contract between an estimating surface and BidSheet.ai: the read model, the change set, the conflict rules and the binding convention that lets any layout be read back. Fieldbook and HeavyCivil are reference packs, kept as examples and as the proof that the contract is complete. A user builds the workbook they want, or no workbook at all (a desktop app over REST), and the data still agree. Packs have two layers: a Python interface (an entry point, the way `bimforge.style_packs` works) that any surface implements, and a declarative binding engine that is the default implementation, so most workbook packs need no code. **Rulings 2026-10-31** (specs PR #415): HeavyBook is the reference pack and conformance oracle; fieldbook conforms from day one behind its own design spec (1.11). The binding convention is derived structure, stored identity, position wins. The apply is idempotent on a client `request_id` (BidManager #1676). The CLI carries the read model and the change set over REST as the user; the agent orchestrates and never relays a payload. No hooks: a pack declaration is pure data. The book is a living document: patch in place after every push and refresh, never regenerate. The estimate spec YAML is an authoring input consumed once; no export. **Amended 2026-11-11 by D11:** the contract and the round trip stay; building more workbook surface stops. |
| D2 | Where development happens | The public `CONTRIBUTING.md` says development moves to `estimating-tools` once the private layer is a plain package installed on top. When: before or after onboarding (Phase 2) ships. **Recommendation:** after Phase 2. Its local part shipped in 0.1.107 (#542, #546), so only 2.2 remains. The fixture provenance gate (D6, 6.4) is cleared. |
| D3 | Home for bimforge issues | **Decided 2026-11-07, following D7: bimforge issues live in BIMForge.** The nine open `bimforge` issues here moved to BIMForge #17 to #25, and four related unlabelled ones to #26 to #29; public copies drop bid and site names, which stay on the closed originals. File new bimforge issues there; the `bimforge` label here is for plugin-side work that touches it. |
| D4 | Python floor | **Decided 2026-11-06.** The floor is 3.11 (0.1.98, bimforge 0.1.108): 3.10 reaches end of life in October 2026 and current dependency fixes (pillow 13, scipy 1.16) need 3.11+. CI runs 3.11 and 3.13; the runtime picks 3.11 to 3.14. The 0.5 segfault was a test bug (#423), not the interpreter. |
| D5 | Navigator store listing | The 2026-10-18 design decided to submit the generic build to Microsoft AppSource at v1 with a sample workbook, an empty state and store pages. Submit now with fieldbook only, or after the adapters read any pack. **Recommendation:** after 1.6, so the first listing reads both reference packs. 1.6 is done (#538), so D5 is unblocked; the decision is the owner's. |
| D7 | Where bimforge is developed | **Decided 2026-11-04: BIMForge is upstream (option b).** Opened 2026-11-04. The export script assumes this repository is upstream and BIMForge a copy, but BIMForge 0.1.96 and 0.1.97 were built and released there, while #400, #402 and #404 were built here. A normal export would have erased the BIMForge work. Options: (a) this repository stays upstream and BIMForge takes no direct commits; (b) BIMForge becomes upstream, this repository bundles its released wheel, `packages/bimforge` and the export script retire, and the release gate stops requiring bimforge's version to equal the plugin's. **Recommendation:** (b). It is the end state the export script's own docstring names, and it is how the work is already happening. |
| D8 | Next version number | Follows D7. The plugin's contour work goes upstream (BIMForge PR #4) and ships as bimforge 0.1.98 on PyPI, since a PyPI version cannot be re-uploaded with other contents. The plugin then drops `packages/bimforge`, depends on `bimforge>=0.1.98`, bundles that released wheel, and its release gate stops checking bimforge's version (all done 2026-11-03: BIMForge #4, bimforge 0.1.98, #433). **Recommendation:** the next plugin tag is v0.1.96, carrying the quote sync, exchange step 1 and the bimforge dependency change. |
| D9 | IFC schema | **Decided 2026-11-11.** IFC4X3 is the target and IFC4 the fallback; Revit does not open IFC4X3, so Revit exchanges on IFC4. IFC2X3 is not supported: bimforge refuses it by name (4.14). `docs/ifc-takeoff-contract.md` said IFC2X3 opens; it never read a classified IFC2X3 element. |
| D10 | buildingSMART Data Dictionary (bSDD) | **Decided 2026-11-11.** The family vocabulary is one dictionary file in bSDD's import format, kept in BIMForge, so bimforge, Revit and Tekla name the same thing the same way (4.13). Publishing to the bSDD service, calling its API and stamping bSDD URIs on classifications are deferred: Caltrans bid items and the org's cost codes are not in bSDD and nothing downstream reads a URI. Reopen when an owner requires it or third-party models arrive classified against bSDD (4.19). |
| D11 | Web estimate first; the workbook engine in maintenance | **Decided 2026-11-11. Amends D1.** Workbook work has outrun the web: BidSheet.ai cannot yet price an estimate end to end, so the owner's bids are still prepared in a house workbook. The priority is the web estimate (BidManager's roadmap). The exchange engine already does the job it is needed for: export a prepared bid to a house workbook, and import the changes made there to balance the bid. It is therefore in maintenance: fixes only, no new packs, no new template or binding features. 1.11 stops after delivery 2 (amended 2026-11-13: it was already built, #474), and 1.7 and the fieldbook goldens of 1.8 wait with it. The plugin's direction is three layers on bimforge: connectors (one entry per platform), platform adapters (a canonical model in, that platform's operations out, and the reverse for imports), and platform-neutral tools; the BidSheet.ai planners become the first adapter (6.6). Pricing logic stays in the platform, never in tools or adapters. At most one second adapter, to prove the seam (6.8). **Ruled 2026-11-12:** the Navigator rows (1.5 PR 3, 1.6, 1.10) continue, and so do the remaining 1.4 change-set ops in BidManager. The pause covers 1.11 and what waits on it. |
| D6 | Fixture provenance | **Decided 2026-12-19: kept as they are.** #322: the three `sample_bridge_*` estimate-spec fixtures derive from a publicly advertised county bridge project (a local-agency bridge on Caltrans' inventory), whose bid items and quantities are public record. The October scrub (#322's rename and the de-org scan's bid, site and people classes) already removed the project's name and the `B`-prefixed bid number; the item numbers keep a `2217-` prefix, accepted as is. The fixtures stay, and the local-only test is skipped unless its variable is set. No longer a gate on D2. |

---

## Phase 0 — Field defects

Bugs found on live bids or in CI. Each is independent and small; do them first.

| ID | Item | Where | Size |
|---|---|---|---|
| 0.1 | **Done #443, #445, #448: `estimating_tools.xlcalc` caches values after the fieldbook build, the HeavyBook build and every HeavyBook patch; the Excel pass (#443) is opt-in (`--recalc excel`); the takeoff workbook is BIMForge #11.** ~~#370 Every openpyxl workbook stores formulas without cached values, so Excel Protected View, Google Sheets preview and `data_only` readers show 0. Round-trip through a calculating engine on build, or write cached values. Covers fieldbook, takeoff and HeavyCivil books.~~ | `estimating_tools/estimate_spec`, `heavycivil` | M |
| 0.2 | ~~#376 `apply-takeoff` run per structure model overwrites an item shared by two models instead of merging rows for the same `(schedule, item_number)`.~~ **Done #441.** | `estimating_tools/takeoff` | S |
| 0.3 | BIMForge #24 (was #314) `culvert_headwall`: the headwall panel ignores its batter, and the flared wingwall stem is not mitred to it. The wrong-face batter (part A) was fixed in #324. | `bimforge/author/families/culvert_headwall.py` | M |
| 0.4 | BIMForge #17 (was #399) `est-bim contours` returns geometry outside the page's clip path, which renders invisible; honour the active clip during extraction. | `bimforge/bim/plansheet` | S |
| 0.5 | ~~#407 Intermittent IfcOpenShell segfault in `assign_process` on the Python 3.10 CI job.~~ **Done #423** (tests used entities from a freed model); #407 closed. A run of green 3.10 jobs also settles D4. | `bimforge/bim/tests` | S |
| 0.7 | ~~#427 `packages push` prints a false "overrides BidSheet.ai's pin" notice when the spec re-affirms the pin and the same plan revises that quote.~~ **Done #429.** | `estimating_tools/estimate_spec/bm_sync` | S |
| 0.8 | ~~#428 The sidecar's `plugs_removed` goes stale after a `push-assemblies` re-push and carries no component name.~~ **Done #432.** | `estimating_tools/estimate_spec/bm_sync` | S |
| 0.9 | ~~#421 `push --apply` recorded null package ids for packages BidSheet.ai already had.~~ **Done #422.** | `estimating_tools/estimate_spec/bm_sync` | S |
| 0.6 | ~~#304 Structure-modelling families are invisible at intake and briefing; `build-structure` lists 8 of 14.~~ **Done:** the family table and its guard test (f07abed3); `structures.yaml` takes `family` and `route` (`family`, `federated`, `bespoke`), `est-intake briefing` names unrouted structures and families outside the registry, and intake hands off to `build-structure`. A search path for consumer-repo families in `available()` is BIMForge #12; the `bridge-standard` gaps are BIMForge #13. | `plugins/*/skills`, `estimating_tools/intake` | S |

## Phase 1 — The estimate exchange contract

The contract exists in BidManager and is exercised by two packs; this phase makes it the product (D1).
When the phase is done, a third surface that is not a workbook at all should need nothing beyond 1.1
and BidSheet.ai credentials. The in-flight Navigator work (#411, #412) is the first exercise of the
pack interface and continues unchanged. Closes sub-project 4 of BidManager epic #1486 on the way.

Specs: `2026-10-18-estimate-workbook-read-apply-design.md` (BidManager), `2026-10-24-heavycivil-workbook-readback-design.md`,
`2026-10-26-heavycivil-navigator-design.md`, `2026-10-19-bidmanager-selection-sync-design.md`. The contract document and the
pack interface have their specs: `2026-10-29-estimate-exchange-contract-design.md` (1.1) and
`2026-10-29-exchange-packs-binding-engine-design.md` (1.2, 1.3), PR #415, revised 2026-10-31 with the D1 rulings.

| ID | Item | Where | Size |
|---|---|---|---|
| 1.1 | **Done #465.** ~~Publish the contract as a versioned document, the way `docs/ifc-takeoff-contract.md` publishes the IFC one: the read model and its fingerprints, every change-set op with its preconditions, dry run and conflict rules, the binding convention (hidden kind / id / `v` cells, block markers, `tpl.*` prototype rows), and what a pack must provide. Compact copy in the skills; exported to the public repo.~~ | `docs/estimate-exchange-contract.md`, `plugins/estimating-core/skills` | M |
| 1.2 | **Step 1 done #425, review fixes #430; follow-ups #424 and #426 done in PR A of the step 2 plan.** The pack interface, as a Python entry point: detect a book, build a book from the read model, read a book into a change set, name its insert templates. Fieldbook and HeavyBook become the two registered packs; the Navigator and the CLIs discover packs through it and never name one. Includes the REST client (`login`, `fetch`, `apply` with `request_id`) that carries the bytes, and the rename of `heavycivil` to `heavybook`. | `estimating_tools/exchange` (new), `heavycivil`, `estimate_spec` | M |
| 1.3 | **Step 5 done: the surfaces (generic CLI verbs, apply-estimate-workbook; #439 closed).** Step 4 shipped the template fill (HeavyBook a template pack). Step 6 (fieldbook on the contract, 1.11) next. Plan `2026-11-04-exchange-step2-declaration-reader.md`: step 2a (declaration schema and loader, HeavyBook's generated declaration, the generic stamp, contract tables) in PR A; step 2b (the generic reader on the declaration, the chain formulas, `heavybook/readback` deleted) in PR B. The declarative binding engine: a YAML pack declares sheets, blocks, columns and their kinds and fields, and the engine implements 1.2 from it. Port HeavyBook read-back onto the engine first, since it is the complete case; fieldbook second (1.11). No hooks: the declaration is pure data, and what it cannot say is a schema change. Includes the XML-level patch writer (ids and `v` written back after a push, refresh with collision reporting) so a book is never regenerated. | `estimating_tools/exchange` | XL |
| 1.4 | **Mostly done in BidManager (2026-11-22): #1676, #1680, #1681, #1682, #1701, #1704 and #1733 closed, each followed in the contract document (1.1 to 1.3); #1734, #1735 and #1736 open.** Close the contract's holes on the BidManager side, each as a change-set op with a dry run: create and delete estimate-local crews (#1735; elements, sections, bid totals and crew assignment have ops); activities pasted in from another book; `request_id` idempotency (#1676, filed); `contract_version` in the payload; `sort_order` on `step.add` (`activity.create` and `resource.create` already take one); a move op for steps and resources. Tracked in BidManager; each op lands in 1.1 the day it ships. | BidManager, `docs/estimate-exchange-contract.md` | L |
| 1.5 | Finish the in-flight Navigator PRs as the first exercise of the interface: ~~PR 1 Python (`_templates`, `hc.tpl.*`, `navigator` CLI, reader changes, insert golden)~~ **done #412**; ~~PR 2 pack adapters in the add-in~~ **done #411**; ~~PR 3 the HeavyBook adapter and tree-capable panes~~ **done: #538** (superseded plan: `docs/superpowers/plans/2026-12-13-navigator-exchange-adapter.md`). | `estimating_tools/heavybook`, `excel-addin` | L |
| 1.6 | Navigator adapters read the pack's declaration (1.3) for detection, panes, checks and insert templates, so a user-built pack appears in the add-in without JavaScript. **Done: #538** (the `exchange` adapter detects the `exchange.stamp` and lays out Items, Checks, Insert and Read back from the declaration). | `excel-addin` | L |
| 1.7 | **Paused (D11): waits on 1.11.** Quotes and work packages in the same contract: the read model carries work packages, quotes and the carried selection; the change set carries the pick, so the choice can be made on either surface. Replaces the standalone selection-sync design and, for fieldbook, the sidecar sync of #416. BidManager's carried quote (#1556, PR #1635) and allocations following revisions (#1539) both shipped 2026-10-31. | `estimating_tools/exchange`, `quotes`, BidManager | L |
| 1.8 | **Started with 1.1:** the plugin's goldens (`docs/estimate-exchange-contract/`, `tests/test_exchange_contract_goldens.py`) and BidManager's golden-plan test (BidManager #1737, plans regenerated in #1742); wiring both into CI and fieldbook's goldens (after 1.11) remain. **Waits on BidManager:** a lines-mode golden fixture with plans for `markup_line.update` and `estimate.update`'s `bond_percentage` (contract 1.10); the golden read model marks up by one percentage and has no markup line, so no scenario can write either yet. Contract tests on both sides: golden change sets per pack checked here, and BidManager's contract test dry-running the same goldens against `apply_estimate_workbook_changes` (the former Navigator PR 4). Both repos fail CI when the contract drifts. | `tests/`, BidManager | M |
| 1.9 | **Done #375 (2026-11-24): apply-takeoff writes the pay unit fields, a lump sum is one, an unmeasured item keeps its bid quantity.** ~~#375 Fieldbook measured takeoff gets a Unit selector per line so SF, LF, LBS, TON and EA items total in their pay unit.~~ Reference-pack maintenance. | `estimating_tools/estimate_spec` (format pack) | S |
| 1.10 | Navigator store listing: sample workbook rebuilt by a test, empty state, privacy, support and terms pages, platform declaration. Waits on D5. | `excel-addin`, anvilrockroad.com | M |
| 1.11 | **Paused 2026-11-11 (D11) after delivery 2 (amended 2026-11-13); do not start delivery 3.** **Deliveries 1 and 2 of 5 done: identity and declaration** (hidden id, `v`, rate link and time unit; `RATE` tags; the exchange stamp; `pack.yaml` read by the generic reader; tasks by slot)**; build from the read model** (`est-estimate build --pack fieldbook`, #469). Delivery 3, which sends, waits on BidManager #1701. Crews are copies, never links (ruling 2026-11-09, BidManager #1611): a picked crew expands into a task's crew rows, from the read model's crew copies or from `crews.yaml` with library crew ids. Spec merged #418. Fieldbook on the contract: a design spec that gives tasks identity (a stored id and `v` beside fieldbook's self-healing chain tags) and maps fieldbook's shapes (tasks priced as crew-days from typed rates, lines, notes, unbalance, measured takeoff) onto the read model, deciding what stays local. Prerequisite of the engine's last delivery step; retires fieldbook `read-back` and `bm-sync`. #417 (estimator-added cost codes and trades) folds in. | `docs/superpowers/specs`, `estimating_tools/estimate_spec` | L |
| 1.12 | *From BidManager roadmap 5.29 (#1486); moved here by the owner 2026-11-25.* **Mostly built in exchange steps 2 to 5 (1.3).** HeavyBook read-back that adds, deletes and reports conflicts. Built: the generic reader (`exchange/reader/classify.py`, `reader/ops.py`) turns a new or copied activity, step, resource or crew-member row, and a resource pasted from another book, into a create; a baseline row missing from the book becomes a delete, except the rows it refuses (a structure activity, which the takeoff deletes; a line a subcontractor allocation posted; an activity left with no steps; a kind the declaration leaves `not_shown`). Crew rosters round-trip as `crew.update_members`. Every op on an existing row carries its `v`: BidSheet.ai answers a moved row with a 409 and applies nothing, and the estimator refreshes (`est-estimate refresh`) and reads again. Remaining: ~~(a) `est-estimate apply` names no book row for a conflict~~ **done in #528**: each 409 conflict's `op_index` is looked up in the change set's rows, as the 400 path does, and the test uses BidSheet.ai's real 409 body; (b) whole-crew create and delete wait on BidManager #1735, which also decides whether items can be created or deleted; (c) a conflicting element quantity names no key (BidManager #1734). Element quantities, sections and bid totals are never added or deleted. Maintenance under D11. | `estimating_tools/exchange/reader`, `exchange/cli.py` | S |

## Phase 2 — Onboarding

The destination sentence fails today at the second step. Spec: `2026-10-17-setup-onboarding-design.md` (draft for user review).

| ID | Item | Where | Size |
|---|---|---|---|
| 2.1 | One setup interview: sign-in, org profile, pack choice, imports (cost codes, rates, assemblies, directory, historicals), each recorded as done, skipped or deferred, with `status` reporting deferred steps until they are done. **Local part released in 0.1.107 (#542, #546):** `est-setup` (`status` and the verbs that create, choose and record), the `/estimating-core:setup` skill, the default profile location (recorded, else the only one under `~/.estimating/profiles/`) and `ProfileSelectionError`. | `estimating_tools/profiles`, new `setup` skill | L |
| 2.2 | Online-only mode: the same record kept server-side for a user with no project folder. **Unblocked: BidSheet.ai shipped #2011, #2012 and #2013 to production (master `920c1561`); a design addendum comes first.** Filed 2026-12-19: BidManager #2012 (`SetupRecord` with `get_`/`update_setup_record`) and #2013 (`OrganizationProfile` with `revision` and `get_`/`update_organization_profile`), each mergeable alone. #2011 seeds the standard cost-code systems in production (owner's approval) and adds `code_count`, `level_max` and a standards filter: `list_cost_code_systems` already marks standards `is_system: true`, and the setup skill offers them as soon as any exist. | `estimating_tools/profiles` | M |
| 2.3 | First-run guidance in the plugin: when no profile or pack exists, every estimate skill points at setup instead of failing. **Released in 0.1.107 (#542, #546):** the skills, the estimator agent, `estimating-reference`, the README and a SessionStart hint. | `plugins/estimating-core/skills` | S |

## Phase 3 — Model, estimate and quotes, both directions

Costs flow workbook to IFC and BidManager to IFC. Nothing writes a model-derived cost schedule back, and nothing carries the estimate's cost blocks. Two quote-side items that are not contract work sit here too.

| ID | Item | Where | Size |
|---|---|---|---|
| 3.1 | #205 Extract `derive_costs` into a `costload` helper and add the model to BidManager cost-schedule direction as a thin skill over it. | `estimating_tools/schedule/costload` | M |
| 3.2 | #282 Produce a `CanonicalAssemblyLoad` from an estimate spec's `cost_details`, and carry the blocks through `estimate_spec/sync`. | `estimating_tools/assemblies`, `estimate_spec` | M |
| 3.3 | #206 Contract-versus-estimate reconciliation: a deterministic diff tool (matched, in contract only, in estimate only, margin, effective-markup flags) wrapped in a skill that pulls the estimate live. Thresholds are parameters. | `estimating_tools` | M |
| 3.4 | #153 Survey leftovers: rail runs as a takeoff measure along an edge, several structures in one model sharing an alignment, SOV reconciliation, KML bounds, two-datum handling. Split into issues as each is scheduled. | `bimforge`, `estimating_tools/takeoff` | L |
| 3.5 | Follow BidManager's Structure / Element / Assembly reconciliation (#1486). When that spec lands, `model-elements`, takeoff push and the IFC estimate model adapt to the new owner. | `estimating_tools/takeoff`, `bimforge/bim` | M |
| 3.6 | Repricing an estimate from BidManager's as-of rate query (#1018 shipped there; the plugin side was deferred on 2026-08-03). | `estimating_tools/historicals` | M |
| 3.7 | Gmail MCP intake feeding the same `_intake/` quote inventory as the watched folder. | `estimating_tools/quotes/intake` | M |

## Phase 4 — bimforge: families and exact geometry

Built in BIMForge (D7). Every row's issue is tracked there (D3). 4.2, 4.3, 4.8 and 4.9 were never labelled `bimforge`, so they moved separately (BIMForge #26–#29). BIMForge 0.1.96 and 0.1.97 added work no row named: shared alignments and placement, developed elevations, true arcs and inclined cylinders, lifts, a solid-body gate, section DXF and the Blender station and offset sliders. Order within the phase: the bugs and the barrier work that live bids keep re-implementing, then exactness, then navigability. **Since 2026-11-17 BIMForge's own `ROADMAP.md` orders this work** (models, corpus and search: the retaining wall through to a bid, a wall pilot, then paving, grading and bridges; set 2026-11-20: the road corridor family P.6, then terrain from a command G.9, then a girder bridge family P.5) and holds its state; the rows here map to its X, C, M, P and G rows.

| ID | Item | Where | Size |
|---|---|---|---|
| 4.1 | BIMForge #22 (was #325) `barrier-b11` family (Type 60, 736, 836; constant section swept along a real alignment). The issue cites an R24 branch with 13 commits and no PR; that branch is not on `origin` or in any local checkout surveyed on 2026-10-28, so recover it or rebuild from the 2026-08-20 spec. | `bimforge/author/families` | L |
| 4.2 | BIMForge #26 (was #309) Barrier families accept a per-run explicit section ring for modified barriers, keeping end blocks, rebar and validation. Three bids have each replaced the section a different way. | `bimforge/author/families` | M |
| 4.3 | **Largely delivered in BIMForge 0.1.96 (barrier runs on a project line, station and offset); check against BIMForge #27 after the reconcile.** BIMForge #27 (was #310) Barrier runs placed on a georeferenced alignment with a vertical profile (station range, offset, side) instead of a flat local frame. | `bimforge/author` | L |
| 4.4 | BIMForge #21 (was #327) `sheet-pile-wall` family with a PZ catalog and per-sheet Z-section prisms, lifted from two bids' hand-built versions. | `bimforge/author/families` | M |
| 4.5 | BIMForge #19 (was #341) Exact sweeps for skewed ends: a `SweptSection` meeting a skewed bent is still an `IfcFacetedBrep`, so none of the shipped bridge example's superstructure volume is exact. | `bimforge/bim/emit_ifc` | L |
| 4.6 | BIMForge #20 (was #333) `IfcAdvancedBrep` from the build123d solids `emit_step` already builds, for the seven lofted primitives no sweep can express. | `bimforge/bim/emit_ifc` | L |
| 4.7 | BIMForge #25 (was #188) IFC spatial organisation: one `IfcBuildingStorey` per structure, so Bonsai's outliner is navigable. The design (2026-09-04) exists only as an untracked draft in a local checkout; commit it first. | `bimforge/bim/emit_ifc` | M |
| 4.8 | BIMForge #28 (was #144) Variable-depth (haunched) box girders on the R13 sweep engine. | `bimforge/author` | L |
| 4.9 | BIMForge #29 (was #145) Spiral (clothoid) alignment elements. | `bimforge/geometry/alignment` | M |
| 4.10 | BIMForge #18 (was #380) Pay-item / cost-code tinting (`style_by: paycode`). Deferred by the styling design; not scheduled. | `bimforge/bim/styling` | S |
| 4.11 | BIMForge #23 (was #321) An end-to-end test for the web KMZ degenerate-ring drop. | `bimforge/bim/tests` | S |
| 4.12 | **Done 2026-11-11: BIMForge #48.** The takeoff contract as IDS 1.0: `takeoff.ids` (a classified element has a quantity to measure, quantities are stored as their own dimension, references carry a code) and the advisory `takeoff-coverage.ids`, generated from `ifc_takeoff`'s tables. Any IDS checker can run them on a Revit or Tekla export. IFC4X3 and IFC4 (D9). | `bimforge/bim/takeoff_ids.py`, `bimforge/bim/contract` | M |
| 4.13 | **Draft done 2026-11-11: BIMForge #48.** A family dictionary in bSDD's import format: Type 842 and 732SW barrier runs, B11-51 handrailing and its parts, the D90 guardrail, the linear-reference properties. Local file; nothing is published and nothing reads it yet (D10). | `bimforge/author/dictionary` | S |
| 4.14 | **Done 2026-11-11: BIMForge #48.** bimforge refuses an IFC2X3 model by name (D9); it used to raise an AttributeError mid-read. | `bimforge/bim/ifc_takeoff.py` | S |
| 4.15 | **Done in BIMForge (X.4, `bimforge.author.family_dictionary`) for the type names; section size as a property is BIMForge X.5, next.** Families read their type names and standard-plan references from the dictionary, and section size becomes a property instead of part of the type name. | `bimforge/author` | M |
| 4.16 | **In progress in BIMForge (X.6): the retaining wall (B3) is typed; the rest follow.** Type the untyped families (retaining wall, box culvert, headwalls, wingwalls, approach slab, bridge) so the dictionary can cover them. | `bimforge/author/families` | M |
| 4.17 | Revit and Tekla: IFC4 export presets and property mappings generated from the dictionary; run `takeoff.ids` on real exports from both. | `bimforge`, in-house templates | L |
| 4.18 | BIMForge X.8 and C.11 (`est-bim validate`). An `est-bim` subcommand that runs the contract, and a `calc-bim` skill step that runs it before `est-bim takeoff`. **Skill side done: #529** (the `dxf-to-bim` skill reads 0.1.134's verdict and exit codes; the runtime installs `bimforge[ids]`, without which every verdict is `incomplete`). | `bimforge/bim/cli.py`, `plugins/calc-bim` | S |
| 4.19 | Deferred (D10): register a bSDD organisation code, publish the dictionary, write bSDD URIs on IfcClassification and its references. | `bimforge/author`, `bimforge/bim` | M |

## Phase 5 — Estimating knowledge

The two gated items of the R11 batch and two R12 hygiene notes. Skills and references, no new tools.

| ID | Item | Where | Size |
|---|---|---|---|
| 5.1 | #147 CIDH pile-foundations estimating reference: casing, slurry versus dry hole, overpour, CSL access and its schedule cost. | `plugins/estimating-core/skills/estimating-reference` | M |
| 5.2 | #148 Buy America / Build America compliance checklist, crossing into `subcontract-risk-review`. | `plugins/estimating-core/skills` | S |
| 5.3 | #151 A `.docx` reader that keeps tracked changes and comments, so redline review sees what the other side changed. | `estimating_tools` | M |
| 5.4 | #152 One IES photometric parser instead of two. | `estimating_tools/lighting` | S |

## Phase 6 — Distribution and the public repositories

| ID | Item | Where | Size |
|---|---|---|---|
| 6.1 | #281 `calc-bim` multi-host adapters for Codex and Gemini, generated from the manifest the way the OpenCode port is. | `manifest/`, `opencode/` pattern | M |
| 6.2 | ~~Export cadence: the `estimating-tools` export PR is merged by hand and lags `main` (PR #17 has been open since 2026-11-14; PR #13 before it waited from 2026-10-25). Merge it on every release, or let the workflow merge when the public CI is green.~~ **Done in practice:** the export PR is merged on every release (#22, #23, #24), and PyPI is current at 0.1.107. | `.github/workflows/export-public.yml` | S |
| 6.3 | `BIMForge` export runs by hand (`scripts/export_bimforge.py`) and overwrites; 0.1.96 and 0.1.97 were made there, so an export would have erased them. ~~Retires with D7 (b).~~ **Done #433:** the export script is gone and the plugin takes bimforge from PyPI. | `.github/workflows`, `scripts/export_bimforge.py` | S |
| 6.4 | ~~#322 Rebuild the three estimate-spec fixtures from a published agency bid tab and drop the local-only path.~~ **Not needed:** D6 decided 2026-12-19 to keep them (public county project). | `estimating_tools/estimate_spec/tests/fixtures` | — |
| 6.5 | Move development to `estimating-tools` once the private layer is a plain package installed on top. Waits on D2. | whole repo | XL |
| 6.6 | Plugin layering (D11): connectors, platform adapters, tools. The push planners (`takeoff.push`, `assemblies.plan`, `quotes.plan`, `estimate_spec/bm_sync`) and the importers become the BidSheet.ai adapter behind one interface; tools take and return canonical models and never see a platform id. No behaviour change. After the web can price an estimate. | `estimating_tools`, `manifest/` | L |
| 6.7 | One public end-to-end demo on public data (the Caltrans set in `data/`): plan sheets to takeoff to a priced estimate, runnable from the public repository. | `docs/tutorials`, `data/` | M |
| 6.8 | Not scheduled: one second platform adapter, to prove the seam in 6.6. Which platform is undecided. | `estimating_tools` | L |

---

## How this relates to BidManager

The plugin is a client of BidSheet.ai. These BidManager items gate rows above; they are tracked there, not here.

| BidManager | Gates | State on 2026-11-22 |
|---|---|---|
| #1486 epic, sub-project 4 | 1.5 | Open; read-back delivered, Navigator insertion in flight. |
| Missing change-set ops | 1.4, 1.12 (#1734, #1735) | Closed: #1676, #1680, #1681, #1682, #1701, #1704, #1733. Open: #1699 markup and bond inputs (items 1 and 3 shipped in #1794), #1734 quantity conflict key, #1735 crew create and delete, #1736 crew-priced labor line. |
| #1764 one estimating surface | contract 1.5, 1.6 | Open. `crew.fork` (1.5) merged; slice 2, #1810 (1.6), merged 2026-11-22. |
| #1556 carried quote (PR #1635), #1539 allocations follow revisions | 1.7 | Both closed; #1635 merged 2026-10-31 with "award" renamed "carry". #1669 (post-bid award) is a future plan only. |
| #1560 REST parity for the write services, #1564 read scaling | 1.1, 1.4 | Open. A non-workbook client over REST needs 1560. |
| Structure / Element / Assembly reconciliation spec (#1486) | 3.5 | Not started. |
| #1409 activity-code templates in estimate building | 1.5 coordination | Open, dormant. |

## Housekeeping (no product change)

Checked 2026-12-24. Done and dropped: `feat/heavycivil-readback` and `archive/pdf-spec-local-draft` are deleted; the superseded canonical-cost-codes plan is gone; the 2026-08-01 BIM integration roadmap points here; #304 is closed.

- The `docs/superpowers/specs/2026-09-04-ifc-spatial-organization-design.md` draft that BIMForge #25 cites (4.7) is in no checkout surveyed; BIMForge #25 should carry the design itself.
- Label the unlabelled issues (#147, #148, #151, #152, #153, #282). Every open issue has a phase milestone as of 2026-10-28.
- Resolve the `barrier-b11` branch location named in BIMForge #22 (open), or close the branch question in the issue.
- Prune merged local branches (`feat/sub-spreads`, `feat/quote-intake` and `release/0.1.78` to `release/0.1.95`), checking each for unpushed commits first.
- Update the pinned roadmap issue #414's "Where we are" from this file.

## Keeping this canonical

- Specs and plans describe intent. This file records status.
- A PR that finishes a roadmap row strikes it here in the same PR, with the PR number. Rows are never deleted, so the table is also the history.
- New work gets an ID in a phase before it gets a spec, and a place in Order of work.
- The pinned roadmap issue on GitHub links here and names the current phase; it holds no copy of the plan.
