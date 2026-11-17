# What to read, and what to skip

Updated 2026-11-15 14:07 MST
Updated 2026-11-16 20:55 MST

The tree holds 269 Markdown files, this map included, in three piles: the pages a user
Updated 2026-11-16 20:32 MST

The tree holds 272 Markdown files, this map included, in three piles: the pages a user
Updated 2026-11-16 21:40 MST

The tree holds 268 Markdown files, this map included, in three piles: the pages a user
reads, the pages a contributor reads, and the project's own record,
which nobody needs to open to use or to change the software. The
counts are of tracked files on the date above; the website
(`make site`) publishes the first pile and the two contributor
policies and keeps the record off (`mkdocs.yml`, `exclude_docs`).

## For users (102 files)

| what | where | files |
|---|---|---|
| the front page: quick start and reading order | [README.md](../README.md) | 1 |
| getting started: the build, the file format and where binaries go, the grammar, a first flow | [getting-started.md](getting-started.md) | 1 |
| where the tools differ from their Madagascar counterparts, for anyone porting a pipeline | [m8r-differences.md](m8r-differences.md) | 1 |
| the tutorials, five pages followed in order, and their index | [tutorials/](tutorials/README.md) | 6 |
| the guide, one topic per page: the data model, axis ordering, the rebuild model, resources and executors, provenance | [guide/](guide/README.md) | 6 |
| migrating from another package | [migrating/](migrating/README.md) | 2 |
| the tool manuals, one page per tool and an index, generated from each `tool.toml` (`gb doc <tool>` prints the same) | [tools/](tools/index.md) | 72 |
| the reproducible examples, one page per flow and an index | [examples/](../examples/README.md) | 12 |
| the tool manuals, one page per tool and an index, generated from each `tool.toml` (`gb doc <tool>` prints the same) | [tools/](tools/index.md) | 75 |
| the reproducible examples, one page per flow and an index | [examples/](../examples/README.md) | 11 |
| the website's own pages: home, install, the two API pages, the licence page | [index.md](index.md), [install.md](install.md), [api/](api/), [license.md](license.md) | 5 |

## For contributors (104 files)

| what | where | files |
|---|---|---|
| how to contribute: the DCO, adding a tool, the PR checklist | [CONTRIBUTING.md](../CONTRIBUTING.md) | 1 |
| the clean-room rules, binding on every contribution | [CLEANROOM.md](../CLEANROOM.md) | 1 |
| who decides and how, reporting a vulnerability, the use of the name and the artwork | [GOVERNANCE.md](../GOVERNANCE.md), [SECURITY.md](../SECURITY.md), [TRADEMARK.md](../TRADEMARK.md) | 3 |
| what a release promises: the public surface, and what each part of the version number means | [versioning.md](versioning.md) | 1 |
| the maintainer's routine: each pull request, each week and month, each release, what a red check means | [maintaining.md](maintaining.md) | 1 |
| the one-time path to the public 1.0 release, and who does each step | [release-checklist.md](release-checklist.md) | 1 |
| the pull-request and bug-report templates GitHub offers a contributor | [.github/](../.github/pull_request_template.md) | 2 |
| the complete design, legal reasoning, and roadmap | [PLAN.md](../PLAN.md) | 1 |
| where every piece of the tree came from | [PROVENANCE.md](../PROVENANCE.md) | 1 |
| the contributor licence agreement drafts, not adopted | [CLA/](../CLA/README.md) | 3 |
| the specifications: the contract each format and interface is held to | [specs/](specs/) | 14 |
| the architecture decision records, one decision each, and a backfill note | [adr/](adr/) | 74 |
| the specifications: the contract each format and interface is held to | [specs/](specs/) | 13 |
| the architecture decision records, one decision each, and a backfill note | [adr/](adr/) | 73 |
| the specifications: the contract each format and interface is held to | [specs/](specs/) | 11 |
| the architecture decision records, one decision each, and a backfill note | [adr/](adr/) | 72 |
| the specifications: the contract each format and interface is held to | [specs/](specs/) | 13 |
| the architecture decision records, one decision each, and a backfill note | [adr/](adr/) | 73 |
| the flow engine's test tour | [tests/flow/](../tests/flow/README.md) | 1 |
| the vendored fft's own README and licence | [third_party/pocketfft/](../third_party/pocketfft/README.md) | 2 |

## Project record (safe to skip, 58 files)

| what | where | files |
|---|---|---|
| the curated log of events and commits | [HISTORY.md](../HISTORY.md) | 1 |
| the phase packets: the handoffs, progress notes, and gate reviews of phases 1 to 10 | `phase-*.md` | 23 |
| design notes, and the reviews received with their triage and responses | [design/](design/) | 26 |
| the paper, in draft | [paper/](paper/README.md) | 2 |
| the reproduction scripts of the review of 2026-09-26, one README per area | [tests/reviews/](../tests/reviews/) | 6 |
