# Critical review of the `gabbro` codebase

You are reviewing a scientific software project you have not seen
before. You have strong coding, debugging and geophysics skills. You
have no prior knowledge of this system and no loyalty to it. **I want
a critical review, not a tour.** Tell me what is wrong, what is
fragile, and what will embarrass us in two years.

Assume the people who wrote this were competent and thorough. That
means the interesting failures are not typos; they are wrong
abstractions, unexamined assumptions, claims that outran their
evidence, and places where the discipline the project imposes on
itself has quietly lapsed.

## What the project is

`gabbro` is a clean-room, permissively licensed successor to
Madagascar (m8r), a seismic processing framework. It is a CLI of small
composable tools over a simple file format (RSF: a text header plus a
raw binary hypercube), plus a dependency-tracking flow engine that
decides what to recompute, plus a python package. Its centre of mass
is passive and continuous seismic data: ambient-noise
cross-correlation, dispersion, and tomography.

Rough size: ~27k lines of C (library, CLI, 67 tools), ~11k lines of
python, ~12k lines of tests, 20 ADRs, 10 specs, ~500 commits.

## The constraint that shapes everything

The project exists because Madagascar is GPL, largely through its
dependency graph rather than its format. So **no m8r source may be
read or copied, ever**, by anyone working on gabbro. Capability is
reimplemented from published literature, and every file carries a
provenance line. `CLEANROOM.md` states the rules; `PROVENANCE.md` and
`docs/design/cwp-cteam-audit.md` are the records.

This matters to your review in two directions. First, judge whether
the discipline is real or theatre: does the provenance actually track
what it claims? Second, do **not** breach it yourself: do not open
Madagascar source to compare, and say so if you think a comparison
would have been necessary to answer something.

## Where to start

1. `PLAN.md` is the whole design, including the roadmap and the
   rules the project holds itself to. It is long; sect. 1 (legal),
   sect. 4 (data layer), sect. 6 (the flow engine) and sect. 8
   (roadmap) are the load-bearing parts.
2. `docs/adr/` in order. These are the decisions and their reasoning.
3. `docs/specs/*.md`. Each was written before its code and is the
   verification plan for it. Several carry "D items": decisions
   deliberately flagged for a human, most recently ruled 2026-09-24
   and 2026-09-25 with their arguments recorded.
4. `docs/phase-7-review.md` for what most recently closed, and
   `docs/phase-8-handoff.md` for what is next.

## How to check claims rather than take them

Everything is meant to be runnable:

```
make                 # build
make test            # C unit tests, CLI, tool smoke tests
python3 tests/tools/test_reference.py     # tools against numpy references
python3 scripts/test_examples.py          # every [[example]] in every tool.toml
python3 -m pytest tests/io -q
make flowcli flowpipe flowres flowslurm flowmap flowrecover
make adversarial     # the rebuild-correctness suite
python3 scripts/check_docs.py             # documentation coverage gate
python3 scripts/check_no_m8r.py           # provenance gate
```

**Be suspicious of green.** Two recent incidents are instructive and
neither was caught by reading: a suite reported all-passing against a
binary `make` had not relinked, and three architecture decisions were
about to be signed on a test suite that was failing five runs in six.
Re-run things. Check timestamps on artifacts. Run suites in different
orders and repeatedly.

## What I want you to attack

Prioritise by consequence, not by how easy something is to say.

- **The rebuild model.** `PLAN.md` sect. 6.4 calls a false-negative
  rebuild, a silently stale output, the one bug that destroys the
  project's reason to exist. There is an adversarial suite for it.
  Is the suite's coverage as complete as it thinks? Where can
  staleness enter from **outside** the engine's view, so its hashing
  never sees it? (One such hole was found and fixed on 2026-09-25;
  assume there are more.)
- **The numerics.** Tools are held to numpy reference implementations.
  Are the references independent, or do they encode the same
  misunderstanding as the code? Are the tolerances meaningful? Look
  hard at the signal processing: FFT normalisation and Parseval,
  taper and window conventions, spectral whitening, the sign and
  direction conventions of the phase-shift dispersion transform, the
  handling of zero lag in correlations.
- **Geophysical correctness.** Do the methods do what their cited
  papers say? Are the approximations stated where a user will meet
  them? The passive line is the place to look: `docs/specs/`
  `qc-chain-v1.md`, `surface-wave-v1.md`, `two-station-v1.md`,
  `tomography-v1.md`, and `gabbro-passive/docs/specs/xcorr-v1.md`.
- **The C.** Memory safety, integer overflow on large hypercubes,
  error paths that leak or half-write, endianness, and the boundary
  between the C library and the python reader of the same format.
- **The concurrency.** Thread counts, an OpenMP path, a local process
  pool, SLURM submission, and a driver that hashes streams as it
  writes them.
- **The claims.** Spot-check the documentation and the ADRs against
  the code. Where does a document assert behaviour the code does not
  have?

## What not to spend time on

Style, formatting, naming, and test count. The project has its own
conventions and they are applied consistently. Do not propose
reorganising the repository. Do not propose adding dependencies
without checking `docs/design/dependency-policy.md`, which rejects
GPL/LGPL outright for reasons central to the project's existence.

## What I want back

A written review, ordered by severity, with:

- **Findings**, each with the file and line, what is wrong, and a
  concrete failure scenario: the input or sequence that produces the
  wrong answer. A finding I cannot reproduce is a hypothesis; label it
  as one.
- **Verified vs suspected**, marked clearly and separately. I would
  rather have five confirmed problems than thirty speculations.
- **The three things you would fix first**, and why those three.
- **What you could not assess**, and what access or information you
  would need to do it. This is as useful to me as the findings.

Be direct. If something is well built, one line saying so is enough;
spend the words on what is not. If you think a foundational choice is
wrong, say that plainly rather than working around it politely.
