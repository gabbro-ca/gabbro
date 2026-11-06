# Phase 8 exit: the protocol for the three testers

Updated 2026-10-30 23:40 MDT

This file is the protocol for the one part of phase 8's exit that an
agent cannot do, and the sheet its results are written on. `PLAN.md`
sect. 8: "a new user with no seismic background goes from a source
checkout built with `make` to a windowed, filtered, plotted shot
gather in 20 minutes, tested on three real humans who are not us." It
holds no names: a tester is a code (T1, T2, T3), and who they are
stays with the maintainer.

The clause read "from `pip install gabbro`" until 2026-09-27, when
the maintainer ruled that requiring `make` is right
(`docs/phase-8-review.md` sect. 2.1): the tools that window and
filter are C, built for the tester's machine.

## 1. Who counts

- **No seismic background.** Has not processed seismic data, and
  would not know a shot gather or a bandpass filter by name. A
  programmer, a student of another field, a data scientist.
- **Not us.** Has not contributed to gabbro or its documents, and
  has not watched a run of it.
- Recruiting them is the maintainer's (`docs/phase-8-handoff.md`
  sect. 6, item 1).

## 2. What each tester is given

- A Linux or macOS machine with a C99 compiler, `make`, `git`, and
  python 3.10 or later with `venv`. These are the platforms ci builds
  on (ubuntu24, rocky9, rhel8, macOS).
- The repository, as a URL or a tarball, and one instruction, read to
  them as written: *"Starting from the repository's README.md, install
  gabbro and make the windowed, filtered and plotted shot gather of
  `examples/shot_gather`."*
- Nothing else. The observer does not help. A tester who asks is
  told "the documentation is what we are testing", and the question
  is written down; a run in which the observer had to answer one
  does not count towards the three.

## 3. The clock

It starts when the tester opens `README.md` and stops when
`shot.png` is on their screen showing both panels, the windowed
gather and its filtered version. The observer notes three
milestones: the build finished (`make` returned), the first `gb run`
of the example finished, and the figure opened. The bound is 20
minutes.

## 4. What is recorded, per tester

- The code, the date, the operating system, the python version, and
  the commit tested (`git rev-parse --short HEAD`).
- Minutes from the start to each milestone of sect. 3.
- Every place the tester stopped for more than a minute, and what
  they were looking for.
- Every question asked, word for word.
- The verdict: within 20 minutes, unaided, yes or no.

Each stop becomes a fix to the documents or an issue before the next
tester sits down, and the next tester's commit says so. A run is
judged on the commit it used.

## 5. The record

| tester | date | platform | commit | build | first `gb run` | figure | stops and questions | verdict |
|---|---|---|---|---|---|---|---|---|
| T1 | 2026-10-15 | macOS 27.0, arm64 (Apple silicon), python 3.12.15 | `a4ef5ca` | `make` in about 19 s; minutes from the start not recorded | reached; minutes not recorded | `shot.png`, both panels, correct; minutes not recorded | one stop: the README's `/scratch` datapath failed at the first named output on macOS (`spike: cannot create directory '/scratch'`), passed unaided; fixed as N1 in `47c28df`. Questions: none recorded (no observer) | unaided, yes; within 20 minutes, not recorded; counted by the maintainer's ruling of 2026-10-20 |
| T2 | waived 2026-10-30 | | | | | | | the maintainer's ruling; `docs/phase-8-review.md` sect. 2.3 |
| T3 | waived 2026-10-30 | | | | | | | the maintainer's ruling; `docs/phase-8-review.md` sect. 2.3 |

*Ruled 2026-10-20 23:04 MDT, the maintainer: T1 is the outside review of
2026-10-15 (`docs/design/reviews/2026-10-15-outside-review-response.md`).
It ran outside sects. 2 and 3, from a review brief instead of the one
instruction, with no observer and no clock, so its row holds what the
review reported and leaves the minutes unrecorded. Its one stop is
fixed, so T2 runs on a commit at or after `47c28df`.*

## 6. A rehearsal, which is not a tester

On 2026-09-27 the path was rehearsed by the agent on a four-core
Linux container, starting from a fresh clone and a fresh `venv`: `pip
install -e ".[plot]"` in 13 s (numpy and matplotlib), `make -j4` in
5 s, and then, in `examples/shot_gather` with `PATH` and `PYTHONPATH`
set as `examples/README.md` says, `gb plan --tree`, `gb run` (11
tasks), `python3 check.py` (every claim ok) and `gb repro` (11 of 11
reproduced) in 2 s, `shot.png` holding both panels. The machine's
share of the 20 minutes is under a minute; the rest is reading, which
only the testers can measure. The rehearsal found two gaps, fixed
before this protocol: neither `README.md` nor
`docs/getting-started.md` pointed to the examples, and
`examples/README.md` did not say how to install numpy and matplotlib;
it now does, in a `venv`.
