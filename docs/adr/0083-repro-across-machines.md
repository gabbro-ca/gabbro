# ADR 0083: `gb repro` promises the same bytes on the same machine and build, and a declared comparison on another

**Status:** accepted
**Date:** 2026-12-24 (the maintainer's ruling on issue #685, at about
11:55 MST)
**Deciders:** aaronjgirard
**Amends:** ADR 0021 (what `gb repro` holds an output to)
**Related:** issue #685, pull request #646 (the fixed-order sums),
ADR 0018 (the thread count leaves the key), ADR 0076 (the per-tool
build hash), ADR 0081 (a task on another host), `docs/specs/gabbro-prov-1.md`,
`docs/guide/rebuild-model.md`, `docs/design/gpu-device-story.md`

Updated 2026-12-24 11:57 MST

## Context

`gb repro` (ADR 0021) passes a target when its rerun writes the bytes
its sidecar records, and the planner keys a task on its inputs'
digests. Both take the same inputs and the same build to give the
same bytes. ADR 0018 holds that across thread counts. Nothing has
ever held it across machines, for the C tools either, and issue #685
measured how far it fails:

- Apple clang fuses `a*b + c` under the core's `-std=c99 -O2` (1635
  fused multiply-adds in the Mac's `gb`), and GCC 15 under `-std=c99`
  fuses none. `build_hash` holds the compiler and its flags, so the
  two builds already key apart.
- The system libm differs. macOS and glibc disagree by 1 ulp on about
  4 percent of `sin` and `cos` over 4M inputs, and on a few in 10,000
  of `exp`, `log`, `atan2` and `pow`. libm is linked at run time and
  is in no key.
- numpy and scipy on Accelerate and on OpenBLAS, BLAS on one thread,
  give other bytes for every dense operation tried and for `exp`,
  `sin` and `log`. Only `np.sum`, with its fixed pairwise order,
  agrees.
- Two departures already follow: `pairasym` breaks a tie at plus and
  minus 0.5 s the other way on Linux arm64, and `matchfilter`'s spike
  example rounds differently on x86-64, where rustfft takes its AVX
  path.

The issue set out two ways. The first makes the bytes the same
everywhere: correctly rounded math functions, sums in a fixed or an
order-independent order, `-ffp-contract=off`, and the family's own
solvers in place of BLAS. The second drops the requirement across
machines and gives the planner and `gb repro` each something else.

## Decision

The second way, with the planner's keys as they are.

1. **The same bytes are promised on the same machine and the same
   build, and nowhere else.** Under one key on one machine a tool that
   writes other bytes is a bug in the tool, as ADR 0018 says of a
   thread count, and `gb repro` still names it a nondeterministic
   computation.
2. **The machine is recorded in every sidecar**, out of the key, as
   ADR 0081 keeps the host: the CPU, the operating system, the libm,
   the BLAS numpy is built on, and the version of each.
   `gabbro.prov/1` grows by an optional key for it when the engine
   first writes it. `gb repro` compares the record's machine with its
   own, and an output that differs where the machine differs is
   reported as "differs, and the machine differs", with the parts that
   moved, never as nondeterminism.
3. **A tool declares how its output is compared across machines**, in
   its `tool.toml`, reported by `--describe`:
   - `exact`: the tool claims the same bytes everywhere, and a
     mismatch on another machine is a failure;
   - a tolerance, relative and absolute, for an output of values;
   - a comparison of its own for an output of decisions (a pick, a
     crossing, a window's rank, a threshold, a solver's iteration
     count), the fraction of picks within a sample, say, since one ulp
     can move a whole sample there.

   A tool that declares nothing is reported "differs, and the machine
   differs, with no comparison declared", which is neither a pass nor
   nondeterminism.
4. **Across machines, `gb repro` reruns each stage from the recorded
   bytes of its inputs**: the outputs of its upstream tasks as the flow
   directory holds them, each held to its own sidecar first. A
   difference in one stage then does not compound through the stages
   below it. A matching digest stays the fast path. Only a mismatch
   reads the two outputs for the declared comparison.
5. **The planner keeps its content keys** (`docs/guide/rebuild-model.md`).
   Keying a derived file by its recipe (the tool's build, its
   parameters and its parents' keys) would rerun at least as often:
   when the machine or the build changes, `build_hash` moves and the
   upstream task reruns under either keying, and its downstream with
   it, while a content key also stops a rebuild that writes the same
   bytes at that task.
6. **Not taken: the same bytes everywhere.** It needs dependencies the
   family refuses (a correctly rounded libm, a fork of rustfft, solvers
   of its own for what BLAS and `spsolve` do now) and a speed the
   project does not want to give up, and the python tools on numpy
   could not keep it. A tool may still take any part of it for itself
   (the fixed-order sums of #646, say) and declare `exact`.

## Consequences

- ADR 0021's comparison stands on one machine and is amended for
  another (its section "Amended 2026-12-24").
- ADR 0018 and ADR 0076 are unchanged.
- The work follows in pull requests of its own: the machine in the
  sidecar and its row in `gabbro.prov/1`; the declaration in
  `tool.toml`, through codegen and `--describe`; `gb repro`'s
  per-stage rerun and the comparisons; a declaration for each tool,
  beginning with `pairasym` and `matchfilter`. Until each is merged,
  `gb repro` behaves as ADR 0021 says.
- Tolerances begin from what each tool's specification states, as the
  GPU path is held to the CPU at `rtol=1e-4`
  (`docs/design/gpu-device-story.md`). Measuring them by perturbing a
  tool's inputs at the ulp level, as CESM checks a port to a new
  machine with its ensemble consistency test, is left for later,
  since those runs cost time.
- An output of decisions whose value is on a boundary reproduces
  across machines only in the sense its comparison declares.
