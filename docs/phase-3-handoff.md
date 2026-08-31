# Phase 3 handoff

**Phase 3 is closed: the gate review passed 2026-08-31**
(`docs/phase-3-review.md` sect. 8 is the record). All four work
items of sect. 3 landed: the verbs per ADR 0010, `.prov.json` under
`docs/specs/gabbro-prov-1.md`, the adversarial suite (which found
six critical false negatives, all payload-blindness, all fixed),
and the bench numbers in every ci run's step summary. This document
stays as the map of how the phase was entered and built; the next
session starts from `docs/phase-4-handoff.md`, which carries the
gate's commissioned work and the rules phase 3 added.

The prompt for whoever runs phase 3, human or agent: paste or read
this first. Written 2026-08-28 at the close of phase 2
(`docs/phase-2-review.md` sect. 8 is that gate's record). Read
`PLAN.md` sect. 6 and sect. 8, then `CLEANROOM.md`, before touching
anything; `docs/phase-2-handoff.md` sects. 3 and 4 hold the
verification battery and the rules this project learned the hard
way, all of which still bind.

## 1. Where things stand

Phase 3 is unusual: most of its engine was built early, under ADR
0008, and has been holding green through two phases of tool work.

Already exists, in `python/gabbro/flow/`:

- the DAG (`graph.py`), task keys with five components (`keys.py`),
  tiered hashing and the sqlite content cache (`cache.py`), and the
  ProcExecutor that runs real tool command lines (`proc.py`).
- `f.plan()` and `f.why(name)` as python API, with the recursive
  explanation ("rebuilds because upstream window_03 will rebuild
  ... param j1 changed (2 -> 4)").
- 28 perturbation scenarios (`tests/flow/run_scenarios.py`), the
  real-binary integration (`make realtool`), and the performance
  bench (`tests/flow/bench.py`), which passes both budgets locally.
- `describe()` reads each tool's `--describe` (schema
  `gabbro.tool/1`) to resolve defaults before computing task keys.

## 2. The exit criterion (PLAN sect. 8)

1. the 50-node reference flow plans in < 100 ms and a 5000-node
   synthetic in < 2 s;
2. both rebuild exactly the right nodes across 20 perturbation
   scenarios (param change, input touch, input content change, tool
   rebuild, env change, output deleted, output corrupted), with
   `gb why` explaining each;
3. `gb plan`, `gb why`, `gb run`, `gb clean` exist as commands;
4. `.prov.json` provenance sidecars are written;
5. **zero false-negative rebuilds is release-blocking; test it
   adversarially.**

## 3. What remains, in suggested order

1. **The command-line face**: `gb plan / why / run / clean`. Decide
   the shape first: the engine is python, `gb` is C. The likely
   answer is a `gb flow` (or per-verb) dispatch that execs the
   python module, with the flow defined in a user's python file the
   way `tests/flow/README.md` shows; write the decision down as an
   ADR before building. Whatever the shape, the verbs must work
   from a clean checkout with stdlib python only.
2. **`.prov.json`**: one sidecar per output, per PLAN sect. 6.4's
   sketch (tool, version, params, input digests, timings). Consumed
   by nothing yet, so keep it minimal and versioned like the
   describe schema (`gabbro.prov/1`).
3. **The adversarial false-negative suite.** The 28 scenarios check
   the polite failure modes. The criterion says adversarial: think
   same-size-same-mtime content swaps, clock skew, a payload edited
   behind an unchanged header, a tool binary swapped without its
   version changing, cache db deleted or corrupted mid-run.
   Every scenario must fail before its fix is trusted, per the
   mutation rule.
4. **Record the bench numbers** in ci or the eventual review packet
   so the < 100 ms / < 2 s claim is measured where a reviewer can
   rerun it, not asserted.
5. Along the way keep the tool layer honest: any new tool follows
   `docs/phase-2-handoff.md` sect. 2's recipe unchanged.

## 4. Constraints worth repeating

- The cleanroom binds the flow engine too: never read Madagascar's
  SConstruct/rsf.proj machinery; its observable behavior via
  running `scons` on data you own is fact-finding, its source is
  off-limits.
- `make test` must stay c99-and-make only; everything flow-side is
  python and tests out loud through its own targets.
- Every new check gets mutation-tested before it is trusted green.
- Push and watch the ci run; macOS passing proves nothing about
  ubuntu.
- The gate needs a human review with a packet like
  `docs/phase-2-review.md`: claims, commands to verify them, the
  deviations to push back on, and a sect. 8 written only after the
  review happens.
