# Phase 6 handoff

The prompt for whoever runs phase 6, human or agent: paste or read
this first. Written 2026-09-07 at the close of phase 5
(`docs/phase-5-review.md` is that gate's packet; its sect. 8 is the
gate's record and its rulings bind this phase). Read `PLAN.md`
sect. 1.3, 3.3, and the phase 6 entry of sect. 8, then
`CLEANROOM.md`, then the review's sect. 8, before touching
anything. The number rules of the phase 5 handoff's sect. 4 still
bind every line of code here.

## 1. Where things stand

Phases 0 through 5 are gated. What exists: `libgb` and the pure
python reader-writer pair held to each other by the crosscheck; 52
tools generated from `tool.toml` through `scripts/codegen.py`,
each with an independent reference, two executable examples, and a
manual that also builds as one searchable pdf (`make manual`); the
flow engine with its local pool and the full SLURM ladder; the
worktree-per-session convention (one worktree and branch per
session, merge to main from the integration checkout; the ledger
of 2026-09-06 records it and `docs/phase-5-progress.md` records
the traps).

Standing rulings that shape this phase:

- **Imaging is deferred**: when wanted it is basically RTM and
  ETRI in the separate wave packages of PLAN's phase 7, plus maybe
  a small core kirchhoff; stolt, phaseshift/gazdag, full kirmig,
  and radon proper are options on the list, not commitments.
- **Item 7 of phase 5 is armed, not built**: `--cas` waits for a
  flow that needs it; pet-peeve 18's fix waits on the findings of
  Aaron's own slurm session and may land during this phase.
- The reference-behaviour claims in `docs/m8r-differences.md` and
  pet-peeves rows 26 to 27 for the phase 5 tools were written from
  the porting angle; spot-check against installed binaries when
  convenient.

## 2. The shape of the work

PLAN's phase 6 is formats and plotting:

- **`gabbro.io.segy`**, rev 1 and rev 2. The normative spec is
  `docs/specs/segy-v1.md`, written ahead of this phase and just
  extended with the rev 1 trace header rows; implement to the SEG
  standard documents, never to another reader's source. IBM floats
  and endianness are where the bytes bite; the exit condition is
  byte-identical round trips, so every conversion decision must be
  stated in the spec and tested both directions.
- **`gabbro.io.su`**. Read
  `docs/design/su-license-audit.md` FIRST and do what its
  next-steps say (pin the reference release, scan, mark
  SEP-attributed files reimplement-only) before any SU-shaped code
  exists; `docs/design/seaseis-license-audit.md` rides the same
  gate.
- **`ChunkStore` on Zarr v3** and **`gbconvert`**: RSF to SEG-Y to
  Zarr and back, one converter tool with the format pair named
  explicitly, refusals before writing as everywhere else. A new
  python dependency (zarr) needs its
  `docs/design/dependency-policy.md` entry with SPDX and a one-line
  justification; GPL-family is auto-rejected.
- **`gabbro-plot`**: `gbgrey`, `gbwiggle`, `gbgraph`. PLAN names
  it as its own package; keep it out of the core's dependency
  set. Plots are the one place a picture file is the product;
  `gb plan`'s no-picture rule is about the engine, not about
  these.

**Exit (PLAN):** round-trip a public SEG-Y dataset (a Teapot Dome
or Stratton line) to RSF, to Zarr, and back, with byte-identical
trace binaries and no header loss; plots reproduce a published
figure qualitatively.

## 3. The verification battery

The phase 5 handoff's sect. 3 list stands, with `make manual`
added, the registry counts at 52, and whatever gates this phase
adds (a segy round-trip suite and a header-loss check belong in ci
from the first reader commit, per the build-the-gate-first rule
that served checklink well). Two machines, two toolchains, as
always; push and watch ci from the mac.

## 4. Rules this project enforces, learned the hard way

Everything in the phase 5 handoff's sect. 4 still binds (numbers
through the formatter, an int is digits, no FFTW ever, algorithms
from the literature never from `sf*` source, refuse before
writing, a tool without an executable example does not merge, name
nothing after a subcommand), and the phase 2 and 4 handoffs'
before it. Phase 6 adds its own hazards to respect from day one:

- **A foreign format is a contract, not a suggestion.** Every
  segy/su field read or written is named in the spec with its
  bytes, and the round-trip test is the enforcement; "no header
  loss" means a field the reader cannot represent is a refusal or
  a recorded decision, never a silent drop.
- **The license audits gate the SU work.** No SU-shaped code
  before the audit's next-steps are done and recorded.
- **Worktree per session**; merge from the integration checkout;
  never `--amend` after the post-commit hook fires; never run
  codegen with an unfinished `tool.toml` in the tree.

## 5. Suggested order of work

1. **The segy reader** against `docs/specs/segy-v1.md`, with the
   round-trip gate landing in ci alongside it.
2. **The segy writer**, closing the byte-identical loop on a
   public line.
3. **`gbconvert`** as the user-facing pair-naming tool.
4. **The SU audit's next-steps**, then `gabbro.io.su`.
5. **`ChunkStore` on Zarr v3**, with the dependency-policy entry.
6. **`gabbro-plot`** and the published-figure reproduction.
7. Pet-peeve 18 whenever Aaron's slurm findings land; `--cas` only
   if the Zarr or fetch work turns out to need it.

Known debt, do not fix unprompted: everything the phase 5 review's
sect. 6 lists.
