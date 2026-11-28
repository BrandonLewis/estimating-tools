# estimating-plugins

Ready-to-install builds of the [estimating-tools](https://github.com/BrandonLewis/estimating-tools)
plugins for agent platforms other than Claude Code. Each top-level folder is one
platform; each folder inside it is one installable plugin.

| Platform | Folder | Install |
|---|---|---|
| Perplexity Computer | [`perplexity/`](perplexity/) | [perplexity/README.md](perplexity/README.md) |

Claude Code installs straight from the source repo's marketplace:
`/plugin marketplace add BrandonLewis/estimating-tools`.

## How this repo is made

Do not edit this repo by hand. Every release of estimating-tools rebuilds each
platform folder from the skills in `plugins/` and commits the result here
with a matching `v<version>` tag (`VERSION` holds the current one). The same
builds are attached as zips to that version's GitHub Release.

To add a platform, see `scripts/publish_platforms.py` in the source repo.

Licensed under the Apache License 2.0 (see `LICENSE` and `NOTICE`).
