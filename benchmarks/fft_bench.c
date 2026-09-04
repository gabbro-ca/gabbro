/* the fft benchmark: microseconds per transform, and the equivalent mflop/s, at the lengths seismic data comes in.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
/* the fft benchmark: microseconds per transform, and the equivalent mflop/s, at the lengths seismic data comes in.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>

#include "pocketfft/pocketfft.h"

/* PLAN.md sect. 10 lists "pocketfft is slower than fftw for our
 * sizes" as a risk, to be benchmarked in phase 5. this is the
 * in-tree half of that measurement: the vendored fft alone, timed
 * the way fft1 will use it (one plan, many traces), at trace lengths
 * a seismic record has, powers of two and not, and one prime length
 * to show the bluestein path. the out-of-tree half, the same loop
 * against fftw, cannot live here (nothing in this tree links fftw,
 * and scripts/check_link_map.py fails the build if it does); the
 * numbers from both are recorded in docs/design/fft-benchmark.md.
 *
 *     fft_bench                  the default lengths, 0.3 s per row
 *     fft_bench 1024 4096        these lengths
 *     fft_bench -t 1.0 1024      a second per row
 *
 * the rate is the customary 5 n log2 n flop for a complex transform
 * and half that for a real one, so that a reader can set the number
 * beside any published fftw figure. */

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}

static void fill(double *x, size_t n)
{
    size_t i;
    for (i = 0; i < n; i++) x[i] = sin(0.001 * (double)i) + 0.1 * (double)(i % 7);
}

/* run fn over a buffer of `ntr` traces until `budget` seconds have
 * passed, and return the microseconds one transform took. */
static double time_complex(size_t n, size_t ntr, double budget, double *plan_us)
{
    double   *buf = malloc(2 * n * ntr * sizeof *buf);
    double    t0, t1, elapsed = 0.0;
    size_t    done = 0, i;
    cfft_plan plan;

    t0   = now();
    plan = make_cfft_plan(n);
    *plan_us = 1e6 * (now() - t0);

    fill(buf, 2 * n * ntr);
    while (elapsed < budget) {
        t0 = now();
        for (i = 0; i < ntr; i++) cfft_forward(plan, buf + 2 * n * i, 1.0);
        t1 = now();
        elapsed += t1 - t0;
        done    += ntr;
    }
    destroy_cfft_plan(plan);
    free(buf);
    return 1e6 * elapsed / (double)done;
}

static double time_real(size_t n, size_t ntr, double budget, double *plan_us)
{
    double   *buf = malloc(n * ntr * sizeof *buf);
    double    t0, t1, elapsed = 0.0;
    size_t    done = 0, i;
    rfft_plan plan;

    t0   = now();
    plan = make_rfft_plan(n);
    *plan_us = 1e6 * (now() - t0);

    fill(buf, n * ntr);
    while (elapsed < budget) {
        t0 = now();
        for (i = 0; i < ntr; i++) rfft_forward(plan, buf + n * i, 1.0);
        t1 = now();
        elapsed += t1 - t0;
        done    += ntr;
    }
    destroy_rfft_plan(plan);
    free(buf);
    return 1e6 * elapsed / (double)done;
}

static void row(size_t n, double budget)
{
    /* enough traces that one pass is well above the clock's grain,
     * and few enough that the buffer stays in a sensible cache. */
    size_t ntr = n < 4096 ? 256 : 32;
    double cplan, rplan;
    double cus = time_complex(n, ntr, budget, &cplan);
    double rus = time_real(n, ntr, budget, &rplan);
    double lg  = log((double)n) / log(2.0);
    double cmf = 5.0 * (double)n * lg / cus;         /* mflop/s, complex */
    double rmf = 2.5 * (double)n * lg / rus;         /* mflop/s, real    */

    printf("%8zu %12.2f %10.0f %12.2f %10.0f %10.1f %10.1f\n",
           n, cus, cmf, rus, rmf, cplan, rplan);
}

int main(int argc, char **argv)
{
    static const size_t defaults[] = {
        500, 512, 1000, 1001, 1009, 1024, 1500, 2000, 2048, 3000,
        4000, 4096, 5000, 8192, 10000, 16384, 100000, 1048576
    };
    double budget = 0.3;
    int    i, any = 0;

    printf("%8s %12s %10s %12s %10s %10s %10s\n",
           "n", "complex_us", "mflop/s", "real_us", "mflop/s",
           "cplan_us", "rplan_us");
    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-t") == 0 && i + 1 < argc) {
            budget = atof(argv[++i]);
            continue;
        }
        row((size_t)strtoull(argv[i], NULL, 10), budget);
        any = 1;
    }
    if (!any)
        for (size_t k = 0; k < sizeof defaults / sizeof defaults[0]; k++)
            row(defaults[k], budget);
    return 0;
}
