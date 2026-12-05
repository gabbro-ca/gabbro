# ADR 0076: A tool's identity is a hash of what it is built from, not the digest of `gb`

**Status:** accepted, as proposed
**Date:** 2026-12-04 17:41 MST (proposed), 2026-12-04 23:18 MST (accepted)
**Deciders:** aaronjgirard
**Related:** issue #240 and the maintainer's ruling on it of
2026-12-04 14:16 MST, `docs/design/per-tool-hash.md`,
`docs/specs/gabbro-prov-1.md` (`tool_hash`),
`docs/guide/rebuild-model.md`, ADR 0021 (`gb repro`), ADR 0046 (the
python seam)

Updated 2026-12-04 23:18 MST

## Context

Every tool of the core is a name of the one `gb` binary, and a task's
key has carried the digest of that binary as each tool's identity. An
edit to any tool, or a rebuild that moves the binary's bytes without a
change (a build in another directory; on macOS, before the link took
`ZERO_AR_DATE=1`, an object compiled again), marked every tool task of
every finished flow to run. The maintainer ruled on 2026-12-04 that a
tool be hashed from what it is built from, so that a change to one
tool reruns only the tasks that use it, before 1.0.

## Decision

1. The build computes, for each tool of the core, a hash of its own
   folder `tools/<name>/`, all of `src/libgb` and `src/cli` (their
   tests folders aside), `third_party/pocketfft`,
   `meta/project.toml`, every header under `tools/`, the build file,
   and the compiler, its version and target, and every flag. A C
   program of the tree, `src/toolhash/toolhash.c`, does it under both
   the Makefile and cmake; no python is needed to build.
2. The shared code is hashed into every tool whole. No per-file
   include analysis is made; a change to shared code, the compiler or
   a flag moves every tool's hash.
3. `--describe` reports it as `build_hash`. The engine keys a tool by
   `build-<build_hash>` when the tool reports one, and by the digest
   of its binary when it does not. It never keys a tool that has a
   binary by nothing.
4. A python-backed tool keeps its `+py-<package digest>` suffix.
5. `tool_hash` in the sidecar is that identity; `gabbro.prov/1` is
   amended to say so. `ENGINE_VERSION` goes from 2 to 3.

## Consequences

- An edit to one tool's `main.c` reruns the tasks of that tool and
  what is downstream of them, and nothing else.
- A `tool.toml` edit still moves every tool, since it regenerates the
  shared registry `src/cli/tools.c`. Accepted for 1.0 (the
  maintainer's ruling of 2026-12-04 23:18 MST); a rule that hashes
  each tool's own slice of the registry instead may follow later.
- Two builds of one tree with one compiler and flags give the same
  identities wherever the checkout is, so moving a project's tree no
  longer reruns its tool tasks.
- A sibling's tools (gabbro-passive builds the core's `gbcli.c` with a
  launcher of its own) report no `build_hash` and keep the binary's
  digest until the sibling adopts the program.
- Every record made under engine version 2 misses once.
- What the binary loads at run time (libc, libm, the OpenMP runtime)
  is outside the identity, as it was.

## Alternatives considered

- **Strip the debug map (`-Wl,-S`) and keep the binary digest.** Fixes
  the no-change rebuild but not the ruling: a change to one tool
  still reruns every tool.
- **Per-file includes from the compiler's `.d` output.** Finer, but
  only the Makefile writes them in a form the build can read, and the
  ruling asks for the conservative hash.
- **Hash in python at plan time from the source tree.** An installed
  build has no source tree, and the engine cannot know the compiler
  or the flags a binary was built with.
