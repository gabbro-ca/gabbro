# ADR 0007: Supported platforms, and Windows

**Status:** accepted
**Date:** 2026-08-17
**Deciders:** aaronjgirard
**Related:** ADR 0002 (package naming)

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

## References

- `PLAN.md` sect. 5.3 (multicall binary), sect. 7.2 (build), sect. 8
  (Phase 1 exit), sect. 11 item 6.
