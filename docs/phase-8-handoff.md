# Phase 8 handoff: narrative documentation and reproducible examples

The prompt for whoever runs phase 8, human or agent: paste or read
this first. Written 2026-09-25 12:45 MDT, the day phase 7 closed.

Read before touching anything: `PLAN.md` sect. 7.5.4 and 7.5.5 (the
five layers, and what "narrative" means here), sect. 8's phase 8
entry, sect. 9 (the rules for the agent), `CLEANROOM.md`,
`docs/phase-7-review.md` (what closed, and what it carried forward),
and the phase 5, 6 and 7 handoffs' rules sections, all of which still
bind. `meta/project.toml` is the only place the brand is named; write
nothing that hardcodes it.

## 1. Where things stand

Phases 0 through 7 are gated. What exists: `libgb` and the pure python
reader-writer pair, held to each other and now to a third,
independent implementation by `tests/io/crosscheck.py`; **67 core
tools** generated from `tool.toml` through `scripts/codegen.py`; the
flow engine with its local pool and the full SLURM ladder; the formats
layer; `gabbro.plot`; and the sibling `gabbro-passive` with `xcorr`,
`hvsr` and `ellipticity` on cpu and cuda.

**Reference documentation already exists and is gated.** That is the
thing most likely to be misunderstood about this phase. Every tool has
a `description`, a `references` entry and an executable `[[example]]`,
and `scripts/check_docs.py` fails the build if one is missing;
`scripts/test_examples.py` runs all 136 of them. **Phase 8 adds no
reference material. It adds narrative, and examples that are
flows rather than one-liners.**

Five specs (`qc-chain`, `surface-wave`, `two-station`, `tomography`,
and `gabbro-passive`'s `xcorr`) carry the reasoning behind the passive
line, including eighteen D items ruled on 2026-09-24 and 2026-09-25
with their arguments written down. Those are the raw material for the
guide: a tutorial that contradicts a ruled D item is wrong.

## 2. The shape of the work

Four deliverables, in `PLAN.md` sect. 7.5.5:

1. **Five tutorials**, in the given order: read an RSF file in python
   and plot it; run your first flow locally; run the same flow on
   SLURM without changing it; write your first tool; make a result
   reproducible. The third is the one that sells the engine and the
   one most likely to be written untested; it must actually be run.
2. **The guide**: the data model, axis ordering (three times, in three
   places, because it is the number one bug), the rebuild model and
   `gb why`, resources and executors, provenance and `gb repro`.
3. **The migration guide**, "Coming from Madagascar": the tool-name
   mapping, a `SConstruct` to `flow.py` side by side **using our own
   example**, and what deliberately does not exist. It contains no m8r
   prose and no m8r code, and links to ahay.org rather than
   reproducing anything. `CLEANROOM.md` and sect. 7.4 gate 10 apply to
   this document more than to any other in the tree.
4. **At least ten reproducible examples** in `examples/`, each a
   `flow.py` plus a `README.md`, each run nightly in ci on small data.

Plus: ADRs backfilled for every decision made in phases 0 to 7 that
does not have one, and a paper draft (JOSS or a *Geophysics* software
note; the maintainer is drafting a Seismica report separately).

## 3. Exit

A new user with no seismic background goes from `pip install gabbro`
to a windowed, filtered, plotted shot gather in **20 minutes, tested
on three real humans who are not us**. Every `[[example]]` in every
`tool.toml` passes in ci. The doc coverage gate is at 100 per cent.

The three humans are the part that cannot be faked and cannot be done
by an agent. Recruit them early; the rest of the phase is cheap by
comparison.

## 4. The first example is already half written

`PLAN.md` names the passive chain on an open dataset, nightly, as the
first of the ten. It exists as `gabbro-passive/examples/wa_dnr/`, 119
tasks, and it ran end to end to a velocity map. **The WA DNR data is
open and carries a DOI in October 2026**, which is what let phase 7
close; that DOI is what makes this example citable and nightly-able.

*Corrected 2026-10-09 13:31 MDT: the data is not yet open. Redistribution beyond
the contracted parties is to be confirmed with the principal
investigator (`docs/design/wa-dnr-reproduction.md` sect. 3), and the
DOI is planned for October 2026, not issued. Phase 7 closed on a real
dataset, the amended exit (ADR 0047).*

Two things it needs: a small subset that runs in ci minutes rather
than cluster hours, and the DOI in its `README.md` once it lands.

## 5. Rules this phase adds

Everything the phase 5, 6 and 7 handoffs bind still binds. New here,
and all of it learned the hard way:

- **A document that disagrees with a ruled D item is the document's
  bug.** The rulings carry their reasoning; read it before writing
  around it.
- **Never describe behaviour you have not run.** Phase 7 produced two
  cases of a claim outrunning the evidence: a test suite reported
  green against a stale binary because `make` had not relinked, and
  three ADRs cited a suite that was failing five runs in six. Both
  were caught by re-running rather than by reading. A tutorial is a
  claim about behaviour; run it.
- **The migration guide is a clean-room document.** No m8r prose, no
  paraphrase, no "as `sfwindow` does it" lifted from selfdoc. Sect.
  7.4 gate 10 exists for this file.
- **An example that needs the cluster is not an example.** If it
  cannot run nightly on small data, it is a case study, and it goes
  somewhere else.
- **Docs are generated where they can be.** `tool.toml` is the only
  source for reference material; narrative links to it and never
  restates it, because a restatement drifts.

## 6. Suggested order of work

1. **Recruit the three humans.** The exit depends on them and nothing
   else in the phase does. Everything below can proceed while they
   are found.
2. **Tutorial 1 and the guide's data-model section together**, since
   they share the axis-ordering material that has to appear three
   times.
3. **The WA DNR example cut down to ci size**, with its DOI when
   October comes. It is the flagship and it already works.
4. **Tutorials 2 and 3**, local then SLURM, run on a real allocation,
   not narrated from the code.
5. **Tutorials 4 and 5**, writing a tool and reproducing a result;
   these exercise `tool.toml`, codegen and `gb repro` and will find
   rough edges in all three.
6. **The migration guide**, once the tutorials exist to link into it.
7. **Nine more examples**, and the ADR backfill, which is the least
   urgent and the easiest to do badly in a hurry.

## 7. Carried in from phase 7, none blocking

- The debt in the phase 7 packet's sect. 6.
- `tomography-v1.md` D7 (the weight rule), the default estimator, and
  the low-frequency cut.
- Raised and undecided: `surface-wave-v1.md` D6 (record a directional
  convention in the header) and D7 (`qmin=` is a fraction of the panel
  maximum, not a coherence), and `xcorr-v1.md` sect. 11 item 6 (the
  normalization denominator's variance).
- Seven authorship offers owed and unsent
  (`docs/design/authorship-offers.md`).
- The `oracle/` SPECFEM decks of `m8r_specfem2d`, verdict C, to be
  replaced rather than abandoned if that bridge is built.
- Two unopened questions with names reserved: `gabbro-inversion`
  (ADR 0016) and the modelling bridge, neither scheduled.
