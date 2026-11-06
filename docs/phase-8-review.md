# Phase 8 review: closed 2026-10-30

Updated 2026-10-30 23:40 MDT

**Phase 8 closed on 2026-10-30 by the maintainer's ruling (sect. 2.3).**
`PLAN.md` sect. 8 asks that the exit criterion be demonstrably met
and that a human review it. Two of its three clauses are met and
held by ci on every push; the third needed three people who are not
us, of whom one ran (T1) and two were waived.
Its first words, which asked for an install path the project's
packaging does not provide, were amended on 2026-09-27 (sect. 2.1). This file says where
each clause stands, what the phase produced, and what closing it
takes. `docs/phase-8-progress.md` is the running record it is drawn
from.

*Refreshed 2026-10-13 21:05 MDT: the outside review of 2026-10-10 reproduced every
number in this file and called its caveats the right ones, correcting
one count (gabbro-passive has three tools; its `tools/README.md` made
some listings say four). The three stops it asked to fix before the
first tester sits down are on `main`: the python floor stated (U1),
an example that needs an optional package skipping out loud with the
examples page carrying a complete install block (P4), and a Building
section in the sibling's README (G7)
(`docs/design/reviews/2026-10-10-outside-review-response.md`).
That review's sect. 10 is offered as material for the human review of
sect. 7. Nothing else about the exit has changed: two clauses met, the
testers' clause open.*

*Refreshed 2026-10-20 23:04 MDT: the outside review of 2026-10-15 (Nicholas
Dorogy; `docs/design/reviews/2026-10-15-outside-review-response.md`)
ran the README to the plotted shot gather and reported that it works
with no outside help. Its quick-start findings are fixed on `main`:
a laptop datapath beside `/scratch` (N1), the empty file a refused
redirect leaves (N2), which path prints which error message (N3), and
what `--help` prints (N4). The counts in sects. 1, 3 and 5 are
brought to the trees of 2026-10-20. Two clauses are met; the testers'
clause is open, with T1 counted by the maintainer's ruling (sect. 2.3)
and two testers to go.*

*Refreshed 2026-10-30 23:40 MDT: closed. The maintainer's ruling of 2026-10-30,
asked what skipping T2 and T3 would mean and told: the clause's purpose
was to find the stops a newcomer hits before the public does; T1 found
four (N1 to N4) and they are fixed on `main`; the two further passes
are waived, and the public site (phase 9, when the maintainer makes it
public) takes their place as the source of that signal, at the cost
of users meeting any remaining stop in public. The clause is read as
met, `PLAN.md` sect. 8 carries a dated amendment, and the human review
the plan asks for is the maintainer's reading of this file on the same
day. Phase 10 opens with `docs/phase-10-handoff.md`, and phase 11
beside it (ADR 0070).*

## 1. The exit, in three clauses

| clause | verdict | evidence |
|---|---|---|
| a new user with no seismic background goes from a source checkout built with `make` to a windowed, filtered, plotted shot gather in 20 minutes, tested on three real humans who are not us (amended 2026-09-27; it read "from `pip install gabbro`") | **met by ruling** | sect. 2.3: T1 counted 2026-10-20, T2 and T3 waived 2026-10-30 |
| every `[[example]]` in every `tool.toml` passes in ci | **met** | 140 in the core's 68 tools and 9 in gabbro-passive's 4, none failing; the core's ci step "every documented example runs and prints what it says" on each of its four platform legs (run 39485612326 on `8608a8f`, green), and gabbro-passive's "the examples run" (run 39543078926 on `d4e86ae`, green) |
| the doc coverage gate is at 100% | **met** | `scripts/check_docs.py`: "68 tools documented: summary, description, usage, inputs, examples, every parameter", and the same for gabbro-passive's 4; ci's "every tool is documented" |

## 2. The first clause

### 2.1 What `pip install gabbro` gives, and the ruling

ADR 0009 and the phase 1 review (sect. 3.4) made the python
distribution one pure wheel, `py3-none-any`, numpy its only
dependency, and left the C tools a separate artefact built with
`make`; `pyproject.toml` says so at its top. `PLAN.md` sect. 7 had
planned compiled wheels (scikit-build-core, cibuildwheel), and the
phase 1 exit's "wheel builds on three platforms" was met by the one
universal wheel instead. The name is registered and nothing is
published: PyPI and conda-forge are phase 10's.

So `pip install gabbro` installs `gabbro.io`, `gabbro.plot` (with the
`[plot]` extra) and the flow engine, and no `gb`, no `window` and no
`bandpass`: from it alone the gather can be read and plotted but not
windowed or filtered. The clause's first words describe a path that
does not exist. That is the maintainer's to settle, one of two ways.
First, amend the clause to the path every tutorial assumes, "from a
source checkout (`make`, `docs/getting-started.md`)", and the testers
can begin now. Second, keep `pip install gabbro` and make it true with
compiled wheels carrying `gb` and its links, which reverses the phase
1 ruling and brings phase 10's packaging forward. We recommended the
first.

**Ruled 2026-09-27 13:55 MDT**, the maintainer: "It is ok to require the
make." A user of the tools needs the C code built for their machine,
and on a card the CUDA backends built against its toolkit, which a
wheel would carry badly; `pip` stays what ADR 0009 made it, the way
the python package and its numpy and matplotlib reach an environment.
`PLAN.md` sect. 8 now reads "from a source checkout built with
`make`", with a dated note.

### 2.2 The documented path, rehearsed

On 2026-09-27 the path was rehearsed on a four-core Linux container
from a fresh clone and a fresh `venv`: `pip install -e ".[plot]"` in
13 s, `make -j4` in 5 s, and in `examples/shot_gather`, `gb plan
--tree`, `gb run` (11 tasks), `python3 check.py` (every claim ok) and
`gb repro` (11 of 11 reproduced) in 2 s, `shot.png` holding the
windowed gather and its filtered version. The machine's share of the
20 minutes is under a minute; the rest is reading, which is what the
testers measure. The rehearsal found two gaps, both fixed: neither
`README.md` nor `docs/getting-started.md` pointed to the examples; and
`examples/README.md` named numpy and matplotlib without saying how to
install them, where a bare `pip install` is refused by the system
python of some distributions. It now installs them in a `venv`, and
its block was run verbatim from a fresh clone.

### 2.3 The testers

`docs/phase-8-user-test.md` is the protocol and the sheet: who
counts, what a tester is given (the repository and one instruction),
the clock and its three milestones, what the observer records, and a
run that needed the observer's help not counting. It holds no names.
T1 is the outside review of 2026-10-15, counted by the maintainer's
ruling of 2026-10-20 23:04 MDT. It reached the plotted gather unaided but ran
outside the protocol, with no observer and no clock, so its row in
sect. 5 of the protocol records what the review reported and leaves
the minutes unrecorded. T2 and T3 have not run.

**Ruled 2026-10-30 23:40 MDT, the maintainer: T2 and T3 are waived.**
The reasoning is in the refresh note at the head of this file. The
protocol in `docs/phase-8-user-test.md` stays as written for anyone
who wants to run it later; its T2 and T3 rows record the waiver.

## 3. What the phase produced

| deliverable | where | how it is kept true |
|---|---|---|
| five tutorials | `docs/tutorials/` | `make tutorials` runs every marked block in order, 389 checks on 2026-10-13 (385 when this was written); tutorial 3 against a stubbed scheduler in ci and against a real SLURM on Wendian (2026-09-27, e2a7016) |
| the guide | `docs/guide/`: the data model, axis ordering, the rebuild model and `gb why`, resources and executors, provenance and `gb repro` | the same runner; axis ordering is taught in tutorial 1, on the data-model page and on its own page, and for the C loop order in tutorial 4 |
| the migration guide | `docs/migrating/from-madagascar.md` | written from `PLAN.md` sect. 5.4's names and our own examples only, linking to ahay.org for anything about the other package; its table maps 52 names |
| at least ten reproducible examples, nightly | `examples/` (10) and gabbro-passive's `examples/` (4, wa_dnr the first) | `scripts/test_examples.py --flows`: each runs, passes its own `check.py`, and reproduces bit for bit under `gb repro`; on every push, and nightly in both repositories, whose first nightly runs on 2026-09-27 were green |
| ADRs backfilled for phases 0 to 7 | `docs/adr/0022` to `0065`, from `docs/adr/backfill-2026-09-26.md` | the inventory states for every decision found the ADR that records it or why none does; ADR 0066 records a D item ruled since |
| a paper draft | `docs/paper/`, the JOSS form | a draft for the maintainers; the maintainer's Seismica report is written outside the repository |

The passive chain on open data is `gabbro-passive/examples/wa_dnr`,
cut to 192 windows by 8 stations so that ci runs it in about a minute
(34 s for `gb run`, 72 s with `gb repro`); it claims its picks and its
map within tolerance of the synthetic's known curve from 0.5 to 5 Hz,
and held on three seeds. The WA DNR data carries its DOI in October
2026, and the example's `README.md` takes it then.

*Corrected 2026-10-09 15:25 MDT: the chain in ci runs on a synthetic dataset shaped
like the WA DNR array, not on open data. The real data will be public
as soon as its links are up (the maintainer, as principal
investigator, 2026-10-09).*

## 4. What had to be repaired along the way

Two reviews ran during the phase. The external review of 2026-09-25
(`docs/design/critic-review-2026-09-25.md`) and the internal review of
2026-09-26 (`docs/design/critic-review-2026-09-26.md`, five
sub-reviewers, 127 finding scripts) were triaged, and the maintainer
ruled on 39 items, each recorded in its sect. 9 as landed or as no
change. On 2026-09-27 all 127
finding scripts exit 0 against `main`, the last of them, `n07`, since
rulings 33 and 34 (ADR 0066).

## 5. Caveats

- The migration guide's clean-room gate is weaker than `PLAN.md`
  sect. 7.5.3 gate 10 asks: `scripts/check_no_m8r.py` exempts `docs/`,
  since a check for lifted phrasing needs the text it would compare
  against, which the clean room forbids reading. The guide was written
  to the rule; the gate does not prove it. The maintainer's.
- The two nightlies have each run once. A nightly is evidence over
  nights, and there has been one.
  *By 2026-10-13 21:05 MDT: 17 nights in each repository since 2026-09-27, 16
  green in each; the core's of 2026-10-01 failed and gabbro-passive's
  of 2026-10-07 did not finish.*
  *By 2026-10-20 22:55 MDT: 24 nights in each repository. The core's 22 are
  green; its failures are 2026-10-01 and 2026-10-15, the second the
  macOS runner unable to reach PyPI to install numpy. gabbro-passive's
  23 are green; the one of 2026-10-07 never finished.*
- The rehearsal of sect. 2.2 is an agent on a container, which says
  the path runs and nothing about how long a person takes to read it.
- `PLAN.md` sect. 7.5.5 ends with "every doc page carries a 'last
  verified against version X' stamp, emitted by the build". Nothing
  emits one: the pages carry an `Updated` time, and the checks that
  verify them (`make tutorials`, the example gate, `make checkdocs`)
  record nothing on the page. The build that renders pages is phase
  9's site, where each page can be stamped with the commit its checks
  last passed on; the exit does not name it, so it does not block.
- The paper draft's results paragraph (`docs/paper/paper.md`, after
  the WA DNR run) was rewritten on 2026-09-27 14:05 MDT at the maintainer's
  request, to the cycle slips, the near-field bias and ADR 0066's
  fixes (2.7 percent on the 64-window synthetic). Its body is now
  1750 words, JOSS's ceiling, so anything added needs a cut.

## 6. Carried into phase 9, none blocking

- From the handoff's sect. 7, still open: `tomography-v1.md` D7 (and
  the records' disagreement on whether it was ruled);
  `surface-wave-v1.md` D6 and D7; `xcorr-v1.md` sect. 11 item 6; the
  authorship offers of `docs/design/authorship-offers.md`, owed and
  the maintainer's to send; the `oracle/` decks; and the unopened
  `gabbro-inversion` and modelling bridge.
- From the progress log's notes: `ellipticity`'s placement in
  gabbro-passive against `PLAN.md` sect. 5.4; `CLA/README.md`'s review
  rule against `CONTRIBUTING.md` sect. 1b; outputs a task cannot
  declare (`convert`'s `hdr=`, the side outputs), deferred to
  multi-output tasks.
- `wip/pickdisp-pool` on the core's remote: `pickdisp`'s pair loop
  across a fork pool, parked until it is redone on the loop the
  rulings rewrote.
- The WA DNR DOI into the wa_dnr `README.md`, in October 2026.

## 7. What closing it takes

1. Three testers through `docs/phase-8-user-test.md`, each within 20
   minutes and unaided, their rows filled in sect. 5 of that file.
   *By 2026-10-20 23:04 MDT: T1 counted by the maintainer's ruling (sect. 2.3);
   T2 and T3 remain.* *Waived 2026-10-30 23:40 MDT (sect. 2.3).*
2. A human review of this file, as `PLAN.md` sect. 8 asks.

Not exit items, and pending at the time of writing: the core tag
`pin-2026-09-27` at 14aa54f (run 200, green), the maintainer's to
push, and gabbro-passive's `main` fast-forwarded to its designated
branch, which carries wa_dnr's `repick=y` and `minlam=0.383` and the
pin. *Both done by 2026-10-13 21:05 MDT: the tag is on the remote and `b0739d8` is
on gabbro-passive's `main`, which has since moved to the core's
`pin-2026-10-12`.*
