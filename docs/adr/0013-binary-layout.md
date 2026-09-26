# ADR 0013: Where a binary goes: pack, the GB_DATAPATH mirror, and nothing else

**Status:** accepted
**Date:** 2026-09-02
**Deciders:** aaronjgirard
**Related:** `docs/specs/rsf-v1.md` (the reference's `DATAPATH`
behaviour), ADR 0006, ADR 0009, `docs/getting-started.md` (the
layout table), PLAN.md sect. 5.2, sect. 6.4

Updated 2026-09-26 10:59 MDT

## Context

An rsf file is a header and a binary, and `in=` says where the
binary is. The reference writer places a named output's binary
under `DATAPATH` with an invented name, mirrors the working
directory beneath it, and does the same for every stage of a pipe,
which nothing ever deletes. Years of that produced a scratch full
of `sfwindow349tgiuj5g` files whose headers are gone, and no way
to tell which. Our writer until now followed `DATAPATH` flatly for
named outputs and packed pipes; the flow engine cleared `DATAPATH`
and packed pipeline outputs but split single-tool ones. Two
packages sharing one variable also meant a Madagascar shell quietly
steered gabbro binaries into the Madagascar scratch.

Three requirements were stated. A binary on scratch must name the
header it belongs to, and vice versa, so an orphan is findable. The
two packages must coexist and each must also work alone. A
self-contained file must be one option away, without the
reference's `datapath=stdin` idiom.

## Decision

One rule, in every writer (the C tools, `rsf.create`, the flow
engine), with one knob and one variable:

| output | `pack=` | `GB_DATAPATH` | result |
|---|---|---|---|
| a pipe or a terminal | ignored | ignored | packed |
| named file or redirect | `y` | ignored | packed |
| named file or redirect | unset or `n` | set | header there, binary in the mirror |
| named file or redirect | unset or `n` | unset | refused |
| named file or redirect | `binary=beside` | ignored | `<name>@` beside, with a warning |

- **Pipes pack.** A pipe has no name to place a binary by. This is
  what removes the reference's orphan class entirely.
- **A redirect is a named output.** The writer resolves stdout
  through `/proc/self/fd` (Linux) or `F_GETPATH` (macOS), the same
  recovery the reader already used for stdin.
- **The mirror** under `GB_DATAPATH` is `<root>/myhome/<rest>/<name>@`
  for a header under the user's home and `<root>/<real absolute
  dir>/<name>@` elsewhere. Home is the passwd entry; the header's
  directory is `realpath`'d; the root is created and resolved; `in=`
  records the absolute result. Names are the header's own plus `@`,
  never random. gabbro adds no user segment: the root is the user's
  own (`/scratch/$USER/gabbro` is the documented preference).
- **The mirror is invertible, and that is the point.** From a
  binary's path under the root the header's path follows exactly
  (`myhome` undoes through the passwd entry, everything else is the
  absolute path). Mount names such as `/beegfs` are kept, not
  stripped: dropping them would make the inverse ambiguous, and the
  inverse is what `gb orphans` runs. The site-specific ugliness of
  a real path is the price of an exact answer to "where is my
  binary" and "what is orphaned".
- **`gb orphans`** walks the root, inverts every `<name>@`, and
  reports `orphan` (header gone), `detached` (header exists but its
  `in=` names another binary), `misplaced` (a header or sidecar
  living under the root), and `foreign` (anything else), with sizes.
  `--remove` deletes the orphan and detached binaries and nothing
  else. No flow file. Together with `gbin` (one file's `in=`) and
  `gb lineage` (how a file was made) this is the recovery kit the
  layout exists to make possible.
- **Work never lives under the root.** A header written inside
  `GB_DATAPATH` is placed by the same rule, and the writer attaches a
  caution the cli prints on stderr: binaries live there, work does
  not, and scratch is purged.
- **`GB_DATAPATH` is the only variable read**, and it must be
  absolute. `DATAPATH` is Madagascar's and is never consulted, so a
  machine with only one package installed needs only its own
  variable, and a machine with both keeps the trees apart.
- **Nothing set refuses.** A named output with no `GB_DATAPATH` and
  no `pack=y` is an error naming both, never a silent beside-the-
  header write.
- **`binary=beside`** is the one escape, universal like `pack=`,
  and warns that a packed file is better when the pair travels
  together.
- **The flow engine** passes `pack=y` or `pack=n` to the last stage
  of every task (`f.pack`, default `True`; per task `pack=`), so a
  pipeline and a single-tool task lay out identically; hashing and
  `gb clean` follow `in=`. The engine no longer touches `DATAPATH`.
  `GB_DATAPATH` leaves the key allowlist: it moves bytes and cannot
  change them. The engine only speaks `pack=` to a tool whose
  `--describe` declares it.
- **Terminology.** `<name>@` is the binary. `<name>.prov.json` is
  the provenance sidecar, "sidecar" for short, always beside the
  header. "Payload" is retired throughout.

## Consequences

- A binary found on scratch reads as a path to its header, and
  `gb orphans` does the reading for every binary at once.
- A header in a project directory carries an absolute `in=` when
  split. Move the project and the header still finds its binary
  until scratch is purged; move it to another machine and `pack=y`
  or a re-run is the answer. The self-contained file is one option
  away by design.
- `myhome` is a reserved first segment under the root. A header under
  the user's home produces it, and so would a header under a real
  top-level directory of that name (`/myhome/x.rsf`), whose mirror
  the inverse would read back as `$HOME/x.rsf`: that one path is the
  ambiguity, documented rather than prevented (the first review of
  2026-09-25, sect. 5); no site with a `/myhome` is known.
- Every test harness that writes a named output sets a scratch
  `GB_DATAPATH`; the synthetic corpus asks for `binary='beside'`
  because the golden texts pin `in="<name>@"`.
- The reference's reader follows `in=`, so every layout here reads
  on both sides. Verified in the smoke suite and by hand on Wendian.

## Amendment, 2026-09-25: a renamed header's binary is not an orphan

`mv a.rsf b.rsf` keeps `in="a.rsf@"` inside `b.rsf`, so the binary
at the mirror of `a.rsf` is in use at the wrong mirror path. The
walk inverted the path only and called it an orphan, and `--remove`
deleted it on the documented rename route (review 2026-09-25, 4.1).
`gb orphans` now consults the headers beside the inverted path: a
binary one of them names is reported `renamed`, with that header,
and is never removed. `--remove` still deletes orphan and detached
binaries and nothing else; what changed is that a renamed header's
binary is neither.

## Amendment, 2026-09-26 10:59 MDT: `--remove` reads every header first, and deletes only with `--yes`

The 2026-09-25 amendment looked for a claimant only in the directory
the mirror inverts to. A split header moved to another directory
(`mv a/x.rsf b/x.rsf`) keeps its absolute `in=` and reads its
binary, yet the walk called that binary an orphan and `--remove`
deleted it, the data loss of 2026-09-25 one directory over (review
2026-09-26, E14). Ruled by the maintainer
(`docs/design/critic-review-2026-09-26.md` sect. 9a item 2):
`gb orphans --remove` first reads every header under the current
working tree, recognised by its structure (ADR 0026) wherever it sits
and whatever its name, dot-directories included, and collects every
binary an `in=` names; a stale binary any readable header names is
kept and reported with that header. What is left is printed as what
would go, and nothing is deleted: `--remove` alone is a dry run, and
`--remove --yes` deletes exactly that list. `--yes` without `--remove`
is refused. The plain report classifies as before, the mirror's
view, and its closing line names the dry run; the header index is
consulted before anything is removed.
