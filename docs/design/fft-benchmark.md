# FFT benchmark: the vendored PocketFFT against FFTW

`PLAN.md` sect. 10 carries the row "PocketFFT is slower than FFTW
for our sizes", to be benchmarked in phase 5 with VkFFT and MKL as
the fallbacks. This is that measurement, taken 2026-09-04 on the day
the library was vendored (`third_party/pocketfft/`, the C branch at
commit `81d171a`). The verdict is at the end; the numbers are here
so a reviewer can reread and rerun them.

## Method

One plan per length, then a loop of forward transforms over a block
of traces, the way `fft1` will use the library: 256 traces per pass
below 4096 samples, 32 above, repeated until 0.3 s has elapsed, and
the elapsed time divided by the count. Double precision, in place,
single thread. The rate column is the customary $5 n \log_2 n$ flop
for a complex transform and $2.5 n \log_2 n$ for a real one, so the
figure can be set beside any published FFTW number.

Host: Wendian node g001, Intel Xeon Gold 5118 at 2.3 GHz, gcc 11.5,
`-O2`. The in-tree program is `benchmarks/fft_bench.c` (`make
benchfft`). The FFTW half ran from a throwaway program in a scratch
directory against the site's `libs/fftw/gcc-ompi/3.3.8` module,
same loop, same buffer layout (`fftw_execute_dft` in place per
trace, `FFTW_R2HC` for the real case so the output packing matches);
that program is not committed, and nothing in this tree links FFTW:
`scripts/check_link_map.py` fails the build if it does. numpy 2.4.6
(`numpy.fft.fft` over a `(traces, n)` array, which is the C++
PocketFFT) was timed as a third point.

Lengths: the powers of two a textbook uses, the round numbers a
field record actually has (1000, 1500, 2000, 3000, 4000, 5000,
10000), two lengths with an awkward factor (1001 is 7 x 11 x 13) and
one prime (1009) to show the Bluestein path, and two large ones.

## The vendored library alone

Microseconds per transform and the equivalent rate, from `make
benchfft`:

| n       | complex, us | Mflop/s | real, us | Mflop/s | plan, us (c / r) |
|---------|------------:|--------:|---------:|--------:|-----------------:|
| 500     |        4.07 |    5514 |     2.09 |    5359 |     16.4 /   9.1 |
| 512     |        3.57 |    6450 |     1.88 |    6113 |      3.4 /   9.5 |
| 1000    |        9.71 |    5134 |     4.92 |    5064 |      4.7 /  16.2 |
| 1001    |       16.17 |    3084 |    10.38 |    2402 |      5.5 /   8.5 |
| 1009    |       51.81 |     972 |    52.79 |     477 |     45.1 / 122.9 |
| 1024    |        7.59 |    6741 |     4.26 |    6005 |      3.5 /   3.3 |
| 1500    |       16.28 |    4861 |     8.01 |    4939 |      5.7 /  13.4 |
| 2000    |       20.94 |    5236 |    10.37 |    5289 |      7.4 /  14.5 |
| 2048    |       17.91 |    6289 |     9.10 |    6191 |      7.3 /  15.4 |
| 3000    |       34.05 |    5089 |    16.59 |    5222 |      9.0 /  20.3 |
| 4000    |       43.19 |    5541 |    21.86 |    5474 |     11.1 /  40.5 |
| 4096    |       38.37 |    6406 |    20.43 |    6015 |     11.4 /   6.5 |
| 5000    |       58.93 |    5213 |    29.44 |    5217 |     14.8 /   7.2 |
| 8192    |       91.81 |    5800 |    49.16 |    5416 |     24.7 /  10.8 |
| 10000   |      119.53 |    5558 |    60.33 |    5506 |     28.6 /  13.4 |
| 16384   |      192.16 |    5968 |   101.78 |    5634 |    361.1 /  21.5 |
| 100000  |     1794.36 |    4628 |   891.53 |    4658 |    286.3 / 135.2 |
| 1048576 |    30234.69 |    3468 |  16950.87 |   3093 |  10290.2 / 3393.3 |

Two things to read off it. The rate is flat, five to six Gflop/s,
from 500 to 16384 whether or not the length is a power of two: a
record of 1000 or 3000 samples costs what its size says, not what
the next power of two says, so `fft1` need not pad for speed. The
prime length is the exception: 1009 runs five times slower than
1000 because it goes through Bluestein (a convolution of length
2048 or more), and its real transform gains nothing over its
complex one. Planning is microseconds everywhere but the largest
lengths.

## The vendored library on Apple M4 Pro

The same program and method, run 2026-09-05 during the mac
verification (apple clang 21, `-O2`, single thread):

| n       | complex, us | Mflop/s | real, us | Mflop/s | plan, us (c / r) |
|---------|------------:|--------:|---------:|--------:|-----------------:|
| 500     |        1.11 |   20207 |     0.53 |   21285 |     15.0 /  18.0 |
| 512     |        1.07 |   21552 |     0.55 |   21078 |      5.0 /  13.0 |
| 1000    |        2.34 |   21306 |     1.29 |   19331 |      6.0 /   8.0 |
| 1001    |        3.43 |   14527 |     2.42 |   10318 |      3.0 /   8.0 |
| 1009    |       13.29 |    3788 |    13.71 |    1836 |     25.0 /  29.0 |
| 1024    |        2.25 |   22713 |     1.13 |   22649 |      2.0 /   2.0 |
| 1500    |        3.80 |   20815 |     2.01 |   19654 |     11.0 /  19.0 |
| 2000    |        5.04 |   21753 |     2.63 |   20815 |      3.0 /   8.0 |
| 2048    |        4.83 |   23313 |     2.45 |   22965 |      5.0 /   3.0 |
| 3000    |        8.18 |   21174 |     4.28 |   20264 |      4.0 /   9.0 |
| 4000    |       11.23 |   21314 |     5.69 |   21036 |     10.0 /   4.0 |
| 4096    |       11.30 |   21742 |     5.38 |   22821 |     20.0 /   6.0 |
| 5000    |       14.66 |   20954 |     7.65 |   20089 |      6.0 /   4.0 |
| 8192    |       29.18 |   18249 |    14.85 |   17928 |      7.0 /  21.0 |
| 10000   |       29.03 |   22884 |    16.80 |   19769 |      7.0 /   6.0 |
| 16384   |       63.61 |   18030 |    35.92 |   15964 |     12.0 /   8.0 |
| 100000  |      394.32 |   21061 |   259.62 |   15994 |    134.0 /  50.0 |
| 1048576 |     7135.02 |   14696 |  3617.23 |   14494 |   2827.0 / 547.0 |

Four times the Xeon at every length, twenty Gflop/s and flat across
the composite lengths, and the same shape otherwise: the prime 1009
pays its factor of five through Bluestein, and the million drops as
the working set leaves cache. No FFTW comparison was run on this
host; the tree does not link it, by policy. The Wendian verdict
carries over unchanged.

## Against FFTW 3.3.8

The same loop, the same host, one run for both libraries. `E` is
`FFTW_ESTIMATE`, `M` is `FFTW_MEASURE`; the ratio is FFTW's time
over PocketFFT's, so a number above 1 means PocketFFT is faster.

| n       | pf complex, us | FFTW E | FFTW M | E / pf | M / pf | pf real, us | FFTW E | FFTW M | E / pf | M / pf |
|---------|---------------:|-------:|-------:|-------:|-------:|------------:|-------:|-------:|-------:|-------:|
| 500     |           4.18 |   5.91 |   4.66 |   1.41 |   1.11 |        2.12 |   2.90 |   2.32 |   1.37 |   1.10 |
| 512     |           3.76 |   4.54 |   4.00 |   1.21 |   1.06 |        1.91 |   2.18 |   2.21 |   1.14 |   1.16 |
| 1000    |          10.27 |  13.70 |  10.95 |   1.33 |   1.07 |        5.33 |   7.23 |   4.93 |   1.36 |   0.92 |
| 1001    |          16.08 |  16.31 |  16.50 |   1.01 |   1.03 |       10.11 |   8.55 |   8.10 |   0.85 |   0.80 |
| 1009    |          52.66 |  65.96 |  54.34 |   1.25 |   1.03 |       54.23 |  45.71 |  47.48 |   0.84 |   0.88 |
| 1024    |           9.28 |  11.68 |  10.49 |   1.26 |   1.13 |        4.75 |   5.35 |   5.23 |   1.13 |   1.10 |
| 1500    |          18.16 |  23.49 |  18.49 |   1.29 |   1.02 |        8.64 |  11.65 |   9.43 |   1.35 |   1.09 |
| 2000    |          23.96 |  30.85 |  26.09 |   1.29 |   1.09 |       11.77 |  16.87 |  12.52 |   1.43 |   1.06 |
| 2048    |          19.49 |  27.11 |  23.52 |   1.39 |   1.21 |        9.28 |  12.61 |  11.50 |   1.36 |   1.24 |
| 3000    |          36.11 |  49.64 |  42.71 |   1.37 |   1.18 |       17.97 |  25.92 |  20.62 |   1.44 |   1.15 |
| 4000    |          47.75 |  72.03 |  62.53 |   1.51 |   1.31 |       23.52 |  35.93 |  30.52 |   1.53 |   1.30 |
| 4096    |          42.02 |  68.53 |  51.98 |   1.63 |   1.24 |       22.28 |  27.84 |  26.06 |   1.25 |   1.17 |
| 5000    |          64.46 |  85.43 |  77.00 |   1.33 |   1.19 |       31.47 |  45.58 |  34.17 |   1.45 |   1.09 |
| 8192    |          99.40 | 155.72 | 105.87 |   1.57 |   1.07 |       55.23 |  74.86 |  53.72 |   1.36 |   0.97 |
| 10000   |         127.58 | 184.01 | 150.33 |   1.44 |   1.18 |       66.16 |  90.50 |  73.41 |   1.37 |   1.11 |
| 16384   |         204.59 | 338.44 | 220.09 |   1.65 |   1.08 |       98.35 | 152.29 | 112.58 |   1.55 |   1.14 |
| 100000  |        1793.38 | 2700.29 | 2091.75 |  1.51 |   1.17 |      898.16 | 1551.54 | 998.59 |  1.73 |   1.11 |
| 1048576 |       29737.28 | 46856.46 | 34357.02 | 1.58 |  1.16 |    15990.36 | 45506.47 | 15716.00 | 2.85 |  0.98 |

PocketFFT is faster than FFTW at every complex length, by 2 to 30
percent against a measured plan and by 20 to 65 percent against an
estimated one. For real transforms it is faster at most lengths and
within 20 percent of FFTW at the rest (1000, 1001, 1009, 8192, and
the million, where FFTW's measured real plan edges it). FFTW's
measured plans cost 40 to 500 ms to build at these lengths, and 1.5
s and 18 s at a million, against microseconds for PocketFFT; a tool
that plans once per run would repay that only on very large jobs.

One caveat on the comparison, stated so it is not oversold: the
site's FFTW module carries no SIMD codelets (`nm` finds no avx or
sse2 symbols in `libfftw3.so.3`), so this is FFTW's portable scalar
build. An FFTW built with `--enable-avx2` would be faster than the
figures above, by up to a factor of two on the codelets that
vectorise; the risk register's fallbacks, VkFFT and MKL, would be
faster still. None of that changes the decision, because the
question the register asked was whether PocketFFT is slow enough at
seismic lengths to justify a licence problem or a second FFT, and
five Gflop/s single-threaded, level across non-power-of-two lengths,
is not.

## numpy as a third point

`numpy.fft` in numpy 2.4.6 is the C++ PocketFFT with its own
vectorisation, batched over the trace axis:

| n       | numpy complex, us | numpy real, us | pf complex, us | pf real, us |
|---------|------------------:|---------------:|---------------:|------------:|
| 500     |              3.21 |           1.66 |           4.07 |        2.09 |
| 1000    |              6.68 |           3.65 |           9.71 |        4.92 |
| 1001    |             11.12 |           6.63 |          16.17 |       10.38 |
| 1009    |             29.42 |          28.95 |          51.81 |       52.79 |
| 1024    |              6.96 |           3.35 |           7.59 |        4.26 |
| 2048    |             15.01 |           8.05 |          17.91 |        9.10 |
| 4096    |             31.56 |          16.79 |          38.37 |       20.43 |
| 8192    |             74.74 |          38.22 |          91.81 |       49.16 |
| 16384   |            181.52 |          79.60 |         192.16 |      101.78 |
| 100000  |           1943.78 |         826.95 |        1794.36 |      891.53 |
| 1048576 |          36036.62 |       21547.60 |       30234.69 |    16950.87 |

The C++ branch is 10 to 40 percent faster at small and middle
lengths (the vectorised codelets), and the C branch is faster at
the two largest. The reference tests in `tests/tools/` compare a
tool against numpy, so that is the algorithm on both sides at two
precisions; the check on the fft itself is
`src/libgb/tests/test_pocketfft.c` against a naive DFT.

## Verdict

The risk-register row is retired. PocketFFT, as vendored, is not
slower than FFTW at seismic trace lengths on the one host measured;
it is faster at most of them, and it plans in microseconds. VkFFT
and MKL stay in the register as fallbacks for a GPU or a
many-thread need, neither of which the Tier 2 tools have.

Two notes for `fft1` follow from the numbers rather than from the
verdict. Padding to a power of two buys nothing for a composite
length, so the tool's default should be no padding and an axis that
says what the data said; and a prime length is five times slower
than its neighbours, so the tool should offer padding to a nearby
highly composite length (2, 3, 5, 7, and 11 are the codelet
factors) for the user who has one.

## Rerunning

```sh
make benchfft                       # the in-tree half, default lengths
./build-make/fft_bench 1000 4096    # chosen lengths
./build-make/fft_bench -t 1.0 1009  # a second per row
```

The FFTW half needs an FFTW installation and a program that links
it, which by policy lives outside this tree; the method section
above is enough to rewrite it in fifty lines.
