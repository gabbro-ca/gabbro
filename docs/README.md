# What to read, and what to skip

Updated 2026-12-11 12:03 MST

The tree holds 313 Markdown files: this map, and 312 others in three
piles, the pages a user reads, the pages a contributor reads, and the
project's own record, which nobody needs to open to use or to change
the software. The
counts are of tracked files on the date above; the website
(`make site`) publishes the first pile and the two contributor
policies and keeps the record off (`mkdocs.yml`, `exclude_docs`).

## For users (133 files)

| what | where | files |
|---|---|---|
| the front page: quick start and reading order | [README.md](../README.md) | 1 |
| getting started, a quick start: the build, a first pipeline and its picture, the grammar in brief, finding a tool, a first flow | [getting-started.md](getting-started.md) | 1 |
| where the tools differ from their Madagascar counterparts, for anyone porting a pipeline | [m8r-differences.md](m8r-differences.md) | 1 |
| the tutorials, five pages followed in order, and their index | [tutorials/](tutorials/README.md) | 6 |
| the guide, one topic per page: looking at data, formats and data of our own, the data model, axis ordering, a python cookbook, the rebuild model, resources and executors, provenance, writing a tool of our own, where binaries go and the other details of the setup | [guide/](guide/README.md) | 11 |
| migrating from another package | [migrating/](migrating/README.md) | 3 |
| the tool manuals, one page per tool and an index, generated from each `tool.toml` (`gb doc <tool>` prints the same) | [tools/](tools/index.md) | 91 |
| the reproducible examples, one page per flow and an index | [examples/](../examples/README.md) | 12 |
| the website's own pages: home, install, the three API pages (python, the C library, the layer a tool is written with), the licence page | [index.md](index.md), [install.md](install.md), [api/](api/), [license.md](license.md) | 6 |
| where to ask and report, how to cite, what changed, and known limits | [help.md](help.md) | 1 |

## For contributors (117 files)

| what | where | files |
|---|---|---|
| how to contribute: the DCO, adding a tool, the PR checklist | [CONTRIBUTING.md](../CONTRIBUTING.md) | 1 |
| the clean-room rules, binding on every contribution | [CLEANROOM.md](../CLEANROOM.md) | 1 |
| who decides and how, reporting a vulnerability, the use of the name and the artwork | [GOVERNANCE.md](../GOVERNANCE.md), [SECURITY.md](../SECURITY.md), [TRADEMARK.md](../TRADEMARK.md) | 3 |
| what a release promises: the public surface, and what each part of the version number means | [versioning.md](versioning.md) | 1 |
| the maintainer's routine: each pull request, each week and month, each release, what a red check means | [maintaining.md](maintaining.md) | 1 |
| the one-time path to the first public release, 0.1.0, and who does each step | [release-checklist.md](release-checklist.md) | 1 |
| the pull-request and bug-report templates GitHub offers a contributor | [.github/](../.github/pull_request_template.md) | 2 |
| the complete design, legal reasoning, and roadmap | [PLAN.md](../PLAN.md) | 1 |
| where every piece of the tree came from | [PROVENANCE.md](../PROVENANCE.md) | 1 |
| the contributor licence agreement drafts, not adopted | [CLA/](../CLA/README.md) | 3 |
| the specifications: the contract each format and interface is held to | [specs/](specs/) | 21 |
| the architecture decision records, one decision each, and a backfill note | [adr/](adr/) | 76 |
| the flow engine's test tour | [tests/flow/](../tests/flow/README.md) | 1 |
| the vendored fft's own README and licence | [third_party/pocketfft/](../third_party/pocketfft/README.md) | 2 |
| the conda-forge recipe: what it packages and when it is submitted | [packaging/conda-forge/](../packaging/conda-forge/README.md) | 1 |
| the stored surveys of the SPECFEM3D bridge's tests, and how they were made | [tests/bridge/data/sf3d_survey/](../tests/bridge/data/sf3d_survey/README.md) | 1 |

## Project record (safe to skip, 62 files)

| what | where | files |
|---|---|---|
| the curated log of events and commits | [HISTORY.md](../HISTORY.md) | 1 |
| the phase packets: the handoffs, progress notes, and gate reviews of phases 1 to 10 | `phase-*.md` | 23 |
| design notes, and the reviews received with their triage and responses | [design/](design/) | 30 |
| the paper, in draft | [paper/](paper/README.md) | 2 |
| the reproduction scripts of the review of 2026-09-26, one README per area | [tests/reviews/](../tests/reviews/) | 6 |
