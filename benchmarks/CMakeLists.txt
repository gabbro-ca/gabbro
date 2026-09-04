## the benchmarks: built with everything, run by hand.
##
## Written by Aaron Girard, Center for Wave Phenomena,
## Colorado School of Mines, September 2026.
##
## Copyright 2026 The gabbro authors
##
## Licensed under the Apache License, Version 2.0 (the "License");
## you may not use this file except in compliance with the License.
## You may obtain a copy of the License at
##
##     http://www.apache.org/licenses/LICENSE-2.0
##
## Unless required by applicable law or agreed to in writing, software
## distributed under the License is distributed on an "AS IS" BASIS,
## WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
## See the License for the specific language governing permissions and
## limitations under the License.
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
