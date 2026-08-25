# ADR 0009: A second, pure-Python implementation of RSF

**Status:** accepted
**Date:** 2026-08-25
**Deciders:** aaronjgirard
**Related:** `PLAN.md` sect. 4.3, sect. 7.2, ADR 0006, ADR 0007

## Context

`PLAN.md` sect. 4.3 specifies `gabbro.io.rsf` with mmap and zero-copy
NumPy views, and the dependency policy lists nanobind and
scikit-build-core, which together imply the Python package binds the C
core through a compiled extension. Three options were compared before
writing any of it.

**A compiled extension (nanobind).** The conventional choice and the
one the plan assumes. It brings back CMake, scikit-build-core,
nanobind, and cibuildwheel, and produces a wheel per platform.

**ctypes over libgb.** No binding code to compile, but libgb still
ships as a binary per platform, so cibuildwheel and CMake return
anyway. Worse, ctypes signatures are unchecked: a wrong declaration
gives silent memory corruption rather than an error. And for zero-copy
access it would call `gb_payload_path()` and then hand off to
`np.memmap` regardless, so the FFI buys nothing on the path that
matters. Dominated on every axis; rejected.

**Pure Python plus `np.memmap`.** Parse the header in Python, map the
payload. One `py3-none-any` wheel, no build step, no compiler anywhere
in the user's path.

The deciding observation is that an RSF file is an ASCII header plus a
raw binary payload, and **NumPy is already the C layer for the second
half**. Routing through libgb to hand a buffer back to `np.memmap`
adds a build dependency and a per-platform artifact without making
array access any faster.

## Decision

**`gabbro.io.rsf` is pure Python over `np.memmap`, and is a second
independent implementation of `docs/specs/rsf-v1.md`.**

Its only runtime dependency is NumPy. There is no compiled artifact,
so the Phase 1 exit item "wheel builds on three platforms" is satisfied
by one universal wheel.

The C core is not replaced and is not deprecated. It is what the CLI
tools are written in and what anyone embedding RSF handling in C, C++,
or Fortran would link. The two serve different consumers.

## The cost, and why it is acceptable here

**Two implementations of a format can drift.** That is the whole risk
and it is real.

It is acceptable for one specific reason: **RSF is a frozen external
format.** We did not design it, we derived it empirically and wrote it
down. The grammar should not change, because the format does not
change. Duplicating a frozen specification is a very different
proposition from duplicating a moving target, and the "edit it twice"
tax is charged rarely, mostly when one of the four remaining known gaps
in the spec is closed.

If RSF were our own evolving format, this decision would be wrong and
the compiled extension would be right.

**The duplication is also partly an asset.** Two independent
implementations checked against the same files is differential testing,
and it is how a wrong *specification* gets found rather than
consistently misread. A single implementation can be confidently wrong
forever with nothing to contradict it. This is not hypothetical in this
project: the `DATAPATH` absolute-path bug surfaced precisely because a
second code path disagreed with the first.

## Consequences

- `tests/io/crosscheck.py` is a condition of this decision, not a
  follow-up to it. It runs three directions (C writes and Python reads,
  Python writes and C reads, both read files neither wrote) and fails
  the build on disagreement. It was written in the same commit.
- Its value depends on being able to fail. Two mutations were injected
  to confirm it does: dropping the axis reversal produced 10 failures,
  and reading `xdr_float` in host order produced 2.
- The corpus half is local-only, since the corpus is user data
  (PLAN sect. 5.5). CI cross-checks generated files.
- Any change to header handling must be made in both places. The
  cross-check turns forgetting into a failed build rather than a silent
  divergence, but it does not do the second edit.
- `ascii_float` cannot be memory-mapped, having no fixed element width.
  It is parsed once and held. That is inherent to the format.
- PLAN sect. 4.3's implied binding design is superseded for the read
  path. Should a future need arise that genuinely requires calling
  libgb from Python, ctypes remains available for that narrow purpose
  without disturbing this decision.

## References

- `python/gabbro/io/rsf.py`, `tests/io/crosscheck.py`
- `docs/specs/rsf-v1.md`, the specification both implementations follow
- ADR 0006 (output compatibility), ADR 0007 (supported platforms)
- `PLAN.md` sect. 4.3, sect. 7.2, sect. 8 Phase 1 exit
