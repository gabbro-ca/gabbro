/* the vendored fft against a naive dft: the copy in third_party/pocketfft computes what the definition says.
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
/* the vendored fft against a naive dft: the copy in third_party/pocketfft computes what the definition says.
 */
#include <math.h>
#include <stdlib.h>

#include "pocketfft/pocketfft.h"
#include "gbtest.h"

/* a vendored library nobody has run is not vendored. this holds the
 * copy in third_party/pocketfft to the definition of the transform,
 * evaluated the slow way, at lengths that walk every code path the
 * library has: the radix codelets (2, 3, 4, 5, 7, 11), the generic
 * odd-prime routine (13, 17), and bluestein for a length whose prime
 * factor is large (1009, 2003). the sign convention is pinned here
 * too: forward is exp(-2 pi i k n / N), the one numpy uses, so that
 * fft1 can state it in --describe and be believed. */

#define PI 3.14159265358979323846

/* a fixed pseudo-random sequence: the same numbers on every machine. */
static unsigned long long seed = 88172645463325252ULL;

static double rnd(void)
{
    seed ^= seed << 13;
    seed ^= seed >> 7;
    seed ^= seed << 17;
    return (double)(seed >> 11) / 9007199254740992.0 - 0.5;
}

/* the definition: X[k] = sum_n x[n] exp(-2 pi i k n / N), interleaved
 * re, im. the angle is reduced modulo N before the cosine so the
 * error stays near machine precision at every length. */
static void dft(const double *x, double *X, size_t n)
{
    size_t k, j;

    for (k = 0; k < n; k++) {
        double re = 0.0, im = 0.0;
        for (j = 0; j < n; j++) {
            double a  = -2.0 * PI * (double)((k * j) % n) / (double)n;
            double c  = cos(a), s = sin(a);
            re += x[2*j] * c - x[2*j+1] * s;
            im += x[2*j] * s + x[2*j+1] * c;
        }
        X[2*k]   = re;
        X[2*k+1] = im;
    }
}

/* max |got - want| over max |want|, the figure the checks bound. */
static double relerr(const double *got, const double *want, size_t n)
{
    double worst = 0.0, scale = 0.0;
    size_t i;

    for (i = 0; i < n; i++) {
        double d = fabs(got[i] - want[i]);
        if (d > worst)          worst = d;
        if (fabs(want[i]) > scale) scale = fabs(want[i]);
    }
    return scale > 0.0 ? worst / scale : worst;
}

static void check_complex(size_t n)
{
    double   *x    = malloc(2 * n * sizeof *x);
    double   *y    = malloc(2 * n * sizeof *y);
    double   *want = malloc(2 * n * sizeof *want);
    cfft_plan plan = make_cfft_plan(n);
    size_t    i;

    CHECK_NOT_NULL(plan);
    for (i = 0; i < 2 * n; i++) x[i] = rnd();
    dft(x, want, n);

    for (i = 0; i < 2 * n; i++) y[i] = x[i];
    CHECK_INT(cfft_forward(plan, y, 1.0), 0);
    CHECK(relerr(y, want, 2 * n) < 1e-11);

    /* backward with 1/n undoes it: the scale argument is honoured. */
    CHECK_INT(cfft_backward(plan, y, 1.0 / (double)n), 0);
    CHECK(relerr(y, x, 2 * n) < 1e-11);

    CHECK_INT((long long)cfft_length(plan), (long long)n);
    destroy_cfft_plan(plan);
    free(x); free(y); free(want);
}

/* the real transform packs its half spectrum fftpack-style:
 * r0, r1, i1, r2, i2, ..., and r_{n/2} alone when n is even. */
static void check_real(size_t n)
{
    double   *x    = malloc(n * sizeof *x);
    double   *y    = malloc(n * sizeof *y);
    double   *xc   = malloc(2 * n * sizeof *xc);
    double   *want = malloc(2 * n * sizeof *want);
    double   *pack = malloc(n * sizeof *pack);
    rfft_plan plan = make_rfft_plan(n);
    size_t    i, k;

    CHECK_NOT_NULL(plan);
    for (i = 0; i < n; i++) { x[i] = rnd(); xc[2*i] = x[i]; xc[2*i+1] = 0.0; }
    dft(xc, want, n);

    pack[0] = want[0];
    for (k = 1; 2 * k < n; k++) {
        pack[2*k-1] = want[2*k];
        pack[2*k]   = want[2*k+1];
    }
    if (n % 2 == 0) pack[n-1] = want[n];

    for (i = 0; i < n; i++) y[i] = x[i];
    CHECK_INT(rfft_forward(plan, y, 1.0), 0);
    CHECK(relerr(y, pack, n) < 1e-11);

    CHECK_INT(rfft_backward(plan, y, 1.0 / (double)n), 0);
    CHECK(relerr(y, x, n) < 1e-11);

    CHECK_INT((long long)rfft_length(plan), (long long)n);
    destroy_rfft_plan(plan);
    free(x); free(y); free(xc); free(want); free(pack);
}

int main(void)
{
    static const size_t lengths[] = {
        1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 13, 16, 17, 60, 64, 100, 101,
        128, 210, 256, 1000, 1001, 1009, 1024, 2003
    };
    size_t i;

    for (i = 0; i < sizeof lengths / sizeof lengths[0]; i++) {
        check_complex(lengths[i]);
        check_real(lengths[i]);
    }

    /* the sign convention, pinned on a signal whose spectrum is known
     * by hand: x[n] = exp(+2 pi i n / N) lands in bin 1 under a
     * forward transform with a negative exponent, and nowhere else. */
    {
        enum { N = 8 };
        double    x[2 * N];
        cfft_plan plan = make_cfft_plan(N);
        int       n;

        for (n = 0; n < N; n++) {
            x[2*n]   = cos(2.0 * PI * n / (double)N);
            x[2*n+1] = sin(2.0 * PI * n / (double)N);
        }
        CHECK_INT(cfft_forward(plan, x, 1.0), 0);
        CHECK(fabs(x[2] - (double)N) < 1e-12);      /* bin 1, real part */
        CHECK(fabs(x[3])             < 1e-12);
        CHECK(fabs(x[2*(N-1)])       < 1e-12);      /* not bin N-1     */
        destroy_cfft_plan(plan);
    }

    GBT_REPORT("test_pocketfft");
}
