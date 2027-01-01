# Working on the Rust core

Updated 2026-12-27 00:28 MST

For people and agents changing `rust/`. `CONTRIBUTING.md` still applies (sign-off, the clean-room statement, the PR checklist), and `rust/README.md` says how to build and test. This file is the practices the port has settled on.

Two rules bind here that a coding agent breaks unless it is told:

- The clean room (`CLEANROOM.md`, binding on every contributor and every agentic tool): never read or search Madagascar's source, wiki, selfdoc or manual. Every PR makes one of the two statements of `CONTRIBUTING.md` sect. 2.
- No commit names an AI tool as its author, committer or co-author: no `Co-Authored-By` trailer names one, whatever the tool suggests (`CONTRIBUTING.md` sect. 1a), and ci refuses a commit that does.

## Output bytes

On one machine and one build a tool writes the same bytes from the same inputs, whatever the thread count: the rebuild model and `gb repro` hold it to that (ADR 0018, and ADR 0083 on `main`). On another machine `gb repro` is to hold a tool to the comparison it declares (`exact`, a tolerance, or one of its own): ADR 0083 rules it so, and neither the declaration nor the comparison is in `gb repro` yet. The FFT tools already differ in their last bits between CPUs. The kernels with fixed-order sums are still held to the same bytes on every CPU: their tests pin digests on every CI leg, as those of `dip`, `pwd` and `pwsmooth` do. So a change that moves a last bit is a change in behavior. A NaN's sign and payload are the CPU's, so every output writes a NaN as the one pattern (`io::one_nan`) unless each step of the run only moves samples: a new step that copies, selects or reorders samples without arithmetic says so with `StepSpec::moves`, and a tool that writes its output itself and only moves samples calls `nans(Nans::Kept)` on its writer.

- Don't reorder a floating-point sum, and don't swap `mul_add` for a separate multiply and add (or back), unless that is the point of the change and the PR says so. `iter().sum()` on floats is a left fold today, from `-0.0`: an empty sum, or one of `-0.0` alone, is `-0.0` from `sum()` and `0.0` from a loop that starts at `0.0`. A parallel reduce is no left fold at all.
- A long sum that should vectorize goes through the fixed-order lanes in `gabbro-core/src/lanes.rs`, not the compiler's choice of order.
- Keep zero terms written out where they decide a sign or a NaN: `0.0 + x` turns `-0.0` into `0.0`, and `x * 0.0` is NaN for an infinite `x`.
- A refactor of a kernel is checked against the previous build's output, on `f32` and `f64` input and on input with samples that are not finite, before it is called the same bytes.

## Loops and slices

Walk slices instead of indexing a whole buffer with offsets. The bounds checks drop out, and the loop says what it reads.

- Parallel arrays: `zip`, or `izip!` from itertools for three or more. Traces and panels: `chunks_exact(n1)` and `chunks_exact_mut(n1)`, or rayon's `par_chunks_exact`. Fixed records (pairs, triples, a pick's five values): `as_chunks::<N>()`.
- Pass a helper the trace it works on (`&x[at..][..n1]`), not the buffer with an offset and a length. Cut a row once before the loop rather than adding `at + i` per sample.
- Neighbors: `windows(2)`, or carry the previous value through the loop instead of reading `a[i - 1]`. Disjoint borrows: `split_at_mut`, `split_first_mut`, `split_last_mut`.
- Element loops that copy or fill are `copy_from_slice`, `fill` and `copy_within`.
- `zip` stops at the shorter side, where an index would have panicked. Slice both sides to the exact range first, or assert the lengths up front (see "Types and checks").
- Keep `enumerate` where the index is a number in its own right: a coordinate (`o + i as f64 * d`), a message, a time.
- Time the hot kernels before and after. A carried value written through a slice and read back cost about 8% in `plane::move_trace`, where computing into locals first was faster than the old loop.

## Types and checks

- A value that has been checked carries the check in its type: `Positive` for a finite interval above zero (from `Axis::interval` or `cli::positive`), `NonZeroUsize` for a count. A kernel takes the type, not a raw `f64` it must check again.
- An option is checked by its clap value parser, so Python and `gb chain`, which build their steps through the same commands, get the same check.
- Where two slices should be the same length (an input and its output, two traces a sum pairs up), assert it with `assert_eq!(a.len(), b.len())` rather than cutting to the shorter with `min` or letting `zip` stop early. A silent cut turns an off-by-one in a caller's bounds into a slightly wrong answer, and the assert is one compare per call. A buffer of whole traces, panels or slabs is checked the same way (`assert!(v.len().is_multiple_of(n1))`) rather than dropping a partial one with `/ n1` or `chunks`. A mismatch between our own slices is a bug, so it panics rather than returns an error.
- Take `&[T]` or `&mut [T]`, not `&Vec<T>`, unless the function resizes.
- RSF-only rules (header keys, its limits and names) live in `gabbro-core/src/io/rsf.rs` and nowhere else.

## The command line

- Every long option takes its value after an `=`, which `Tool::cli()` sets for every tool; the one short option, `-o`, takes its file either way.
- A tool whose C form reads a second input by position (`correlate`, `convolve`) takes it as the second positional or by a named option (`--with=`, `--filter=`), never both, so Python and `gb chain`, which name no positional, can give it.
- C's option names stay until the one rename pass after parity (#534), and until then a tool takes no alias for an older name. Whether the C names come back as aliases after that pass has not been decided yet.

## Departures from C

The port keeps C's behavior and drops C's idioms (ADR 0078, points 5 and 6): it may improve on C and need not match it byte for byte, and the reference suite's tolerances are the test. A bug found in the C tool is filed as an issue on `main` and fixed in the port. A departure a check reaches is listed in `rust/compat/departures.txt` (or `example-departures.txt`) under a comment saying why, and every departure, reached by a check or not, gets a dated entry in `rust/README.md` (`TZ=America/Denver date "+%Y-%m-%d %H:%M %Z"`).

## Dependencies

A new crate passes `cargo deny check` (`rust/deny.toml`) and gets its row in `docs/design/dependency-policy.md`. zaft is not used: realfft and rustfft stay the FFTs.

## Before a PR

- With the toolchain CI uses (`rustup toolchain install 1.98 --profile minimal --component clippy,rustfmt`; a newer rustfmt or clippy can disagree with it), in `rust/`, the lines of `.github/workflows/rust.yml`: `cargo +1.98 fmt --all` (CI runs it with `--check`), `cargo +1.98 build --release --locked`, `cargo +1.98 test --release --locked`, `cargo +1.98 clippy --release --locked --all-targets -- -D warnings` and `cargo +1.98 clippy --release --locked -p gabbro-py -- -D warnings`.
- The wheel and its tests when a kernel, an option or `gabbro-py` changes, as the workflow's step runs them: `maturin build --release --locked -m gabbro-py/Cargo.toml -o wheels` (`uvx maturin`, as in `rust/README.md`), the wheel installed into a venv with numpy, pytest and `zarr>=3`, then `pytest -q -rs gabbro-py/tests`.
- The reference suite and the examples against a mixed build (a folder holding a link to `rust/compat/gb` under every `build-make/gb*` name, as the workflow's "the mixed build" step makes it), held to the departures: `GB_C="$PWD/build-make/gb" python3 rust/compat/check_reference.py --build <mixed>`, and the same with `rust/compat/check_examples.py`. While working, `--only <tool>` runs one tool's checks (`check_reference.py` alone takes it), and `python3 -B scripts/test_examples.py --build <mixed> --tool <tool>` one tool's examples.
- `rust/compat/check_params.py` when a tool's options change, and `uvx pre-commit run --all-files`.
- A new `.rs` file starts with the header the others carry, written by hand: a comment saying what the file is for, then the two SPDX lines (the license and the copyright) and a `Provenance:` line, as in any file beside it. `make headers` does not stamp `.rs`, and `reuse lint` refuses a file without the SPDX lines.
- PRs target the `rust` branch. Sign off every commit, merge commits too (`git merge --signoff`), and update a PR branch by merging, not by force-pushing.
