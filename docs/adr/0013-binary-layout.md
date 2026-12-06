# ADR 0013: Where a binary goes: pack, the GB_DATAPATH mirror, and nothing else

**Status:** accepted
**Date:** 2026-09-02
**Deciders:** aaronjgirard
**Related:** `docs/specs/rsf-v1.md` (the reference's `DATAPATH`
behaviour), ADR 0006, ADR 0009, `docs/getting-started.md` (the
layout table), PLAN.md sect. 5.2, sect. 6.4

Updated 2026-12-06 01:32 MST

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
| a pipe or a terminal | ignored | ignored | packed (a terminal: the header alone; amended 2026-12-06, below) |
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
  dir>/<name>@` elsewhere, where a first component `myhome` (alone or
  followed by underscores) takes one underscore more (amended
  2026-12-02, below). Home is the passwd entry's home, `realpath`'d,
  and there is none with no entry, an empty home or one `realpath`
  cannot resolve (amended 2026-12-03 10:56 MST, below); the header's
  directory is `realpath`'d; the root is created and resolved; `in=`
  records the absolute result. Names are the header's own plus `@`,
  never random. gabbro adds no user segment: the root is the user's
  own (`/scratch/$USER/gabbro` is the documented preference).
- **The mirror is invertible, and that is the point.** From a
  binary's path under the root the header's path follows exactly
  (`myhome` undoes through the passwd entry, a first component
  `myhome_`, `myhome__` and so on loses one underscore, and everything
  else is the absolute path; amended 2026-12-03, below). With no home
  a binary under `myhome` reads back to no header, and `gb orphans`
  reports it `unreadable` and never removes it (amended 2026-12-03
  10:56 MST, below). Mount names
  such as `/beegfs` are kept, not
  stripped: dropping them would make the inverse ambiguous, and the
  inverse is what `gb orphans` runs. The site-specific ugliness of
  a real path is the price of an exact answer to "where is my
  binary" and "what is orphaned".
- **`gb orphans`** walks the root, inverts every `<name>@`, and
  reports `orphan` (header gone), `detached` (header exists but its
  `in=` names another binary), `misplaced` (a header or sidecar
  living under the root), and `foreign` (anything else, a `<name>@`
  that is a symbolic link among them; amended 2026-12-04 17:46 MST,
  below), with sizes. `--remove` deletes the orphan and detached
  binaries and nothing else. No flow file. Together with `gbin` (one
  file's `in=`) and `gb lineage` (how a file was made) this is the
  recovery kit the layout exists to make possible.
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
- `myhome` is a reserved first segment under the root, and only a
  header under the user's home produces it. A header under a real
  top-level directory of that name (`/myhome/x.rsf`) produced it too,
  and the inverse read its mirror back as `$HOME/x.rsf`: that one path
  was the ambiguity, documented rather than prevented (the first
  review of 2026-09-25, sect. 5), until the amendment of 2026-12-02
  below gave it `myhome_/x.rsf@`; no site with a `/myhome` is known.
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

## Amendment, 2026-12-02 23:13 MST: a real top-level `/myhome` has a place of its own

The mirror wrote a directory under the home as `<root>/myhome/<rest>`
and any other as `<root><its absolute path>`, so `$HOME/x` and a real
top-level `/myhome/x` met at `<root>/myhome/x`, and the inverse that
`gb orphans` runs read the second's binaries as the first's (the
outside review of 2026-12-01, issue #174). The consequence above
documented that and did not prevent it. Now a directory outside the
home whose first component is `myhome`, alone or followed by
underscores, takes one underscore more there: `/myhome/x` mirrors to
`<root>/myhome_/x`, `/myhome_/x` to `<root>/myhome__/x`, and so on, and
the inverse takes the underscore off. The chain is the least a rule
without collisions can move: whatever place `/myhome` takes is today
the mirror of another directory outside the home, which then needs a
place of its own, and each underscore gives the next one. Every other
directory, the home and everything under it included, mirrors exactly
where it did, so a binary written before this moves only when its
header is in such a directory, and none is known.
`src/libgb/file.c` (`gb_mirror_path`) and `python/gabbro/datapath.py`
(`place`, `invert`) state the rule, and `src/libgb/tests/test_file.c`
and `tests/flow/test_recovery.py` hold the two to one table of paths,
with a home the test sets.

## Amendment, 2026-12-03 00:12 MST: the inverse as amended, a home of `/`, and what the rule does not promise

Three things the amendment of 2026-12-02 left out, found in the review
of that fix (issue #174).

**The inverse.** The Decision's bullet on the inverse still said that
everything outside the home inverts to its absolute path, which that
amendment had made untrue: a first component `myhome_`, `myhome__` and
so on loses one underscore on the way back. The bullet now says so.

**A home of `/`.** The C writer takes a directory to be under the home
when it is the home or has a slash after it, so a passwd home of `/`
holds only `/` itself, and `/x` mirrors to `<root>/x`. The python
writer took every directory to be under `/` and wrote
`<root>/myhome/x`, so the two writers put one header's binary in two
places; that predates the amendment of 2026-12-02. `place` now asks
what C asks, and both tables hold the two writers to rows with a home
of `/`. Only binaries the python writer makes for a user whose home is
`/` move, and the inverse reads the old place and the new one back to
the same header, since `<root>/myhome/x` under a home of `/` is `/x`
either way.

**What the rule does not promise.** A binary written before 2026-12-02
under `<root>/myhome_`, `<root>/myhome__` and so on belongs to a header
in a real top-level directory of that name, and the inverse now reads
it as the header one underscore shorter. `gb orphans` then reports it
`orphan`, or `detached` when that shorter header exists and names
another binary, and `--remove` keeps it only when its real header is
under the working tree it reads first (the amendment of 2026-09-26). A
header in such a directory, written again, goes to its new place and
leaves the old binary to `gb orphans`; and where both `/myhome` and
`/myhome_` hold split headers, a new binary of the first is written
where an old binary of the second is. No such directory is known.
Separately, "no two directories share a place" holds on a root that
tells names apart as the headers' own filesystem does. A root that
folds case, as macOS formats APFS by default, holds `/data/A` and
`/data/a` in one place, as it always did, and likewise a top-level
`/MYHOME/x` (any spelling but the lowercase tag) and `$HOME/x`. The tag
is matched in lowercase only, so no directory moves for case; the
parallel filesystems of a cluster's scratch tell case apart.

## Amendment, 2026-12-03 10:56 MST: no home, where the C writer finds none

The C writer takes the home from the passwd entry and resolves it with
`realpath` (`src/libgb/file.c`, `plan_mirror`), so with no entry (a
container run with `--user 12345`, say), an entry whose home is empty,
or a home `realpath` cannot resolve, there is no home, and every
directory mirrors to `<root>/<real absolute dir>/<name>@`. The python
writer did not ask the same (issue #219). With no entry
`datapath.home` raised `KeyError`, so a split `rsf.create`, the
python-backed tools that write through it (`gb convert`, say) and
`gb orphans` ended in a traceback; it took an empty home for the
working directory, so a header there went to `<root>/myhome/<name>@`
where C puts it at `<root>/<real absolute dir>/<name>@`; and it kept a
home that does not exist as given. `home` now asks what C asks and
finds no home in all three cases; the rule already took no home (both
tables of the mirror carry rows with none). A user whose home
resolves sees nothing move, and a home that does not exist holds no
directory, so nothing moves for it either. Only binaries the python
writer made for an entry whose home is empty, of headers in or under
its working directory, move, to where C put them all along; with no
entry python wrote no split output at all.

With no home a binary under `<root>/myhome` reads back to no header,
since `myhome` undoes through the home, and its header may exist under
the home of the entry that wrote it. `datapath.invert` refuses it with
a `ValueError` (`NoHome`), which `gb repro` passes over as it passes
over the inverse's other refusals, and `gb orphans` reports it
`unreadable`, with no header, among the other files. It is never
stale, so `--remove` never lists it and `--remove --yes` never deletes
it, whatever headers the working tree holds. Before, an empty home or
one that does not exist read it as an orphan of a header under the
working directory or under the missing home, and `--remove --yes`
deleted it unless a header under the working tree named it (the
amendment of 2026-09-26). `tests/flow/test_recovery.py` asks `home`
itself, and `gb orphans`, with the passwd entry replaced.

## Amendment, 2026-12-04 17:46 MST: a `<name>@` that is a symbolic link is foreign

Both writers refuse to write a binary through a symbolic link at its
name, since such a link was put there by someone else
(`src/libgb/file.c`, `gb_flush_header`; `python/gabbro/io/rsf.py`,
`RsfWriter._map_binary`), so a `<name>@` under the root that is a link
is no binary gabbro made. `datapath.invert` resolved the binary's path
before it took it relative to the root, which followed such a link to
its target. A link to a file outside the root, or a dangling one whose
target path is outside it, then ended `gb orphans`, its `--json` and
its `--remove` in a `ValueError` traceback before a line was printed
(issue #327). A link to a binary under the root read back as its
target: it was reported under the target's header with the target's
status, and `--remove --yes` deleted the link whenever the target was
stale, even where a live header's `in=` named the link (issue #339).

`invert` now reads a binary by its own path: its directory is
resolved and its name is kept, so a link reads back to the header its
own path names; `gb repro`, the other caller, reads a link in the
mirror of its scratch tree the same way, and removes only the link.
`gb orphans` reports a `<name>@` that is a symbolic
link `foreign`, with no header, before it inverts anything, wherever
the link points. It is never stale, so `--remove` never lists it and
`--remove --yes` never deletes it or what it points at. A target under
the root is reported and removed by its own path where the walk finds
it, as on a root with no link, and `--remove` keeps it when a header
under the working tree names it, through the link or not (the
amendment of 2026-09-26). A root with no `<name>@` link reports as it
did, to the byte. `tests/flow/test_recovery.py` plants links to a
binary in place, to an orphan a live header reads through the link,
to a file outside the root and to nothing.

## Amendment, 2026-12-05 23:27 MST: `--remove` names the directories it read, and `--read DIR` adds to them

The 2026-09-26 amendment reads the headers under the current working
tree and no others. After a whole project is moved (`mv proj
proj_moved`) every split header in it keeps its absolute `in=` and
reads its binary, the mirror calls every one of those binaries an
orphan, and a `gb orphans --remove` run from a directory that does not
hold `proj_moved` listed them all to go; `--remove --yes` there
deleted them, the data loss of 2026-09-26 one directory over again,
and the one hint in the listing was the line `read 0 header(s) under
<directory> for their in=` (the new-user trial of 2026-12-03, issue
#239). Ruled by the maintainer (2026-12-05 22:43 MST, on issue #239):
the current directory is read as before, and `--read DIR`, given once
per directory, adds a directory whose headers are read the same way,
so `gb orphans --remove --read proj_moved` keeps the moved project's
binaries wherever it is run from. The listing names every directory
read, one line each, as it named the one before. Where it lists a
binary to go it also says, in one sentence that names those
directories again, that a header moved outside them still needs its
binary and that `--read DIR` reads the headers under `DIR` as well:
after the last binary listed in the dry run, just above the line that
counts them, where it is read before `--yes` is typed, and before the
first removal under `--yes`. Nothing that ran before is refused, and
`--remove --yes` deletes exactly what the dry run lists, as it did:
for a header in a directory that was not read the sentence is the
whole of the protection, so after a project is moved the command is
run from a directory that holds it, or with `--read`. `--read` without
`--remove` is refused as `--yes` without it is, and a `DIR` that is
not a directory is refused before anything is listed or removed. A
listing with nothing to go reads as it did, to the byte. `--read` is
not `--headers DIR`, which asks the reverse question and removes
nothing (issue #305). `tests/flow/test_recovery.py` moves two
directories that hold split files and runs `--remove` from a sibling
directory with neither named, with one, and with both.

## Amendment, 2026-12-06 01:32 MST: a terminal gets the header alone

The table's first row packed a pipe and a terminal alike, so a tool
whose redirect was forgotten, or a pipeline that ended without one,
wrote its header and then the binary to the screen: 400,000 bytes
that are not text for `gbspike n1=1000 n2=100`, at exit 0 and without
a word (the new-user trial of 2026-12-03, issue #266). A terminal
cannot keep a binary as data, and raw bytes can leave it in another
character set. Ruled by the maintainer on 2026-12-05 22:43 MST, for
release 1.1: when the output is a terminal the header alone is
written, and the bytes held back are counted.

A pipe packs as before. A writer whose stream is a terminal, the
standard output or a terminal named as the output (`out=/dev/stdout`
at a prompt, `/dev/tty`), writes the header text and nothing after it:
no blank line, no separator, no binary. Every write of the binary
succeeds and is counted, the exit status is the tool's own, and on
exit 0 the tool says one line on stderr with the count and the two
ways to keep the bytes, a redirect or `out=`. An `ascii_float` output
(`gbdd form=ascii`) is text, which a terminal shows as numbers, and is
written whole as a pipe receives it. A named output, a redirect and a
pipe are untouched, to the byte.

libgb prints nothing, so the C writer holds a binary back only for a
caller that will say so: `gb_hold_terminal(f, &held)`
(`src/libgb/file.c`) answers whether the handle's stream is a terminal
and, when it is, counts into the caller's `held` what the writes hold
back. The tool layer makes the call for every output in `gbcli_stamp`,
where it already prints the writer's placement note, and the launcher
prints the line through `gbcli_held_note` when the tool returns
(`src/cli/gbcli.c`, `src/cli/main.c`). A program that uses libgb
without that call writes to a terminal as it did. The python writer
(`python/gabbro/io/rsf.py`, `RsfWriter`) takes a path, so its terminal
is a path that names one: it writes the header alone, keeps the count
in `held`, warns with an `RsfLayoutWarning`, makes no binary under
`GB_DATAPATH` for it (it mirrored one there before, or failed on a
seek with `pack=True`), and a block that fails no longer tries to
unlink the device. The smoke suite (`src/cli/tests/tools_smoke.sh`)
and `tests/io/crosscheck.py` hold both writers to this on a
pseudo-terminal.
