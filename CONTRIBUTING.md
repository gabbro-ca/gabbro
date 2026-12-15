# Contributing

Updated 2026-12-14 00:49 MST

Thank you for considering a contribution. Before you open a PR, please
read `CLEANROOM.md`. It is short and it is binding.

Code is released under the Apache License 2.0 (see `LICENSE`).
Documentation is released under CC-BY-4.0 (see `LICENSE-docs`).

Everyone taking part follows the
[code of conduct](https://github.com/gabbro-ca/.github/blob/main/CODE_OF_CONDUCT.md),
the Contributor Covenant 2.1. Reports go to info@gabbro.ca.

## 1. Developer Certificate of Origin (DCO)

One lightweight legal step is required before your PR can merge: a
**DCO sign-off** on every commit, merge commits included (sect. 1a).
There is no Contributor License Agreement (sect. 1b).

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

"The open source license indicated in the file" is the file's SPDX
header, with one addition: the prose fields of `tools/<name>/tool.toml`
(`summary`, `description`, `usage`, every `doc`, every example
`title`, and `references`) are contributed under both Apache-2.0, as
the file's header says, and CC-BY-4.0, because `scripts/codegen.py`
copies them into the manuals under `docs/tools/`, which carry the
documentation licence (sect. 3; `REUSE.toml` says the same).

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

*Exception, recorded 2026-10-12 00:05 MDT after the outside review of
2026-10-10.* The history before the ruling does not meet these two
rules everywhere. Of the 951 commits on `main` at `f9a08ba`, 39
carry no `Signed-off-by` line and 10 carry a `Co-Authored-By`
trailer naming an AI assistant; all 49 fall between 2026-09-01 and
2026-09-26, before the ruling above, and every one is the
maintainer's own commit, so no other contributor's certification is
missing. They are left as they are: rewriting published history
would break every commit hash that `HISTORY.md`, the ADRs, and the
review records cite. ci checks every commit from the ruling on.

### 1b. No CLA

*Ruled 2026-11-06 by the maintainer.* gabbro asks for no Contributor
License Agreement. The DCO certifies that you have the right to give
your contribution under the licence the file states, which is what an
Apache-2.0 project needs, and no contribution waits on a signature.
The cost is accepted: relicensing the code later would need the
consent of every contributor. The drafts of 2026-07-23 stay in `CLA/`
as a record and are not adopted (ADR 0024, addendum).

## 2. Prior Madagascar exposure

"Madagascar source code" means any file of a Madagascar source
distribution or repository (`github.com/ahay/src`, its mirrors, and
any release tarball), in any version: the C, C++, and Python
sources, the `SConstruct` files, the self-documentation, and the
`book/` examples. The wiki and the reference manual are not source
code, but `CLEANROOM.md` sect. 1 forbids reading them in this
repository all the same.

If you have read Madagascar source code in the last 12 months, do not
contribute to `python/gabbro/io/rsf*` or `src/libgb/`, nor to any tool
whose Madagascar counterpart you have read in that time (the program
of the same purpose, whatever its name). You may contribute elsewhere.
Declare it in your PR:

> I have not read Madagascar source code in the last 12 months.

or

> I have read Madagascar source code within the last 12 months. My
> contribution is confined to `<area>`, which does not intersect the
> RSF I/O or `libgb` implementation, and I have not read the
> Madagascar counterpart of any tool it touches.

This is the practical version of a clean-room protocol. It is not
perfect. It is materially better than nothing.

## 3. How to add a tool

One tool is one commit series, and `tools/<name>/tool.toml` is its
single source of truth (PLAN sect. 5.1, 7.5). It carries:

- `name`, `summary`, and `usage`: one line per way to call it, the
  cli prefix written as `{gb}` (`"{gb}window n1=400 in.rsf out.rsf"`).
- `description`: the prose a user reads in `--help`, in `gb doc`,
  and in `docs/tools/<name>.md`. What it computes, what it refuses,
  what it holds in memory. It is at most 4095 characters long: it
  becomes one C string of the registry, C99 guarantees a string
  literal no more than that, and every build compiles with
  `-Wpedantic`. `scripts/codegen.py` and its `--check` refuse a
  longer one, with the tool and its length named. The count is the
  compiler's, `{gb}` as the prefix it stands for and a character
  outside ASCII as its UTF-8 bytes.
- one `[[input]]` per kind of input, with `count` (`none`, `one`,
  `one or none`, `one or more`, `two or more`, `any number`),
  `format` (`float`, `any`, `int or float`, and what the inputs must
  share), and `doc`. This is the answer to "what does this tool
  expect of its files", stated once and printed everywhere. A
  generator declares one input with `count = "none"`. A file read
  through a parameter (`vel=` of `nmo`) is declared twice: by its
  `[[param]]`, below, with `file = "in"`, and by a block here named
  `key=file` (`vel=vrms.rsf`), which lists it among the inputs of
  the manual, `gb doc` and `--describe`, its count `one` when the
  parameter must be given and `one or none` when it may be left out.
  The command line and the flow engine count only the inputs read by
  position, so the block changes no call. `scripts/check_docs.py`
  fails a parameter with `file = "in"` that has no such block
  (issue #306). A parameter that one call reads and another writes
  (`hdr=` of `convert`) has no file key and a block all the same,
  whose `doc` says in which calls the file is read; its `[[param]]`
  says in which it is written. A new parameter of that kind must also
  be added to `READ_AND_WRITTEN` in `scripts/check_docs.py`, which
  fails a block for any parameter without `file = "in"` that the list
  does not name.
- one `[[param]]` per parameter with `type`, `default`, and `doc`. A
  parameter that names a file says so and in which direction:
  `file = "in"` for a file the tool reads through it (`vel=` of
  `nmo`), `file = "out"` for one it writes (`maskout=` of
  `eventmask`). The command line holds every such file to the
  same-file rule by this key, so no call can write over a file one of
  its own parameters reads, and the manual, `gb doc` and `--describe`
  show it (`docs/specs/gabbro-tool-1.md`). `scripts/check_docs.py`
  reads the tool's source and fails a parameter it opens as a file
  that has no key, or the key of the other direction.
- at least one `[[example]]`: a `title`, a shell `cmd` that makes its
  own input (`{gb}spike ... | {gb}window ... | {gb}in`), and
  `expect`, a line the command prints. `refuses = true` marks an
  example that shows a refusal, and `expect` is then a line of
  stderr. Every example runs in ci (`make examples`).
- `references`, a list of citations, for any tool that implements a
  published algorithm. This list is the canonical citation of the
  tool: `gb doc`, `--help`, and the manual print it. The `Algorithm:`
  header line of `CLEANROOM.md` sect. 3 is for ported or derived
  work, not a second copy of this list.

The prose in these fields (`summary`, `description`, `usage`, every
`doc`, every example `title`, and `references`) is contributed under
both Apache-2.0 and CC-BY-4.0 (sect. 1a): the file is code, and the
manual codegen writes from it under `docs/tools/` is documentation.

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
fails the build for a tool missing any of the above. A tool also has
its own line in `PROVENANCE.md`, in name order, which
`scripts/check_citations.py` (`make checkcite`) holds to the tool's
header and its `references`; the line of `tools/clip/` is the form
for original work that cites no published method.
`docs/guide/writing-a-tool.md` walks a second tool after tutorial 4,
and `docs/api/cli.md` lists the calls of `gbcli.h` and `gbutil.h`.

A tool whose work is done by the python package (ADR 0046: a
translation that should stay close to its source, or sparse linear
algebra) is a function first (the ADR's amendment of 2026-12-01). Its
module under `python/gabbro` has `run()`, which takes the tool's
inputs as paths or stores and the page's parameters as typed keyword
arguments, returns the result as a store held in memory, and refuses
with `gabbro.ToolError`; `main(argv)` is the command line over it,
and `tools/<name>/main.c` is one call of `gbcli_python_tool`. The
module starts no program, and reports what the command line prints
on stderr through `gabbro.cliargs.notes`.
`python/gabbro/passive/velbody.py` is the pattern.
`tests/tools/test_functions.py` holds `run()` to the command line
byte for byte, and `scripts/check_seam.py` fails the build for a
python-backed tool without `run()`, and for a `run()` that
`tests/tools/test_functions.py` never imports and takes.

## 4. PR checklist

ci runs on four platforms: Ubuntu, Rocky Linux 9, RHEL 8 (glibc
2.28, gcc 8.5), and macOS on arm64. While the repository is private
these are the maintainer's self-hosted machines; once it is public
they are GitHub's runners, with Rocky 9 and RHEL 8 as containers. The
header comment of `.github/workflows/ci.yml` names each and what it
carries.
The scripts under `scripts/` need python 3.11 or newer, as the
package does; an older `python3` stops them with
`ModuleNotFoundError: No module named 'tomllib'`. Before pushing, run
locally what ci will: `make -j4` and
`make test WERROR=1` (the quick gate), `make check` (every suite,
about seven minutes), and the policy scripts ci runs first
(`scripts/check_provenance.py`, `scripts/check_third_party.py`,
`scripts/check_licenses.py`, `scripts/check_no_m8r.py`,
`scripts/check_hardcoded_name.py`, `scripts/check_version.py`,
`scripts/check_abi.py`, `scripts/check_history.py`, `scripts/check_build_lists.py`,
`scripts/codegen.py --check`, `scripts/check_docs.py`,
`scripts/check_citations.py`, `scripts/check_seam.py`,
`scripts/check_defaults.py`,
`scripts/stamp_headers.py --check`, `scripts/check_python_floor.py`,
and `reuse lint` from a venv). The scripts need python 3.11 or newer,
as the package does (they read toml with `tomllib`); an older
`python3` stops each with one sentence that names both versions. New C compiles with
`-Werror=sign-conversion` on the cmake legs, which the Makefile does
not always apply.

**The lint hooks.** Once, after cloning:

    pip install pre-commit
    scripts/install_git_hooks.sh

From then on every commit runs the hooks of `.pre-commit-config.yaml`
on the files it stages: python lint, spelling in the pages a reader
sees, the workflow files' mistakes and security holes, stray
whitespace. A hook that can fix what it finds fixes it and stops the
commit; `git add` the fix and commit again. What it only reports, fix
by hand. `pre-commit run --all-files` runs them all, which is what
ci's `lint` job does.

**Coverage.** `make coverage` (after `pip install coverage`) runs
every suite of `make check` on a build compiled for coverage and
prints the share of the C and the python lines the suites run, by
directory. ci's `coverage` workflow runs it on main after each
merge, not on a pull request, and puts the same table in its summary
(once the repository is public, Codecov keeps it over time); for a
pull request's own coverage, run `make coverage` locally. It reports
and never gates: a test that runs a new line is welcome, never
required.

**The website.** `make site` builds it into `build-site/site` from
the pages under `docs/` and the examples, in strict mode: a page that
does not build, or a link that does not resolve, fails it, and ci's
"build and check the website" runs the same. It needs the package's
`docs` and `plot` extras, which nothing else in the build does:
`python3 -m pip install -e ".[plot,docs]"` in the venv. `make
checksite` then runs the site's gates.

- [ ] Every commit is `Signed-off-by`.
- [ ] Every source file carries the uniform header
      (`scripts/gbheader.py`): its purpose in one line, who wrote it,
      where, and when, the copyright, the SPDX lines, and the
      `Provenance:` form of `CLEANROOM.md` sect. 3. `make headers`
      stamps it and the pre-commit hook keeps the months true to git
      (`scripts/install_git_hooks.sh` once after cloning); ci refuses
      a missing or stale one. A new file needs only a first comment
      line saying what it is for; the stamp does the rest. The
      `SPDX-License-Identifier` line is the licence statement; the
      eleven-line Apache notice that preceded it until 2026-10-12
      said the same thing and was dropped (the 2026-10-10 review,
      L22), so no file carries it and none should regain it.
- [ ] Every new dependency has an entry in
      `docs/design/dependency-policy.md` with SPDX and a one-line
      justification. GPL, AGPL, and LGPL are auto-rejected.
- [ ] The prior-Madagascar declaration above is in the PR body.
- [ ] A change to the public surface (the command line, the python
      API, the C library, or a file format) follows
      `docs/versioning.md`: what it needs of the next version
      number, and a release of warning before anything is removed.
- [ ] CI is green.

### 4a. Running the examples in place

Clean up with `gb clean --all` in each example directory before
running the repository's policy scripts: `scripts/check_no_m8r.py`
reads every file in the tree, binary outputs included, and after an
in-place run of the ten examples there were then it failed on 19 outputs whose random
bytes happened to spell an identifier it looks for.

**Opening the pull request.** The template asks for a description, a
Changelog (one bullet per change a user sees, opening with added,
changed, deprecated, removed, fixed or security; the `changelog` check
reads it) and a short checklist. Open it as a draft while it is not
done; add the `ready_for_review` label when it is. CodeRabbit, an AI
reviewer, summarises the change and comments on lines; answer it, or
ask it something by writing `@coderabbitai` in a comment. The
maintainer reviews and squashes it into one commit on main
(`docs/maintaining.md`).

## 5. Governance

`GOVERNANCE.md`: the two maintainers decide together, an ADR records
each decision about what the project is, and Aaron Girard decides
when they disagree (ADR 0071). A vulnerability is reported privately,
as `SECURITY.md` says; the use of the name and the artwork is in
`TRADEMARK.md`.

`AUTHORS` lists the authors of the software paper, the list of
`CITATION.cff`. A contributor joins both when the maintainers add
them to `CITATION.cff` at a release (ADR 0067, addendum of
2026-12-03). Every contributor is in the history of the repository
and in the notes of the release their work reached, and keeps the
copyright in what they wrote, licensed under Apache-2.0 (sect. 1).

## 6. Style

The tree is concise, modular, and aligned, so that a reader finds
the same shape everywhere.

- **Modularity.** No hardcoded paths or constants: supply a
  configuration file or command-line arguments with defaults, and
  encapsulate in functions and classes.
- **Naming.** `snake_case`, never camelCase. Short but descriptive:
  `pred` over `predicted`, `obsd` over `observed`, `xdat` over
  `x_data`. Function, class, and file names may run longer when
  clarity demands it.
- **Comments.** Few. A whole-line comment uses a doubled marker
  (`##` in python) and explains the block that follows; an inline
  comment uses a single marker and carries units first. Comment text
  is not capitalized.
- **Spacing.** Where statements are similar, column-align them: the
  `=` at the same column, inline comments starting at the same column.
  Docstrings carry an aligned `Args:` and `Returns:` block.

```python
## below is a complicated code block
base = 4
pwr  = 4
sol  = base ** pwr

xdat = df['wavelength']     # [um] wavelength axis of obsd data
```

- **Text.** No emojis and no em-dashes anywhere: code, comments,
  commit messages, documents. Rewrite with a comma, colon,
  parentheses, or two sentences. En-dashes in numeric ranges and
  compound names (`0.65--1.00`, `Rayleigh--Love`) are correct.
  Mathematics in Markdown or LaTeX is written in LaTeX.
- **Timestamps.** A living document keeps an `Updated ...` line near
  its top with the date, the time of day and the zone
  (`Updated 2026-09-18 20:55 MDT`), refreshed on every edit; addenda
  and dated entries carry the same. `HISTORY.md` keeps its own
  established format.
