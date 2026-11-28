---
name: review-estimate-live
description: Publish the Estimate Review Desk — a claude.ai live page where an estimator reviews a BidSheet.ai estimate and saves unit prices and quantity overrides straight back, as themselves, with no chat turn in between. Renders the shipped page with est-live-page, then publishes it with the Artifact tool (Claude Code with a claude.ai login). Writes to BidSheet.ai happen in the page, on the viewer's Save, never from this skill.
---

> **Setup:** If `import estimating_tools` fails, install the bundled wheels: `pip install "$(ls <resources_path>/../_dist/bimforge-*.whl | tail -1)" "$(ls <resources_path>/../_dist/estimating_tools-*.whl | tail -1)[plugin-core]"` — `<resources_path>` is the path `load_skill` returned for this skill. Then retry. (`openworker/install.py` normally does this at install time, so you should only need the fallback on a fresh or relocated Python env.)

# Review an Estimate Live

Use this when the estimator wants to review or price an estimate's items in a
page instead of in chat. The page is shipped code; it is not written fresh each
time. The page:

- reads the estimate live through the **viewer's own** BidSheet.ai connector
  and refreshes every two minutes;
- lets them edit **estimated unit price** and **quantity override** per item;
- on **Review changes**, sends the edits to `mcp__bidmanager__apply_estimate_workbook_changes`
  as a dry run and shows the bid total and cost before and after. Nothing is
  written yet;
- on **Save to BidSheet.ai**, commits the same change set. BidSheet.ai checks
  every edited row's `v` fingerprint under the estimate lock and refuses the
  whole set if anyone changed one of them. The page then marks those rows and
  keeps the edits;
- if a save's outcome is unknown (a timeout, say), retrying sends the same ops
  under the same `request_id`, which BidSheet.ai applies at most once.

This skill only renders and publishes the page. **It does not write to
BidSheet.ai.** The viewer's Save click does that, with their own permissions.

## Requirements

- **Claude Code with the `Artifact` tool and a claude.ai login.** Without the
  tool (Cowork, OpenCode, an API-key session, `-p` mode), say the live page is
  unavailable here. Offer `build-heavycivil-workbook` for a spreadsheet, or
  `bm-sync` to push edits back from a local spec.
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
   est-live-page render estimate-review --out <dir>/estimate-review.html
   ```

   It prints a JSON plan: `file_path`, `title`, `description`, `icon`,
   `capabilities` and `deep_link`.
3. **Publish it** with the `Artifact` tool. Pass `file_path`, `icon`,
   `description` and `capabilities` from the plan unchanged.
   - **Same session, page already published:** publish the same `file_path`
     again without `icon`. That updates the page at its existing URL.
   - **Earlier session:** find the page with `Artifact` `action: "list"`
     (title "Estimate Review Desk"), `read` it, then publish with its `url`.
     Otherwise the publish makes a second artifact.
4. **Check the connector name.** The publish result names the display name it
   resolved for `bidmanager`. If it names a different one, re-render with
   `--server "<that name>"` and publish again. Otherwise every call fails with
   `not_in_manifest`.
5. **Give the link.** When step 1 found an estimate, append the plan's
   `deep_link` with the id filled in, for example `<url>#estimate-110`. Then
   tell the user, in plain words:
   - Save writes to BidSheet.ai immediately, as whoever clicks it. Suggest a
     first test on a throwaway estimate.
   - The page is private until they share it from its Share menu. Teammates
     need to be in the same claude.ai organization and have the BidSheet.ai
     connector. People outside the organization, and anyone opening a public
     link, see the page but cannot load or save data.
   - If the organization has **live sharing** turned on, other people's calls
     run as the person who shared it. Check before sharing a page that can
     write.

## Notes

- The tool list in the page's `capabilities` is exactly what the page calls.
  Never add tools to it by hand.
- The page writes through the estimate exchange contract's apply
  (`docs/estimate-exchange-contract.md`), the same path the HeavyBook workbook
  uses, so its conflicts and idempotency are the contract's.
