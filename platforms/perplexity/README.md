# Perplexity Computer plugins

Three plugins. Perplexity allows at most 32 skills per plugin, so the
estimating skills are split by job:

| Plugin | What it covers |
|---|---|
| [`estimating-core`](estimating-core/) | Project intake, estimate build/price/push, assemblies, cost-code/rate/historical imports, workbooks, schedule. Install this one first; the others point to its `estimating-reference` skill. |
| [`estimating-buyout`](estimating-buyout/) | Work packages, vendor directory, quote solicitation, intake, leveling and award, subcontract risk review, RFIs. |
| [`estimating-takeoff-bim`](estimating-takeoff-bim/) | Plan measurement, quantity/earthwork/rebar takeoff, DXF/IFC authoring, sheets, takeoff push. |

## Install

Import from GitHub (Plugins → Add custom → Import plugin from GitHub) and paste
the folder URL of each plugin, not the repo URL:

```
https://github.com/BrandonLewis/estimating-plugins/tree/main/perplexity/estimating-core
https://github.com/BrandonLewis/estimating-plugins/tree/main/perplexity/estimating-buyout
https://github.com/BrandonLewis/estimating-plugins/tree/main/perplexity/estimating-takeoff-bim
```

Or download `perplexity-<plugin>.zip` from the
[latest release](https://github.com/BrandonLewis/estimating-tools/releases/latest)
and use Plugins → Add custom → Upload plugin or skill.

Then connect the BidSheet.ai (`bidmanager`) and conformed.ai (`conformed`)
connectors when Perplexity offers them.

## Update

Perplexity copies a plugin when you import it; it does not follow this repo.
After a new release, open each plugin, choose **More actions → Replace file**
and upload that release's zip, or delete the plugin and import its folder URL
again. Organization admins can transfer a plugin to the organization and
install it for every member, so one update covers everyone.

## What is not included

- The local `artifact-editor` server (Perplexity imports only remote HTTPS
  connectors). Skills fall back when `open_artifact_editor` is missing.
- Maintainer-only and superseded skills: `triage-feedback`,
  `apply-heavybook-workbook`, `review-quotes`.

The `est-*` Python tools ship as wheels in each plugin's `dist/`, installed by
`scripts/ensure_tools.py`. If a skill reports a missing `~/.estimating/bin`
command, that installer has not run in your environment.
