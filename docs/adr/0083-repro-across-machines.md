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

Updated 2026-12-27 22:00 MST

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

## Amended 2026-12-27 08:56 MST: the CPU in the machine record (pull request #688)

The maintainer's ruling on a note left on pull request #688. Point 2
records "the CPU" and does not say what of it. Its name is not enough.
Code compiled for several instruction sets picks one when it runs, so
one build on two CPUs of one architecture can take two paths and write
other bytes, and `build_hash`, which holds the target and the flags,
does not move. The Rust core chooses this way in two places: its
kernels under `multiversion` (the x86-64 levels v2, v3 and v4, and SVE
on arm64), which in a default build are written to give the same
bytes at every level, and rustfft's planner (AVX with FMA, SSE4.1,
NEON, or none), whose paths round differently, the reason
`matchfilter`'s spike example differs on x86-64. glibc's libm picks
among builds of its functions in the same way, and numpy among its
loops.

1. **The CPU in the record is its name, the instruction set features
   the build chooses a path by when it runs, and the path each chooser
   took.** Only the features this build can dispatch on are listed,
   not every feature the CPU has: they are what can decide the bytes,
   and the record then does not move when an unrelated feature does.
2. **The binary says them and the engine stores what it says.** `gb`
   reports what its own dispatchers detect and choose, with the
   detection of its language's standard library, on the machine that
   runs the task (the host's own `gb` for a task of ADR 0081). The
   engine reads no feature list from the operating system: python's
   standard library has none, each system spells the features its own
   way and Windows has no simple list, and only the binary knows which
   features its code tests. No dependency is added.
3. **The features are record, never key**, as point 2 keeps the
   machine. One build on another CPU hits every key and reruns
   nothing, under content keys and recipe keys alike, so point 5
   stands. The record is then all that tells `gb repro` the path
   changed, and its "parts that moved" names the feature or the path.
   An entry left out is unknown, as every optional key of
   `gabbro.prov/1` is.

The key's spelling and its row in `gabbro.prov/1` come with the pull
request that first writes the record.

## Amended 2026-12-27 22:00 MST: a NaN's bits (issue #707)

The maintainer's ruling on issue #707. IEEE 754 leaves the sign and the
payload of a NaN that an operation makes or passes on to the CPU, the libm
and the compiler. x86-64 makes `0xFFC00000` for `inf * 0` and arm64
`0x7FC00000`, and of two NaN operands the one that comes out follows the
operand order the compiler chose. A tool that computes samples can
therefore write other NaN bytes on another machine where every number
agrees, and point 3's `exact` would fail on it.

1. **A tool that computes samples writes every NaN as one pattern**: the
   quiet NaN with the sign clear and no payload, `0x7FC00000` for float
   and `0x7FF8000000000000` for double, each part of a complex sample
   alike. A tool that only moves samples (`cp`, `window`, `transp`, `pad`,
   same-type `dd` and the like) declares so and keeps a NaN's bits as they
   came. The Rust core does this in its output stage, so a run with any
   computing step writes the one pattern. A C or python tool that declares
   `exact` and can make a NaN does the same in its own writer, or does not
   declare `exact`.
2. **`exact` stays the same bytes**, NaNs included, and a matching digest
   stays the fast path.
3. **A comparison that reads values counts a NaN equal to a NaN** and
   unequal to any number, and an infinity equal only to the same infinity,
   for a tolerance and a tool's own comparison alike.
4. **The keys are unchanged.** Every digest is taken over the bytes as
   written, so the planner sees the one pattern and stays sound.

The sign and payload of a computed NaN were never promised by IEEE 754,
C or Rust, so nothing a tool could rely on is lost. A payload that a tool
only moves is kept.
