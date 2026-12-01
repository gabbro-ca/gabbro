# ADR 0014: Phase 7 repos: three siblings, a core pin, and core as the tooling's single home

**Status:** accepted
**Date:** 2026-09-13
**Deciders:** aaronjgirard
**Related:** ADR 0002 (package naming), `docs/phase-7-handoff.md`
sect. 2, `docs/design/passive-suite.md` sect. 3, PLAN.md sect. 5.4

Updated 2026-12-01 14:26 MST

## Context

Phase 7's kernels live outside the core repo (PLAN sect. 5.4): the
FD modeling and RTM work is heavy, CUDA-bearing, and released on
its own cadence. The handoff requires repo creation and layout
settled with the maintainer before scaffolding, and the
passive-suite scope map (the 2026-09-10 directive) adds GPU
correlators and HVSR that share the CUDA story. Three questions:
which repos, how they depend on the core, and where the policy
gates and codegen tooling live for repos that are not the core.

## Decision

Settled with the maintainer 2026-09-13.

1. **Three sibling repos** under `gabbro-ca`: `gabbro-wave`
   (modeling), `gabbro-image` (migration), and `gabbro-passive`
   (the GPU interferometry and HVSR kernels). The wave and image
   PyPI names are already reserved; `gabbro-passive`'s is reserved
   before scaffolding, per ADR 0002. The passive CPU programs are
   unaffected: they land as core registry tools
   (`docs/design/passive-suite.md` sect. 3).

2. **Each sibling pins the core at a tagged commit** (a git pin in
   its requirements and its ci), bumped deliberately. The pin
   becomes a released-wheel dependency the day the core first
   publishes; nothing else changes shape.

3. **The core repo stays the single home of the tooling.** A
   sibling's ci checks out the core at the same pinned commit and
   runs the core's `scripts/` gates and codegen against the
   sibling tree; no copies in any sibling. Where a script assumes
   the core's paths or names today, it grows arguments (the
   `rename_project.py` direction) rather than a fork.

A shared tooling repo (`gabbro-devtools`) was considered and
declined for now: it is the same single copy at the price of a
fourth repo and a second version axis per sibling.

## Consequences

- One pin per sibling versions the library and the gates that
  police it together; they cannot skew.
- **Recorded escape hatch, kept on purpose (the maintainer's
  instruction of 2026-09-13):** because the siblings treat the
  scripts as an external checkout they invoke, extracting
  `scripts/` into a devtools repo later is mechanical and does not
  disturb the siblings' calling convention. The trigger for
  revisiting is real cross-repo tooling churn, not anticipation of
  it.
- A tooling fix is a core commit plus pin bumps in the siblings. A
  sibling runs the gates of the core at its pin, and every sibling
  job prints the sha the pin resolved to (`git -C build-core
  rev-parse HEAD`), so which core it ran at is in the log: a moved
  tag is visible, not prevented (the 2026-09-26 review, c04; a sha
  beside the tag was a pending ruling). **Ruled 2026-12-01 14:26 MST by
  the maintainer (issue #72): a sibling records the sha beside its
  pin tag and its ci checks the two agree,** so a moved tag fails
  and is not only seen. It is made with the ci check of the pin
  that issue #189 ruled the same day. A sibling does not pick up
  fixes until bumped.
- The org-level self-hosted runners serve the sibling repos' ci
  as-is; jobs pin by the same labels core's ci uses.
