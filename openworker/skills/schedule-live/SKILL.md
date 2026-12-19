---
name: schedule-live
description: Publish the Estimate Schedule — a claude.ai live page that draws a BidSheet.ai estimate's schedule as a Gantt with float and the critical path, lets the estimator edit durations, start pins and links, review the change as a dry run and save it back atomically, and exports Excel or PDF. Use for "schedule page", "live schedule", "Gantt of my estimate", "edit the schedule", "save the schedule", "critical path". Needs BidSheet.ai's workbook contract 1.9. Renders the shipped page with est-live-page, then publishes it with the Artifact tool (Claude Code with a claude.ai login). The page saves as the viewer, from its own Save button; this skill never writes to BidSheet.ai.
---

> **Setup:** If `import estimating_tools` fails, install the bundled wheels: `pip install "$(ls <resources_path>/../_dist/bimforge-*.whl | tail -1)" "$(ls <resources_path>/../_dist/estimating_tools-*.whl | tail -1)[plugin-core]"` — `<resources_path>` is the path `load_skill` returned for this skill. Then retry. (`openworker/install.py` normally does this at install time, so you should only need the fallback on a fresh or relocated Python env.)

# Estimate Schedule, Live

Use this when the estimator wants to see or work on an estimate's schedule in a
page instead of in chat. The page is shipped code; it is not written fresh each
time. The page:

- reads the estimate's schedule live through the **viewer's own** BidSheet.ai
  connector (`mcp__bidmanager__get_estimate_workbook` with the schedule section, contract 1.9);
- draws a CPM Gantt, with float and the critical path computed in the page, and
  checks that against BidSheet.ai's own dates;
- shows every finish as the **last working day** (BidSheet.ai's `finish_date`);
  a bar runs to the day its FS-0 successor starts;
- lets them edit **durations**, **start pins** (drag a bar) and **links**, with
  Undo and Reset, and clear a duration typed in BidSheet.ai;
- **Review changes** asks BidSheet.ai for a dry run and shows the new finish
  (and any warning, such as a pin on an estimate with no start date);
- **Save** writes the reviewed change through `mcp__bidmanager__apply_estimate_workbook_changes`
  in one transaction: every change lands, or none does. A row someone else
  changed since the page read it is refused and marked, the page reloads
  their change, and the edits are kept; Review waits until each marked row is
  edited again or its edit discarded. If the answer is lost, "Try the save again" resends the same change,
  and BidSheet.ai applies it at most once;
- on **Copy changes**, puts the edits on the clipboard as Markdown plus the
  same contract 1.9 change set;
- downloads the schedule as **Excel** or **PDF**.

**The page needs BidSheet.ai's workbook contract 1.9.** On an older server it
says so ("This page needs BidSheet.ai's schedule contract (1.9).") and draws
nothing. It never writes the estimate's schedule start date or its working
calendar.

This skill only renders and publishes the page. **It does not write to
BidSheet.ai**: the page saves, as the viewer, only when they press Save.

## Requirements

- **Claude Code with the `Artifact` tool and a claude.ai login.** Without the
  tool (Cowork, OpenCode, an API-key session, `-p` mode), say the live page is
  unavailable here. Offer `schedule-export` for a Gantt file from a local
  schedule.
- **The BidSheet.ai connector added in claude.ai** (Settings → Connectors) for
  everyone who will use the page. A local `.mcp.json` server does not count,
  because the page runs on claude.ai, not on this machine.

## Workflow

1. **Pick the estimate (optional).** If the user named one, resolve its id with
   `mcp__bidmanager__list_estimates` (filter by `project_id` when known). The page also has its
   own estimate picker, so an id is a convenience for the link, not a
   requirement.
2. **Render the page.** Write it beside the bid when there is a bid working
   directory, otherwise in the session scratchpad:

   ```bash
   est-live-page render estimate-schedule --out <dir>/estimate-schedule.html
   ```

   It prints a JSON plan: `file_path`, `title`, `description`, `icon`,
   `capabilities` and `deep_link`.
3. **Publish it** with the `Artifact` tool. Pass `file_path`, `icon`,
   `description` and `capabilities` from the plan unchanged. The capabilities
   carry both the connector tools (mcp) and downloads, which the Excel and PDF
   buttons need.
   - **Same session, page already published:** publish the same `file_path`
     again without `icon`. That updates the page at its existing URL.
   - **Earlier session:** find the page with `Artifact` `action: "list"`
     (title "Estimate Schedule"), `read` it, then publish with its `url`.
     Otherwise the publish makes a second artifact.
4. **Check the connector name.** The publish result names the display name it
   resolved for `bidmanager`. If it names a different one, re-render with
   `--server "<that name>"` and publish again. Otherwise every call fails with
   `not_in_manifest`.
5. **Give the link.** When step 1 found an estimate, append the plan's
   `deep_link` with the id filled in, for example `<url>#estimate-110`. Then
   tell the user, in plain words:
   - Edits stay in the page until they press Review changes, then Save. Save
     writes all of them to BidSheet.ai at once, as them, or none of them.
   - Moving a start needs a schedule start date on the estimate in
     BidSheet.ai.
   - The page is private until they share it from its Share menu. Teammates
     need to be in the same claude.ai organization and have the BidSheet.ai
     connector. People outside the organization see the page but cannot load
     data.

## Notes

- The tool list in the page's `capabilities` is exactly what the page calls.
  Never add tools to it by hand.
- Change sets follow the estimate exchange contract
  (`docs/estimate-exchange-contract.md`, contract 1.9): the page reads part
  2's *Schedule* section and writes part 3's schedule ops, `schedule.set` (a
  pin or a duration; `null` unpins or clears a typed duration) and
  `dependency.create`, `.update` and `.delete`. It never sends `calendar.set`
  or the anchor. As BidSheet.ai does, it refuses a duration of 1,000,000 WD
  or more and a lag that large either way.
