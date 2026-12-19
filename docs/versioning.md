# Versioning

Updated 2026-12-15 21:52 MST

What a gabbro release promises, and what each part of its version
number says about the release before it. gabbro follows Semantic
Versioning 2.0.0 (<https://semver.org>): a version is
MAJOR.MINOR.PATCH. The first public release is 0.1.0. From 1.0.0 on,
the public surface of sect. 2 changes only as sect. 3 allows; until
then a minor release (0.2.0, 0.3.0) may change it, and the changelog,
the release's entry in `HISTORY.md`, names every such change. Sect. 8
records how that was ruled, what 1.0 is, and what a reader of 0.1.0
should know.

Ruled by the maintainer on 2026-11-06 (one version number, the core
only, and the recommendations of the phase 10 plan); this page is the
statement, and `docs/phase-10-handoff.md` sect. 3.1 item 1 the brief.

## 1. One number

One version numbers the `gb` command line, the `gabbro` python
package and `libgb` together. It is `GB_VERSION` in the public
header `<gb/version.h>` (`src/libgb/include/gb/version.h`), beside
`GB_VERSION_MAJOR`, `GB_VERSION_MINOR` and `GB_VERSION_PATCH`, which a
C program compares at compile time; `CMakeLists.txt` and
`python/gabbro/__init__.py` carry copies, and
`scripts/check_version.py` fails ci when a copy or one of the three
numbers drifts. `gb --version` and `gabbro.__version__` print it.

Between releases the main branch carries the next release's number
with `.dev0` on the end: 0.2.0.dev0 once 0.1.0 is tagged, with
`GB_VERSION_MINOR` 2 and cmake's copy 0.2.0, since cmake takes
numbers only. pip orders 0.2.0.dev0 before 0.2.0, a build of main
never prints a release's number, and the flow's warning tells a tool
of main from a package of a release. Every build of main prints the
same dev number, so a result made with one cites the commit, and the
sidecars' build digests tell two builds apart. A dev version carries
none of this page's promises; they begin at the release.
`CITATION.cff` and the clone lines of `docs/install.md` and
`docs/index.md` name the latest release meanwhile, the one a reader
can get and cite, and `scripts/check_version.py` holds them to it.
`scripts/set_version.py` writes every copy: the release's number
before its tag, the next dev number after it (`docs/maintaining.md`,
Each release). *Ruled by the maintainer on 2026-12-15, after main
had printed 0.1.0 for 338 commits past the tag.*

The cmake build makes a shared `libgb` beside the static one, and its
soname carries the major, as `src/libgb/CMakeLists.txt` sets it;
`cmake --install` places it, `make install` does not.

The formats keep numbers of their own: the tool schema
`gabbro.tool/1`, the provenance sidecar `gabbro.prov/1`, and the RSF
conventions of `docs/specs/rsf-v1.md`. A change that would give one of
them a new number (`gabbro.tool/2`, `gabbro.prov/2`) is a gabbro
major.

## 2. The public surface

Four surfaces are covered. Anything not named here is not (sect. 7).
The promise on them holds from 1.0.0 on. Until then they are the
surfaces whose changes a release names in the changelog (sect. 3).

### 2.1 The command line

- The tools in the registry (`gb list`), and for each one what its
  `tool.toml` declares: its name, its parameters (name, type,
  default), and the inputs it takes. `--describe` prints the same,
  in the form `docs/specs/gabbro-tool-1.md` specifies.
- The parameters every tool takes, declared once in
  `src/cli/universal.toml` (`input=`, `output=`, `--help`,
  `--version`, `--describe` and the rest).
- The `gb` verbs and their arguments: `list`, `doc`, `find`, and the
  flow verbs `plan`, `why`, `run`, `clean`, `status`, `cancel`,
  `resources`, `lineage`, `orphans` and `repro`. An option of a flow
  verb is its full name: the start of one (`--rem` for `--remove`) is
  refused, so that an option added later cannot change what a call
  already written means.
- Whether a call succeeds or fails, as its exit status reports it.

### 2.2 The python API

- `gabbro`: the names in its `__all__` (`open`, `create`, `Axis`,
  `RsfError`, `ToolError`, `__version__`). `ToolError`, the exception
  the tools' functions raise, is kept even though those functions are
  provisional (sect. 7).
- `gabbro.io`: the modules in its `__all__`, and in each the names the
  python API page documents (`docs/api/python.md`).
- `gabbro.flow`: the names in its `__all__`.
- `gabbro.plot`: `grey`, `wiggle` and `graph`.
- `gabbro.tools`: one function per registry tool, generated from its
  `tool.toml`, so it changes exactly when the tool's command line
  does (sect. 2.1).

A covered name keeps existing and its call keeps working: its
positional parameters keep their order, its keyword parameters keep
their names, and what it returns keeps its type.

### 2.3 The C library

The functions, types and constants that `libgb`'s public headers
declare, `<gb/error.h>`, `<gb/file.h>` and `<gb/version.h>`
(`docs/api/c.md` prints them). Within a major, a program compiled
against 1.x builds against any later 1.y unchanged (the API), and one
linked against the shared library runs against any later 1.y (the
ABI).

- **The functions** are those `src/libgb/libgb.sym` lists, one per
  line, each with the `gb_` prefix. The shared library exports them
  and nothing else; the static library also carries the internals the
  tools use, every one of them prefixed (the vendored fft's entry
  points are renamed by the build), so a program that links it meets
  no clash.
- **Opaque:** `gb_file`, held only through a pointer; its contents may
  change in any release.
- **Public, their layouts fixed for a major:** `gb_axis`,
  `gb_complex` and `gb_error`, with `GB_MAX_DIM` and `GB_ERR_MSG_MAX`.
- **Enums** (`gb_code`, `gb_format`, `gb_whence`, `gb_layout`) keep
  the values they state; a new one takes the next number, in a minor.

`scripts/check_abi.py` holds the list to the headers in the policy
gates, and both libraries to the list after every build in ci.

### 2.4 The file formats

- **RSF**, as `docs/specs/rsf-v1.md` specifies it: what gabbro writes
  stays readable by a reader written from that document, and what
  gabbro read it keeps reading.
- **The interchange conventions** of `rsf-v1.md` (the section of that
  name: the two added data formats, `epoch<i>`, `coord<i>`, and the
  metadata of another program). DASCore reads and writes them from
  that section alone, so within 1.x they only grow: a key or a format
  may be added, none is removed or given a new meaning. A change that
  would break a reader written from `rsf-v1.md` is a major.
- **The provenance sidecar** (`.prov.json`), as
  `docs/specs/gabbro-prov-1.md` specifies it, and **the tool schema**,
  as `docs/specs/gabbro-tool-1.md` does: a release may add a field,
  never remove or retype one. Anything more is a new schema number,
  and so a major (sect. 1).

## 3. What each number means

| | patch | minor | major |
|---|---|---|---|
| command line | fixes | a new tool, verb or parameter; a new optional input | a tool, verb or parameter removed or renamed; a parameter's type or default changed |
| python | fixes | a new name; a new keyword parameter with a default that keeps the old behaviour | a covered name removed or renamed; a parameter removed, renamed or reordered; a return type changed |
| C | fixes | a new function, type or constant | a symbol removed; a signature changed; the layout of a struct that is not opaque changed |
| formats | fixes | a new key, field or data format | a key, field or format removed or given a new meaning; a schema number bumped |
| results | a fix that brings a tool's output to its documented behaviour (sect. 4) | | a deliberate change to a default, or to what a tool computes |
| cached results | | an `ENGINE_VERSION` bump (sect. 5) | |
| deprecations | | a warning added (sect. 6) | the deprecated name removed |
| python versions | | one dropped, on the schedule of sect. 7 | |
| platforms | | one added | one of ADR 0007's dropped |

A release takes the highest number any of its changes needs.

The table holds from 1.0.0 on. Until then the major is 0, which in
Semantic Versioning says that the public surface may still change:
what the table calls a major may come in a minor release (0.1.z to
0.2.0), and the changelog, the release's entry in `HISTORY.md`, names
each such change. Anything else raises the patch or the minor as the
table says.

## 4. Results

A tool's output is not promised bit-identical from release to release:
compilers, platforms and the order of a sum all move the last bits
(`PLAN.md` sect. 5.5, numerical parity and not bit parity). What is
promised is what the tool's manual says it computes, held to an
independent reference in the test suite.

- A bug fix that brings a tool's output to its documented behaviour is
  a patch, even when the numbers move, and `HISTORY.md` records it.
- A deliberate change to a default, or to what a tool computes, is a
  major, even when it is an improvement.

## 5. Cached results

`ENGINE_VERSION` (`python/gabbro/flow/keys.py`) is part of every task
key the flow engine computes. Raising it makes every cached result
miss, so every task reruns once; no result is ever wrong because of
it. It may be raised in a minor release, and the release notes say so,
since the first run after an upgrade then takes as long as the first
run ever did.

## 6. Deprecation

This section holds from 1.0.0 on. Before it a minor release may remove
or rename a name of the public surface, and its entry in `HISTORY.md`
names each one (sect. 8).

Nothing on the public surface is removed without a release of warning.

1. A deprecation is made in a minor release, and warns where it is
   used: a python `DeprecationWarning`, a line on stderr from the
   tool, or a comment in the C header. The warning names the
   replacement, if there is one.
2. `HISTORY.md` records the deprecation, and the release notes carry
   it.
3. The deprecated name is removed only at the next major, and only
   when at least one released minor has carried the warning.

## 7. Not covered

- **Text meant for people**: the wording of `--help`, `gb list`,
  `gb doc`, the manuals and the error messages, and how a plot looks.
  A script that parses any of them should read `--describe` or the
  exit status instead.
- **Python names not listed in sect. 2.2**: any name with a leading
  underscore, and any module not named there, `gabbro.passive` among
  them. `run()` of each python-backed tool, which [the python
  API](api/python.md) documents under "Tools as functions", is
  provisional with it. A python-backed tool is a function first since
  ADR 0046's amendment of 2026-12-01, and the arguments of its `run()`
  follow the tool's page, but what `run()` returns, one store or the
  outputs by name, may still change, as `rayleigh`'s did when it
  gained `kernelout=`. A later release covers these functions; until
  then a release keeps each tool's command line (sect. 2.1).
- **The other repositories.** This page covers the core.
  `gabbro-passive` and the phase 11 siblings adopt it by reference
  when they reach their own 1.0.
- **Python versions.** gabbro follows the scientific python community's
  support window (SPEC 0, <https://scientific-python.org/specs/spec-0000/>):
  a python version may be dropped in a minor release once that window
  has passed it.
- **Platforms beyond ADR 0007's three** (`manylinux_2_28` x86-64 and
  aarch64, macOS arm64). Building elsewhere may work and is not
  promised; dropping one of the three needs a major.

*Ruled 2026-12-05 by the maintainer (recorded 2026-12-05 17:41 MST),
issue #307: `run()` of the python-backed tools of `gabbro.passive` is
provisional and not part of the promise of 1.0.0, for the reason the
second item above gives; sect. 2.2 lists `ToolError` with the other
names of the package's `__all__`.*

## 8. The first public release is 0.1.0

*Amended 2026-12-06 23:20 MST, the maintainer's ruling of 2026-12-06,
shortly after 23:00 MST, which replaces the ruling of 2026-12-03
recorded below.* The first public release is 0.1.0, in his words "set
release number to 0.1". The number was ruled three times: 0.1.0 on
2026-11-29, 1.0.0 on 2026-12-03, and 0.1.0 again on 2026-12-06.

- Until 1.0.0 the public surface of sect. 2 may change in a minor
  release, and the changelog names each such change (sect. 3). From
  1.0.0 on the promise of sect. 2 and sect. 3 holds.
- 1.0 is the release of the Seismica paper, with the Rust core and
  the redesign of the tools.
- What the records of before 2026-12-06 call 1.1 is 0.2.0, and what
  they call 2.0 is 1.0.
- The five conditions of issue #99 stay as the record below gives
  them, and the three it names as not met are for a reader of 0.1.0
  to know, as they were for a reader of 1.0.0.

The entry of each release in `HISTORY.md` names the defects known and
not fixed on its day.

### The ruling of 2026-12-03, replaced on 2026-12-06

This is the record of what was ruled then, kept as it was written.

Ruled by the maintainer on 2026-12-03: the first public release is
1.0.0, and this page's promise holds from it.

He had ruled on 2026-11-29 that it would be 0.1.0, a release that
promised nothing, with 1.0.0 to follow on five conditions (issue #99
keeps them): every tool family audited once and every finding of a
wrong result closed; the rulings that change a tool's behaviour made
and merged; three people outside the project through a real workflow
from a public release; two public releases in a row with no breaking
change; and the Kilauea workflow rerun end to end on a tagged
release. On that day 20 of the 88 tools were two weeks old, and the
first audit of one family of tools had found four that gave wrong
numbers.

Two things on this page are why he ruled again:

- By sect. 3 and sect. 4, a fix that brings a tool's output to its
  documented behaviour is a patch, even when the numbers move. What
  the audits still find is therefore fixed in a 1.0.z, and no major
  is spent on it.
- A deliberate change to a default, or to what a tool computes, is a
  major, and so is a tool, a parameter or a function of `libgb`
  removed or renamed. He is ready to make one when it is needed, and
  a new core written in Rust (issue #188) is ruled to be the work of
  2.0.

The conditions were not all met on the day, and a reader of 1.0.0
should know which:

- the audit of the tool families (issue #79) was not finished, so a
  tool that no audit has reached may still hold a wrong result;
- no one outside the project had yet run a workflow from a public
  release;
- the Kilauea workflow did not yet rerun end to end.
