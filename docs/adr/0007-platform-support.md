# ADR 0007: Supported platforms, and Windows

**Status:** accepted
**Date:** 2026-08-17
**Deciders:** aaronjgirard
**Related:** ADR 0002 (package naming)

Updated 2026-09-26 07:23 MDT

## Context

`PLAN.md` sect. 11 item 6 asks whether we support Windows, noting that
it "roughly doubles the CI and packaging burden and the multicall design
needs shims". Sect. 7.2 leaves it as "best-effort", which is not a
decision: it is an open invitation to spend effort on it later under
pressure, with no one having agreed to the cost.

The Phase 1 exit criterion requires wheels building on three platforms.
Which three has to be named before the build is wired up.

## Decision

**Three supported platforms:**

- `manylinux_2_28` x86-64
- `manylinux_2_28` aarch64
- macOS arm64

**Windows is deferred indefinitely.** Not "best-effort", not "later",
not "patches welcome": out of scope until the decision is reopened. No
Windows CI job, no `cibuildwheel` Windows target, no multicall shim
work, no Windows-conditional code paths in `libgb` or the CLI.

This supersedes the "Windows is best-effort" line in `PLAN.md` sect.
7.2.

## Why

- The multicall `gb` binary (sect. 5.3) dispatches on `argv[0]` through
  symlinks. Windows has no equivalent that works the same way, so it
  needs a shim layer that exists solely for Windows and that nothing
  else exercises.
- Doubling CI and packaging cost buys access to a platform on which the
  target users, geophysicists running cluster workloads, are not doing
  this work. Phase 4 is SLURM. There is no Windows story there to serve.
- "Best-effort" support is the worst option available. It accrues
  half-working code and bug reports without anyone having committed to
  fixing them. An explicit no is honest and cheaper to reverse than a
  vague yes is to maintain.
- Deferring costs almost nothing to undo, provided we do not write
  gratuitously POSIX-only code where a portable form is equally clear.

## Consequences

- CI stays three-way. `cibuildwheel` skips Windows targets.
- `libgb` should still prefer portable C99 where it is free to do so, so
  that a future port is a porting job rather than a rewrite. This is a
  preference, not a gate; no reviewer blocks a PR over it.
- WSL is the answer to "can I use this on Windows". It is not tested by
  us, and we make no claim about it.
- Documentation states the three supported platforms plainly rather
  than implying broader support.
- Reopening trigger: a named user with a funded need, or a contributor
  who brings both the shim and a commitment to maintain the CI job.

## Amendment, 2026-09-26: what ci exercises today

The first review of 2026-09-25 (sect. 5) held this ADR to `ci.yml`.
What runs: the C core on three self-hosted linux legs (ubuntu24 with
gcc 13, rocky9 with gcc 11, rhel8 with gcc 8.5 and glibc 2.28, which
is the `manylinux_2_28` floor named above) and on macOS arm64 with
clang, every leg warnings as errors. What does not: no aarch64 linux
leg exists, so that platform is a target and not a tested one; and
no job builds a wheel with `cibuildwheel` or anything else. The
python distribution is pure (ADR 0009), one `py3-none-any` wheel
that `pip wheel .` builds from `pyproject.toml`, so `cibuildwheel`
has nothing to do here; the C tools are installed by `make install`
or `cmake --install`, not shipped in a wheel. The three platforms
stand as the support statement; the tested set is the four legs
above.

## Amendment, 2026-09-11: notebook first, native Windows later

Colleague questions about Windows prompted a re-examination. Two
findings shape the answer without reopening the decision above.

First, the Python surface already runs in a notebook, verified
2026-09-11 against the working tree: `gabbro.open` returns the
memmap-backed store, `gabbro.plot.grey` draws onto whatever
matplotlib backend the notebook has active (the library never
chooses one; only the CLI plot tools force Agg), and `flow.run()`
with no target is the programmatic execution entry, so a flow
declares and runs from a cell without the `gb` CLI. The C tools
still do the work as subprocesses, so a notebook session needs the
built binaries on `PATH` and `GB_DATAPATH` set, same as a terminal.

Second, the Windows cost is not uniform across the codebase. The
pipes are portable (`proc.py` chains `subprocess.Popen` directly,
no shell), and the blockers are CLI-adjacent: the `argv[0]`
multicall dispatch, binary stream modes on stdin/stdout, a
`fork()`, and the `fd_path` redirect resolution. The Python slice
(`gabbro.io`, `gabbro.plot`, `gabbro.flow`) has no such blocker;
`mmap` and `Popen` are portable as written.

**The ruling: staged.** Notebook use is promoted from "happens to
work" to a supported path: a documented recipe (natural phase 8
home, alongside the tutorials), a CI smoke test that opens a file,
plots to Agg, and runs a flow from Python, and packaging such that
`pip install` plus the built binaries is a working notebook
session. Native Windows stays deferred exactly as decided above,
but when the reopening trigger fires, the port proceeds Python
slice first (Windows wheels for io, plot, and flow) and the CLI
shim work last. The notebook work adds no Windows-conditional
code paths; this amendment records the ordering so effort lands on
the cheap, high-value slice first.

## References

- `PLAN.md` sect. 5.3 (multicall binary), sect. 7.2 (build), sect. 8
  (Phase 1 exit), sect. 11 item 6.
- `python/gabbro/plot/__init__.py` (backend-neutral import),
  `python/gabbro/flow/graph.py` (`flow.run()` execution entry),
  `python/gabbro/flow/proc.py` (shell-free pipeline spawn).
