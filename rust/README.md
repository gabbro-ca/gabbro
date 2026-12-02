# Rust spike

A library-first Rust core for gabbro, with five tools ported: `window`, `smooth`, `fft1`, `bandpass` and `transp`. The point of the spike is to check three things before porting anything else: that a Rust core can produce the same files as the C tools, that Python can call the same kernels in process on numpy arrays, and how the speed compares.

The motivation is in the outside review notes (`gabbro-review.md` and `gabbro-rust-core.md`, shared separately). In short, the C tools are only reachable as command-line programs, and RSF files are the only way tools pass data to each other.

## Layout

- `gabbro-core`: RSF reading and writing, the header grammar, the `GB_DATAPATH` placement rules, and the kernels. A kernel is a plain function over a slice in RSF order (axis 1 fastest), generic over `f32` and `f64` through the `Real` trait. No I/O in the kernels.
- `gabbro-cli`: the `gb` command, one `clap` subcommand per tool (`gb window --f1 300 --n1 400 in.rsf out.rsf`). RSF on stdin and stdout, so pipes work as before. It does not keep the old `key=value` grammar.
- `gabbro-py`: PyO3 bindings, built with maturin into one `abi3` wheel per platform (`import _gabbro_rs`).
- `compat/gb`: a test adapter, not part of the product. It puts the old `key=value` command line in front of the Rust tools so the existing test suites run unchanged against a mixed build.

## Building and testing

```sh
cd rust
cargo build --release                # target/release/gb
cargo test -p gabbro-core
uvx maturin build --release -m gabbro-py/Cargo.toml -o wheels
```

The reference suite runs the C suite against a mixed build: the five ported tools go to Rust through the adapter, everything else to the C `gb`.

```sh
make                                 # the C tools, in build-make/
mkdir -p /tmp/mixed && ln -sf "$PWD/rust/compat/gb" /tmp/mixed/gb
GB_C="$PWD/build-make/gb" python3 tests/tools/test_reference.py --build /tmp/mixed
```

## Results (2026-12-01)

The reference suite passes on both machines tested: 1111 checks, 0 failed (the 5 skips are optional Python dependencies and OpenMP, none in the ported tools). That is on macOS arm64 (Apple M5 Pro, Apple clang) and on Linux x86-64 (i9-14900K, gcc 15 with OpenMP).

Byte parity against the C tools, on packed outputs (header and binary):

- `window` and `transp` move bytes without arithmetic, so their output is identical in every case tested (386 parity cases for `transp`, element sizes 1 to 16).
- `smooth` is identical on both platforms. Apple clang fuses `acc += w*x` into a fused multiply-add on arm64 and gcc does not on x86-64, so the C output itself differs between the two. The port follows the local rule (`mul_add` on aarch64 only) to stay identical to the C build beside it. It would be cleaner to pick one rule everywhere.
- `fft1` and `bandpass` replace PocketFFT with `realfft`. Small and medium cases are identical. On large inputs a handful of values differ by 1 ulp (53 of 125M for `fft1` and 12 of 250M for `bandpass` on the Mac).

Speed on 1 GB of float32 (n1=2000, n2=125000), file in and file out, best of 3. The Mac's C build has no OpenMP, so C runs on one core there.

| tool | C (1 core) | Rust (1 core) | Rust (18 cores) |
|---|---|---|---|
| window | 0.23 s | 0.06 s | 0.06 s |
| smooth (rect1=10 rect2=3) | 6.67 s | 3.37 s | 0.64 s |
| fft1 | 0.51 s | 1.11 s | 0.45 s |
| bandpass (flo=5 fhi=60) | 0.95 s | 1.89 s | 0.53 s |
| transp (plane=12) | 1.79 s | 0.29 s | 0.20 s |

On Linux x86-64 (480 MB, n1=2000, one P-core pinned with `taskset`, then 8 threads for both, since that C build has OpenMP):

| tool | C (1) | Rust (1) | C (8) | Rust (8) |
|---|---|---|---|---|
| window | 0.09 s | 0.06 s | 0.09 s | 0.07 s |
| smooth | 5.88 s | 2.01 s | 5.58 s | 0.70 s |
| fft1 | 0.44 s | 0.50 s | 0.26 s | 0.36 s |
| bandpass | 0.71 s | 0.62 s | 0.31 s | 0.39 s |
| transp | 0.68 s | 0.27 s | 0.66 s | 0.22 s |

`window`, `smooth` and `transp` are faster from better algorithms alone. The FFT tools are about 2x slower than C on one Mac core at n1=2000. `realfft` keeps up with PocketFFT at powers of two (0.35 s against 0.38 s at n=2048) and falls behind at lengths with factors of 5, which are common trace lengths. On x86-64 the gap mostly closes. An investigation of the aarch64 gap is in progress.

Calling a tool from Python on a numpy array (in process) against writing an RSF file, running the tool, and reading the result back (subprocess), best of 5:

| case | C subprocess | Rust subprocess | Rust in process |
|---|---|---|---|
| smooth, 0.4 MB | 12.9 ms | 11.8 ms | 0.20 ms |
| bandpass, 0.4 MB | 13.0 ms | 11.8 ms | 0.17 ms |
| smooth, 64 MB | 183 ms | 88 ms | 8.8 ms |
| bandpass, 64 MB | 96 ms | 97 ms | 10.4 ms |

The in-process results are identical to the Rust CLI's.

## Python notes

- A native, C-contiguous, aligned float32 or float64 array is used in place, including a read-only `np.memmap` from `gabbro.io.rsf`. The GIL is released while a kernel runs.
- A split RSF file (binary at offset 0) maps aligned and is zero copy. A packed file puts its binary after a header of any length, so its memmap is often misaligned for float32, and the bindings copy it once (`np.require(..., requirements=["C", "A"])`).
- A big-endian `xdr_float` memmap and strided views are also converted once.
- `float64` input stays `float64`. `fft1` returns `complex128` for it.

## Cross-platform

The only platform-specific questions the core asks are about the standard streams: is stdin or stdout a regular file, which path is behind it, and is it the same file as a given path. These use the `filepath` and `same-file` crates (`/proc/self/fd` on Linux, `F_GETPATH` on macOS, `GetFinalPathNameByHandleW` on Windows). The node's physical memory, for the default memory budget, uses `sysconf` on unix and falls back to an 8 GiB default elsewhere. `gabbro-core` and `gb` type-check for `x86_64-pc-windows-msvc`, but nothing has run on Windows.

## Not done

- `ascii_float` input is refused.
- `--describe` and the flow engine's integration are not ported, so `gb run` still drives the C tools.
- `smooth` holds the whole array in memory, as the C tool does, and `window` reads a piped input whole (a file input is memory-mapped). `fft1`, `bandpass` and `transp` stream.
- No CI, no conda or PyPI packaging, and no Windows run.
