# Contributing

Updated 2026-10-10 16:02 MDT

Thank you for considering a contribution. Before you open a PR, please
read `CLEANROOM.md`. It is short and it is binding.

Code is released under the Apache License 2.0 (see `LICENSE`).
Documentation is released under CC-BY-4.0 (see `LICENSE-docs`).

## 1. Developer Certificate of Origin (DCO) and CLA

Two lightweight legal steps are required before your PR can merge:

1. A **DCO sign-off** on every commit, merge commits included (this
   section).
2. A **Contributor License Agreement (CLA)**, signed once per
   contributor, before your first PR is merged. See sect. 1b.

### 1a. DCO

By adding a `Signed-off-by` line to every commit, you certify the
statement below (the DCO v1.1, verbatim, from
https://developercertificate.org):

```
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.


Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```

Sign off every commit with:

```
git commit -s -m "your message"
```

which appends a line like:

```
Signed-off-by: Your Name <you@example.com>
```

Configure `user.name` and `user.email` in git to match a real identity
you can be reached at. Anonymous or pseudonymous sign-offs are not
accepted.

*Ruled 2026-09-26 10:52 MDT by the maintainer.* A merge commit is a commit and
carries a sign-off too (`git merge --signoff`, or `git commit -s` to
conclude a conflicted one). ci checks every commit a push or a pull
request adds, merges included; history before the ruling is not
rechecked.

No AI tool is ever named as a commit's author, committer, or
co-author: no `Co-Authored-By` trailer names one, whatever the tool
suggests. The human who signs off is the author of record and
answers for the contribution under the DCO. ci refuses a commit
that names an AI assistant in any of those places.

### 1b. CLA

The DCO alone forecloses future relicensing. We anticipate this project
being adopted broadly, and we want to keep the option of relicensing
open (for example, if a corporate sponsor requires it, or if the
community later chooses a different permissive license). A CLA gives
the project that option while still keeping the code under a
permissive license today.

The CLA is derived from the Apache Individual Contributor License
Agreement (ICLA) and Corporate Contributor License Agreement (CCLA).
The text is drafted in `CLA/ICLA.md` and `CLA/CCLA.md`, pending
counsel review; `CLA/README.md` states its status. Until it is in
force, contributions from anyone other than the initial maintainers
are held in review.

Signing will be handled by a bot (CLA Assistant or EasyCLA) that
blocks PRs from unsigned contributors. Once signed, one signature
covers all future PRs.

## 2. Prior Madagascar exposure

If you have read Madagascar source code in the last 12 months, do not
contribute to `python/gabbro/io/rsf*` or `src/libgb/`. You may
contribute elsewhere. Declare it in your PR:

> I have not read Madagascar source code in the last 12 months.

or

> I have read Madagascar source code within the last 12 months. My
> contribution is confined to <area>, which does not intersect the
> RSF I/O or `libgb` implementation.

This is the practical version of a clean-room protocol. It is not
perfect. It is materially better than nothing.

## 3. How to add a tool

One tool is one commit series, and `tools/<name>/tool.toml` is its
single source of truth (PLAN sect. 5.1, 7.5). It carries:

- `name`, `summary`, and `usage`: one line per way to call it, the
  cli prefix written as `{gb}` (`"{gb}window n1=400 in.rsf out.rsf"`).
- `description`: the prose a user reads in `--help`, in `gb doc`,
  and in `docs/tools/<name>.md`. What it computes, what it refuses,
  what it holds in memory.
- one `[[input]]` per kind of input, with `count` (`none`, `one`,
  `one or none`, `one or more`, `two or more`, `any number`),
  `format` (`float`, `any`, `int or float`, and what the inputs must
  share), and `doc`. This is the answer to "what does this tool
  expect of its files", stated once and printed everywhere. A
  generator declares one input with `count = "none"`.
- one `[[param]]` per parameter with `type`, `default`, and `doc`.
- at least one `[[example]]`: a `title`, a shell `cmd` that makes its
  own input (`{gb}spike ... | {gb}window ... | {gb}in`), and
  `expect`, a line the command prints. `refuses = true` marks an
  example that shows a refusal, and `expect` is then a line of
  stderr. Every example runs in ci (`make examples`).
- `references`, a list of citations, for any tool that implements a
  published algorithm.

Then `scripts/codegen.py` regenerates the registry (`--help`,
`gb doc`, `--describe`), the build lists, the bash completion, the
python wrapper, and the manual page; commit the result. The
implementation is `tools/<name>/main.c`, which parses with
`gbcli_parse`, validates everything before opening the output, and
prints its help with `gbcli_usage`; it holds no prose of its own.
The independent reference test is a function in
`tests/tools/test_reference.py` (analytic or numpy), with a few
hand-checkable lines in `src/cli/tests/tools_smoke.sh`. No parity
test against Madagascar in ci (PLAN sect. 5.5). `scripts/check_docs.py`
fails the build for a tool missing any of the above.

## 4. PR checklist

- [ ] Every commit is `Signed-off-by`.
- [ ] Every source file carries the uniform header
      (`scripts/gbheader.py`): its purpose in one line, who wrote it,
      where, and when, the Apache notice, the SPDX lines, and the
      `Provenance:` form of `CLEANROOM.md` sect. 3. `make headers`
      stamps it and the pre-commit hook keeps the months true to git
      (`scripts/install_git_hooks.sh` once after cloning); ci refuses
      a missing or stale one. A new file needs only a first comment
      line saying what it is for; the stamp does the rest.
- [ ] Every new dependency has an entry in
      `docs/design/dependency-policy.md` with SPDX and a one-line
      justification. GPL, AGPL, and LGPL are auto-rejected.
- [ ] The prior-Madagascar declaration above is in the PR body.
- [ ] CI is green.

### 4a. Running the examples in place

Clean up with `gb clean --all` in each example directory before
running the repository's policy scripts: `scripts/check_no_m8r.py`
reads every file in the tree, binary outputs included, and after an
in-place run of all ten examples it failed on 19 outputs whose random
bytes happened to spell an identifier it looks for.

## 5. Governance

Not yet decided. See `PLAN.md` sect. 11.7. Until then, the repository
owner is the arbiter of merges.
