# ADR 0078: The Rust core: three crates, kernels as plain functions, Zarr by default, and clap as the interface

**Status:** proposed
**Date:** 2026-12-17
**Deciders:** aaronjgirard, jcapriot
**Related:** issue #188 and the rulings on it of 2026-12-01 and
2026-12-03 (the Rust core is the work of 1.0, which the records of
before 2026-12-06 call 2.0, `docs/versioning.md` sect. 8), PR #450 and the
maintainer's comment on it of 2026-12-16, PR #519 (the `rust`
branch), `rust/README.md`, ADR 0007 (platforms), ADR 0009 (the
pure-Python RSF), ADR 0032 (Zarr v3), ADR 0046 (the python seam),
ADR 0076 (per-tool hash), `docs/specs/chunkstore-v1.md`,
`docs/design/dependency-policy.md`, `PLAN.md` sect. 5.2, 5.5
and 6 (the flow engine), `docs/guide/rebuild-model.md`

## Context

The C tools can only be run as programs, so the python package
reaches them by writing an RSF file, starting a subprocess and
reading the result back, and RSF is the only way one tool hands data
to the next. The trial of issue #188 put a Rust core beside them with
five tools (`window`, `smooth`, `fft1`, `bandpass` and `transp`), a
`gb` command over it, and python bindings that call the same kernels
in process. It passes `tests/tools/test_reference.py` against a mixed
build (apart from the departures in `rust/compat/departures.txt`,
each one on purpose), and it is faster than C on most of the five
(the timings are in `rust/README.md`). Calling `smooth` or `bandpass`
on a small array from python goes from about 12 ms through a
subprocess to about 0.2 ms in process.

The maintainer ruled the Rust core the work of 1.0, the release of
the Seismica paper (issue #188, 2026-12-03, where it is called 2.0
from before the renumbering of 2026-12-06 in `docs/versioning.md`
sect. 8), and on 2026-12-16 agreed with the trial's file formats
and asked for this ADR as the first step. The work goes on the `rust`
branch (PR #519) as pull requests onto that branch, and the branch
goes to `main` once it reaches parity with the C tools. This ADR
records the shape that the rest of the port follows, so each tool's
pull request can be reviewed against it.

## Decision

1. The port is three crates under `rust/`.
   - `gabbro-core` is the library, in layers that only depend
     downward: the model (`Axis` and `Meta`, a hypercube's axes,
     free keys and history, with no knowledge of any file format),
     `kernels` (each tool's numerics), `io` (every reader and writer)
     and `pipeline` (a chain of steps in one pass, the one layer that
     uses both `kernels` and `io`).
   - `gabbro-cli` is each tool's `clap` command and pipeline step, as
     a library, plus the `gb` binary with one subcommand per tool.
     The python bindings use the same library, so they parse a step
     the same way `gb` does.
   - `gabbro-py` is the PyO3 bindings, built with maturin into one
     `abi3` wheel per platform (`import gabbro_rs`).

2. A kernel is a plain function over slices. Samples are in
   memory with axis 1 fastest, and a kernel is generic over `f32`
   and `f64` (complex where the tool needs it). Each tool's header
   rule is one core function from `Meta` to `Meta`, which `gb` and
   the python functions both call, so the two can't drift apart. A
   kernel knows nothing about files, threads it doesn't start itself
   (`rayon`), or the command line.

3. A named
   output is a Zarr v3 store following `docs/specs/chunkstore-v1.md`
   (version 2 of the store, with axis numbers and header keys as JSON
   numbers, and version 1 still read). A pipe carries an Arrow IPC
   stream. RSF is written for a name ending in `.rsf` or with
   `--format=rsf`. Stdin takes RSF or an Arrow stream (a store is a
directory, so it can't come on a pipe). An RSF output is
   packed unless `--rsf-reldatapath[=DIR]` or
   `--rsf-absdatapath[=DIR]` says where its samples go, and
   `GB_DATAPATH` is not read. Anything only RSF needs (nine axes at
   most, `data_format`, its reserved keys, its int limits on counts)
   lives in the RSF reader and writer alone, and a cube RSF can't
   hold is refused when the RSF writer is made. Element types are
   int8 to uint64, float32 and float64, complex64 and complex128.

4. `clap` is the interface, and `tool.toml` retires with the C
   tools. Every option takes its value after an `=`
   (`--n=1=256`, `--out=x.rsf`), per-axis options are `AXIS=VALUE`,
   and the one short option is `-o`. The command is installed as
   `gabbro`, with `gb` beside it as the short name, since the git
   plugin of oh-my-zsh (on in the `.zshrc` it installs) and Prezto's
   git module both define `alias gb='git branch'`, which wins over
   the binary in an interactive shell (`gb window` quietly makes a git
   branch named `window`). Scripts don't expand aliases, so `gb` keeps
   working there. Messages start with the tool's
   name (`window: ...`), and in a chain with the step that raised
   them. The registry (each tool's `clap` command, plus the little a
   tool declares that `clap` has no place for: what its inputs and
   outputs are, its `build_hash` and its device) is the one source.
   The python functions' signatures and stubs, the manual, the site's
   tool pages and the shell completions (`clap_complete`) are
   generated from it in place of `tool.toml`, and so is
   `gb <tool> --describe`, which prints the same JSON as before
   (PLAN sect. 5.2). The python-backed tools get a
   `clap` command that hands the call to the python package, as
   `gbcli_python_tool` does now. Until the C tools retire, a test
   checks that each ported tool's `clap` options and its `tool.toml`
   `[[param]]` rows name the same options, so the two don't drift
   while both exist.

5. Parity is the reference suite passing within tolerance. A ported
   tool is checked by `tests/tools/test_reference.py`
   against a mixed build, with `rust/compat/gb` putting the old
   `key=value` command line in front of the Rust tools (a test
   adapter that isn't shipped). Every failure is either fixed
   or listed in `rust/compat/departures.txt` with its reason, and ci
   fails on a new failure and on a listed departure that starts to
   pass. Where the arithmetic changes (the sum order, or `realfft` in
   place of PocketFFT) the tolerances of `PLAN.md` sect. 5.5 are the
   test. The `[[example]]` rows of each ported tool's `tool.toml` run
   against the Rust `gb` too.

6. A port keeps C's behavior and drops C's idioms. Each tool is first
   translated close to the C, so the reference suite can pin its
   behavior, and then reviewed for C semantics that leaked into the
   Rust: int limits that only existed for `int`, RSF limits outside
   the RSF code, float-only paths where the kernel is generic,
   hand-rolled thread blocks, fixed buffers and sentinel values. A
   bug the port finds in the C tool is filed as an issue on `main`,
   so `main` and `rust` don't quietly disagree, and the port fixes it
   instead of carrying it over.

7. Each crate gets its row in
   `docs/design/dependency-policy.md`, and `cargo deny` (advisories,
   licenses, bans and sources, with the policy in `rust/deny.toml`)
   runs in ci on every push to `rust`.

8. The python-backed tools stay python. `hypoloc`, `raytomo` and
   the rest move their I/O and their heavy kernels to `gabbro_rs` in
   process, one at a time, where it pays (`membrane`'s sparse solve,
   `ferayleigh` and `jointvs` through `faer`). The plotting tools and
   `convert` stay as they are. The GPU backends stay as they are
   until the CPU side has moved.

9. The flow engine stays python. It reads a core tool's description
   in process from `gabbro_rs` (the same dict `--describe` prints,
   with no subprocess), and keeps `--describe` for tools outside the
   core, such as a sibling's launcher or anyone else's binary. A
   flow's stages are built by each tool's own parser (the
   `StepSpec` that `gabbro_rs.chain` already uses), so a bad option
   fails when the flow file loads, with the tool's own message, and
   the generated `gabbro.tools` wrappers go away. The command-line
   text that goes in a task's key comes from the same code that turns
   python keywords into the tool's words, so the key and the call
   can't disagree. A task whose stages are all Rust tools runs as one
   `gb chain` process. Tasks still run as processes (in process is
   for the python actions), since an interrupt that removes a
   half-written output and the SLURM executor both rely on that.

10. `main` is merged into `rust` once a week, with the port's tools following any
    change `main` made to them and `departures.txt` updated. Tools are
    ported in batches of related tools, one pull request a batch,
    ordered so that shared pieces (the FFT helper, more than one
    input, the expression grammar of `math` and `headermath`) land
    before the tools that need them. The branch goes to `main` when:
    - every C tool is ported, and the reference suite passes on a
      build with no C tools apart from the listed departures,
    - `gb run` and the flow engine drive the Rust `gb`,
    - the CLI and the extension ship in one wheel per platform
      (cibuildwheel), so `pip install gabbro` needs no compiler.

    The weekly merge is a merge commit on a branch off `rust`,
    reviewed as its own pull request, and it goes in as a fast-forward
    to that commit (as #523 and #533 did), since GitHub can only
    squash or rebase a pull request. The branch goes to `main` the
    same way, as a merge that keeps the port's commits and not a
    squash: `main` has merge commits off, so the maintainer makes that
    merge locally through the admin bypass. A release then ships both,
    and the C tools retire after it.

## Consequences

- Shell scripts that call `gb` with `key=value` arguments need the
  `--key=value` form at 1.0. The shim shows the mapping is small
  (about 130 lines), but it is a test adapter and isn't shipped. A
  flow file names its stages through python calls, so it should
  barely change.
- The flow engine already digests a directory output whole
  (`tree_digest` in `flow/cache.py`), so a store works as a flow
  output now. What's left is its RSF-specific code (`rsf_binary`,
  `HDR_MAX` and where a sidecar goes), and the cost of fingerprinting
  every chunk file of a big store (about 119,000 files a TB at 8 MiB
  chunks), which hasn't been measured.
- ADR 0007 changes at 1.0: the core no longer needs only C99 and
  `make`, it needs a Rust toolchain to build (users install wheels),
  and Windows comes within reach, since only the standard streams
  ask a platform question (the trial's `rust` workflow already runs
  on Windows).
- ADR 0009 changes at 1.0: one wheel per platform in place of one
  `py3-none-any` wheel.
- ADR 0032 is extended: the store becomes the default output, and
  Arrow IPC is added on pipes.
- The dependency tree is about 226 third-party crates, mostly from
  `zarrs`, arrow and `pyo3`, all permissively licensed, and
  `cargo deny` rechecks them on every change.
- Results are not the same bits where the sum order or the FFT
  changed. They agree within the tolerances of `PLAN.md` sect. 5.5.
- About 60 C tools and their shared code (`gbcli.c`, `gbutil.c`,
  `gbexpr.c`, `libgb`) are left to translate and review, and
  `main` keeps changing them while the port goes on, which the weekly
  merge has to absorb.

## Open questions

- Where a tool's prose (`description`, `references`) and its
  examples live once `tool.toml` retires: the `clap` long help, or a
  small per-tool doc file that the manual builds from.
- Whether `gabbro.io.rsf` reads and writes through the core, which
  would retire the pure-Python reader of ADR 0009, or keeps it as a
  second, independent implementation, as issue #188 suggested.
- What `--describe` reports as `build_hash` (ADR 0076) for a Rust
  tool: a hash of its crate sources and `Cargo.lock`, or of the
  binary.
- Whether anything links to `libgb`'s exported functions
  (`libgb.sym`), which would need a C header over the Rust reader.
- Whether the `gb<tool>` links of the C build (`gbwindow`) come back
  beside `gabbro` and `gb`.
