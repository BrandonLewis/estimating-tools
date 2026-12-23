---
name: setup
description: Onboard an estimator in one command — profile, cost codes, rates, directory, assemblies, historicals, workbook format, first bid. Shows where you stand, walks the steps you pick, delegates each to its import skill, and records progress with est-setup so a later run resumes. Every step can be skipped or deferred.
---

> **Setup:** the `est-*` tools are **not on `PATH`** — every command below names its shim under `~/.estimating/bin/`, which this plugin's SessionStart hook creates. If a shim is missing, run `python <plugin-root>/scripts/ensure_tools.py` (the plugin root is this skill's directory's grandparent); it builds the shared runtime and prints one line saying what happened. Then retry.

# Setup

One command that takes a new estimator from nothing to a first bid. It is an interview:
check where they stand, then walk the steps, each delegated to the skill that already does the
work. **Setup never blocks work** — every step can be skipped or deferred, and a step the
user has already finished is reported, not re-asked, unless they say "redo".

Progress is recorded by `~/.estimating/bin/est-setup` (a record kept in the estimating home).
Steps, in order: `profile`, `cost_codes`, `rates`, `directory`, `assemblies`, `historicals`,
`format_pack`, `first_bid`. Record each outcome with
`~/.estimating/bin/est-setup done|skip|defer <step> [--note "..."]`; `reset <step>` clears one
(use it for "redo"); `where` prints the runtime home, the record's path, the active profile and why it was chosen — run it when status shows a profile mismatch or an ambiguity. Exit codes: 0 ok, 1 refused, 2 unknown step.

This skill **never writes to BidSheet.ai itself**. The BidSheet.ai steps run only through the
delegated import skills, which have their own consent gates.

## 0. Status

Run `~/.estimating/bin/est-setup status --json`. The shape is
`{"rows": [{"step", "state", "detail", "mismatch"}], "detected": {...}, "record_problem": str|null}`;
`state` is `done`, `skipped`, `deferred`, `detected` (found on disk, not yet recorded) or `missing`.
If `record_problem` is set, tell the user in one line and carry on (the record is treated as empty).
A row with `mismatch` set means the record and the machine disagree — say so, and offer to redo it.

Then, read-only, count what BidSheet.ai already holds with the list tools: `list_organizations`,
`list_cost_code_systems`, `list_labor_rates`, `list_equipment_rates`, `list_material_costs`,
`list_assemblies` (template assemblies: `context='template'`, `context_id=<org id>`, as `create-assemblies` lists them), `list_estimates` (and the directory via `list_organizations`/`list_people`).
If the MCP is not connected, show local state only and say the counts are unavailable.

Show **one table**: step, state, what was found. Name the next undone step and ask where to start.
Steps already `done` are reported, not re-asked.

## 1. Where you work

Ask: **local** (Claude Code / Cowork with the est tools) or **browser-only**?
- Local: continue with every step below.
- Browser-only: say plainly that **nothing is recorded yet** (there is no local record to write),
  and run only the BidSheet.ai steps (cost codes, rates, directory, assemblies, historicals) via
  their skills. Do not call `~/.estimating/bin/est-setup done|skip|defer`.

## 2. Org profile  (`profile`)

Delegate to **`create-org-profile`**, which writes the profile to `profiles/<slug>/` in the estimating home.
Its last step runs `~/.estimating/bin/est-setup done profile --path <dir>`, which makes that
directory the active profile (no environment variable to set). If a profile is already active,
`~/.estimating/bin/est-setup done profile` with no `--path` records it. Skipping is fine:
`~/.estimating/bin/est-setup skip profile`; or `~/.estimating/bin/est-setup defer profile` for later.

## 3. Cost codes  (`cost_codes`)

Offer: import yours with **`import-cost-codes`**, adopt a standard, or skip.
To see the standards, call `list_cost_code_systems` and keep the entries marked `is_system: true`
(each names its `source_system` and `edition`). Present them as **starters** the firm extends,
not full libraries: they hold tens of codes (a Uniclass, MasterFormat or work-library skeleton),
so name each with its `description` (and its `code_count`, when the list gives one) and say
the firm adds its own codes on top. If there are none,
say plainly that this BidSheet.ai has no standard cost-code systems yet, and offer only import or
skip. Never treat an empty list as an error.
To adopt one, call `clone_cost_code_system(source_system_id=<id>, organization_id=<org>)`. The
clone is created inactive, so tell the user to review it and activate it in BidSheet.ai.
Record: `~/.estimating/bin/est-setup done cost_codes --source import --system-id <id>` after an import, `--source clone --system-id <clone id>` after an adopt, or `skip` / `defer`.

## 4. Rates, directory, assemblies, historicals

Each delegates to its existing skill, or is skipped. Ask for one at a time, in this order:
- `rates` — **`import-rates`** (labor, equipment, material). `~/.estimating/bin/est-setup done rates` / `skip rates` / `defer rates`.
- `directory` — **`import-directory`**. `~/.estimating/bin/est-setup done directory` / `skip directory` / `defer directory`.
- `assemblies` — **`import-assemblies`** if they have an assembly library in a spreadsheet, or
  **`create-assemblies`** to build templates with them. `~/.estimating/bin/est-setup done assemblies` / `skip assemblies` / `defer assemblies`.
- `historicals` — **`import-historicals`** (agency bid tabs, own past estimates). `~/.estimating/bin/est-setup done historicals` / `skip historicals` / `defer historicals`.

Use `--note "..."` to say what was imported or why it was skipped.

## 5. Workbook format  (`format_pack`)

Ask which estimate-workbook **format pack** the org uses. A pack is a **directory** (it holds a `format.yaml`). Name it by path in the profile's
`estimating.format` (see `create-org-profile`), or pass it per command with `--format PATH`.
The pack takes effect only once `estimating.format` is set in the active profile's `profile.yaml`: edit that file and set it
(a path relative to the profile directory, or absolute). Then record it:
`~/.estimating/bin/est-setup done format_pack --path <pack-dir>`, and confirm with `~/.estimating/bin/est-setup status`
that the `format_pack` row shows no mismatch. Or defer: `~/.estimating/bin/est-setup defer format_pack`.

Say plainly what a deferral means: **`~/.estimating/bin/est-estimate scaffold`, `apply-takeoff` and `scaffold-save`
refuse until a pack is named** — they will not shape the user's file like another org's. They can
name one per command with `--format PATH`, or finish this step later with `/estimating-core:setup`.

## 6. First bid  (`first_bid`)

Hand off to **`intake-project`** for their first bid. When it finishes, record it:
`~/.estimating/bin/est-setup done first_bid --project-dir <dir>`. Or `~/.estimating/bin/est-setup skip first_bid`.

## Closing

Re-run `~/.estimating/bin/est-setup status` and show the table once more. Tell the user what is left and that
`/estimating-core:setup` picks up where they stopped. Do not nag about skipped steps.
