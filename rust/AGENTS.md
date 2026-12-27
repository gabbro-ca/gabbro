# Working on the Rust core

For people and agents changing `rust/`. `CONTRIBUTING.md` still applies (sign-off, the clean-room statement, the PR checklist), and `rust/README.md` says how to build and test. This file is the practices the port has settled on.

## Output bytes

The rebuild model and `gb repro` hold a tool to the same bytes on every CPU, and tests pin digests, so a change that moves a last bit is a change in behavior.

- Don't reorder a floating-point sum, and don't swap `mul_add` for a separate multiply and add (or back), unless that is the point of the change and the PR says so. `iter().sum()` is a left fold today, but a parallel reduce is not.
- A long sum that should vectorize goes through the fixed-order lanes in `gabbro-core/src/lanes.rs`, not the compiler's choice of order.
- Keep zero terms written out where they decide a sign or a NaN: `0.0 + x` turns `-0.0` into `0.0`, and `x * 0.0` is NaN for an infinite `x`.
- A refactor of a kernel is checked against the previous build's output, on `f32` and `f64` input and on input with samples that are not finite, before it is called the same bytes.

## Loops and slices

Walk slices instead of indexing a whole buffer with offsets. The bounds checks drop out, and the loop says what it reads.

- Parallel arrays: `zip`, or `izip!` from itertools for three or more. Traces and panels: `chunks_exact(n1)` and `chunks_exact_mut(n1)`, or rayon's `par_chunks_exact`. Fixed records (pairs, triples, a pick's five values): `as_chunks::<N>()`.
- Pass a helper the trace it works on (`&x[at..][..n1]`), not the buffer with an offset and a length. Cut a row once before the loop rather than adding `at + i` per sample.
- Neighbors: `windows(2)`, or carry the previous value through the loop instead of reading `a[i - 1]`. Disjoint borrows: `split_at_mut`, `split_first_mut`, `split_last_mut`.
- Element loops that copy or fill are `copy_from_slice`, `fill` and `copy_within`.
- `zip` stops at the shorter side, where an index would have panicked. Slice both sides to the exact range first, or use `zip_eq`, where a length mismatch should still be loud.
- Keep `enumerate` where the index is a number in its own right: a coordinate (`o + i as f64 * d`), a message, a time.
- Time the hot kernels before and after. A carried value written through a slice and read back cost about 8% in `plane::move_trace`, where computing into locals first was faster than the old loop.

## Types and checks

- A value that has been checked carries the check in its type: `Positive` for a finite interval above zero (from `Axis::interval` or `cli::positive`), `NonZeroUsize` for a count. A kernel takes the type, not a raw `f64` it must check again.
- An option is checked by its clap value parser, so Python and `gb chain`, which build their steps through the same commands, get the same check.
- Take `&[T]` or `&mut [T]`, not `&Vec<T>`, unless the function resizes.
- RSF-only rules (header keys, its limits and names) live in `gabbro-core/src/io/rsf.rs` and nowhere else.

## The command line

- Options take `--key=value` only, through `Tool::cli()`.
- A tool with two inputs takes the second as a positional argument and as a named option, so Python and `gb chain` can name it.
- Renames of C's option names wait for the pass after parity, with no aliases.

## Departures from C

The port may improve on C and need not match it byte for byte. Each departure is listed in `rust/compat/departures.txt` (or `example-departures.txt`) under a comment saying why, with a dated entry in `rust/README.md` (`TZ=America/Denver date "+%Y-%m-%d %H:%M %Z"`).

## Dependencies

A new crate passes `cargo deny check` (`rust/deny.toml`) and gets its row in `docs/design/dependency-policy.md`. faer is approved for linear algebra. zaft is not used: realfft and rustfft stay the FFTs.

## Before a PR

- In `rust/`: `cargo fmt --all` (CI checks it), `cargo clippy --workspace --all-targets --release` with no warnings, and `cargo test --release --workspace`.
- The reference suite and the examples against a mixed build, held to the departures: `python3 rust/compat/check_reference.py --build <mixed>` and `rust/compat/check_examples.py`. `--only <tool>` runs one tool's checks while working.
- `rust/compat/check_params.py` when a tool's options change, and `uvx pre-commit run --all-files`.
- PRs target the `rust` branch. Sign off every commit, merge commits too (`git merge --signoff`), and update a PR branch by merging, not by force-pushing.
