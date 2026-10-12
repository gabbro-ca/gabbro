## the benchmarks: built with everything, run by hand.
##
## Written by Aaron Girard, Center for Wave Phenomena,
## Colorado School of Mines, September 2026.
## Updated October 2026.
##
## Copyright 2026 The gabbro authors
##
## SPDX-License-Identifier: Apache-2.0
## SPDX-FileCopyrightText: 2026 The gabbro authors
## Provenance: original work.

## the benchmarks: built with everything, run by hand.

## the fft benchmark of PLAN sect. 10, the vendored fft at seismic
## trace lengths. `make benchfft` is the Makefile's spelling; its
## numbers live in docs/design/fft-benchmark.md.
add_executable(fft_bench fft_bench.c)
target_link_libraries(fft_bench PRIVATE ${GB_LIB} gb_flags)
target_include_directories(fft_bench PRIVATE ${CMAKE_SOURCE_DIR}/third_party)
