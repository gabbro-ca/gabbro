/* the bandpass tool: Zero-phase Butterworth bandpass along axis 1.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static int fail_msg(const char *msg)
{
    fprintf(stderr, "bandpass: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* the amplitude response at frequency f, raised to passes. design=
 * cascade multiplies the two cuts, and a corner that was not given
 * passes everything on its side. design=band is the analog band-pass
 * of the order-n low-pass by s -> (s^2 + w0^2)/(s B): |H| =
 * 1/sqrt(1 + x^(2 n)), x = (f^2 - flo fhi)/(f (fhi - flo)), zero at
 * f = 0. */
static double response(double f, double flo, double fhi,
                       int nlo, int nhi, int band, int passes)
{
    double h = 1.0;

    if (band) {
        double x;

        if (!(f > 0.0)) return 0.0;
        x = (f * f - flo * fhi) / (f * (fhi - flo));
        h = 1.0 / sqrt(1.0 + pow(x, 2.0 * (double)nlo));
    } else {
        if (flo > 0.0)
            h *= f > 0.0
               ? 1.0 / sqrt(1.0 + pow(flo / f, 2.0 * (double)nlo))
               : 0.0;
        if (fhi > 0.0)
            h *= 1.0 / sqrt(1.0 + pow(f / fhi, 2.0 * (double)nhi));
    }
    return passes == 1 ? h : pow(h, (double)passes);
}

/* design=band: the smallest |real part|, in cycles per unit, of the
 * band-pass poles. the low-pass poles q = exp(i th), th = pi/2 +
 * pi (2k+1)/(2n), go to s = (q b +- sqrt(q^2 b^2 - 4 f0^2))/2 with
 * b = fhi - flo and f0^2 = flo fhi. */
static double band_rate(double flo, double fhi, int n)
{
    double b    = fhi - flo;
    double f02  = flo * fhi;
    double rate = HUGE_VAL;
    int    k, sg;

    for (k = 0; k < n; k++) {
        double th = M_PI / 2.0
                  + M_PI * (double)(2 * k + 1) / (2.0 * (double)n);
        double wr = b * b * cos(2.0 * th) - 4.0 * f02;
        double wi = b * b * sin(2.0 * th);
        double sr = sqrt((hypot(wr, wi) + wr) / 2.0);

        for (sg = -1; sg <= 1; sg += 2) {
            double re = fabs((b * cos(th) + (double)sg * sr) / 2.0);

            if (re < rate) rate = re;
        }
    }
    return rate;
}

/* the next length at or above n with no prime factor beyond 11: the
 * ones pocketfft has a codelet for. */
static int good_size(int n)
{
    for (;;) {
        int m = n;
        int p;
        static const int primes[] = { 2, 3, 5, 7, 11 };

        for (p = 0; p < 5; p++)
            while (m % primes[p] == 0) m /= primes[p];
        if (m == 1) return n;
        n++;
    }
}

/* pad=y: the samples past which the impulse response is negligible.
 * the magnitude's singularities nearest the real frequency axis sit
 * fc sin(pi/(2 n)) from it (design=band: band_rate), so the response
 * decays as exp(-2 pi rate |t|), and ln(1e6) of those is a
 * millionth; passes= changes the power, not the poles. a response
 * that goes as |f|^m at zero frequency, m = nlo passes, has a kink
 * there when m is odd, whose tail falls only as a power of t: never
 * less than the trace. */
static double effective_len(double flo, double fhi, int nlo, int nhi,
                            int band, int passes, double d, int n)
{
    double rate = HUGE_VAL, len;

    if (band) {
        rate = band_rate(flo, fhi, nlo);
    } else {
        if (flo > 0.0) rate = flo * sin(M_PI / (2.0 * (double)nlo));
        if (fhi > 0.0 && fhi * sin(M_PI / (2.0 * (double)nhi)) < rate)
            rate = fhi * sin(M_PI / (2.0 * (double)nhi));
    }
    len = ceil(log(1e6) / (2.0 * M_PI * rate * d));
    if ((band || flo > 0.0) && (nlo * passes) % 2 != 0 && len < (double)n)
        len = (double)n;
    return len;
}

/* fftpack's half-complex order, r0 r1 i1 r2 i2 ... (r_{n/2}): scale
 * the bin holding frequency k/(n d) by h[k]. */
static void scale_half(double *hc, const double *h, int n)
{
    int k;

    hc[0] *= h[0];
    for (k = 1; 2 * k < n; k++) {
        hc[2 * k - 1] *= h[k];
        hc[2 * k]     *= h[k];
    }
    if (n % 2 == 0) hc[n - 1] *= h[n / 2];
}

/* one trace filtered in place: zero-padded to nfft (nfft = nin when
 * pad=n), transformed, the bins scaled, transformed back, and the
 * first nin samples kept. the trace is ft for a float input and dt
 * for a double one (the other is NULL); hc is this thread's scratch. */
static int filter_trace(float *ft, double *dt, const double *h,
                        double *hc, rfft_plan plan, int nin, int nfft)
{
    int i;

    for (i = 0; i < nin; i++)  hc[i] = dt ? dt[i] : (double)ft[i];
    for (i = nin; i < nfft; i++) hc[i] = 0.0;
    if (rfft_forward(plan, hc, 1.0) != 0) return -1;
    scale_half(hc, h, nfft);
    if (rfft_backward(plan, hc, 1.0 / (double)nfft) != 0) return -1;
    for (i = 0; i < nin; i++) {
        if (dt) dt[i] = hc[i];
        else    ft[i] = (float)hc[i];
    }
    return 0;
}

int gb_tool_bandpass(int argc, char **argv)
{
    gb_args    a;
    gb_error   e;
    gb_file   *in   = NULL;
    gb_file   *out  = NULL;
    float     *data = NULL;
    double    *ddat = NULL;      /* a double input's block */
    double    *hc   = NULL;
    double    *h    = NULL;
    rfft_plan *plan = NULL;
    gb_axis    ax1;
    double     flo, fhi, nyq;
    int        nlo, nhi, nin, nfft, nc, k, nthr, nblk, t, pad, dbl;
    int        band, passes;
    const char *design;
    int64_t    total, ntr, tr;
    ssize_t    got;
    int        rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("bandpass"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("bandpass", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("bandpass"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("bandpass %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("bandpass"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "flo") && !gbcli_has(&a, "fhi")) {
        rc = fail_msg("no flo= or fhi= names a corner");
        goto done;
    }
    flo = gbcli_float(&a, "flo", 0.0);
    fhi = gbcli_float(&a, "fhi", 0.0);
    nlo    = gbcli_int(&a, "nlo", 4);
    nhi    = gbcli_int(&a, "nhi", 4);
    pad    = gbcli_bool(&a, "pad", 0);
    passes = gbcli_int(&a, "passes", 1);
    design = gbcli_str(&a, "design", "cascade");
    band   = strcmp(design, "band") == 0;
    if (passes < 1) {
        rc = fail_msg("passes= counts the times the response is applied; "
                      "at least 1");
        goto done;
    }
    if (gbcli_has(&a, "flo") && !(flo > 0.0)) {
        rc = fail_msg("flo= must be a positive frequency");
        goto done;
    }
    if (gbcli_has(&a, "fhi") && !(fhi > 0.0)) {
        rc = fail_msg("fhi= must be a positive frequency");
        goto done;
    }
    if (nlo < 1 || nhi < 1) {
        rc = fail_msg("nlo= and nhi= are orders; at least 1");
        goto done;
    }
    if (flo > 0.0 && fhi > 0.0 && flo >= fhi) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "bandpass: flo=%s is at or above fhi=%s, an "
                "empty band\n", num(b1, flo), num(b2, fhi));
        rc = 1;
        goto done;
    }
    /* the band design has one order and needs both corners: it is the
     * order-n low-pass carried to the band the two corners bound */
    if (band) {
        if (!(flo > 0.0) || !(fhi > 0.0)) {
            rc = fail_msg("design=band needs both corners, flo= and fhi=");
            goto done;
        }
        if (gbcli_has(&a, "nlo") && gbcli_has(&a, "nhi") && nlo != nhi) {
            rc = fail_msg("design=band has one order: give nlo= and nhi= "
                          "the same, or one of them");
            goto done;
        }
        if (gbcli_has(&a, "nhi") && !gbcli_has(&a, "nlo")) nlo = nhi;
        nhi = nlo;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("bandpass", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        fprintf(stderr, "bandpass: " GB_REAL_TAKES "; %s (a complex spectrum "
                "already has fft1's axis to window)\n", gb_dd_advice(in));
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples to filter");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    nyq = 1.0 / (2.0 * ax1.d);
    if (flo >= nyq || fhi >= nyq) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "bandpass: a corner at or past the Nyquist "
                "1/(2 d1) = %s cuts nothing\n", num(b1, nyq));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0) {
        rc = fail_msg("the input holds nothing to filter");
        goto done;
    }
    /* pad=y: the transform reaches past the trace by the filter's
     * effective length, so its end no longer wraps onto its start */
    nfft = nin;
    if (pad) {
        double len = effective_len(flo, fhi, nlo, nhi, band, passes,
                                   ax1.d, nin);

        if (!(len <= (double)(INT_MAX / 2 - nin))) {
            char b1[GB_NUM_MAX];

            fprintf(stderr, "bandpass: pad=y needs a transform of %s "
                    "samples, more than an int counts\n",
                    num(b1, len + (double)nin));
            rc = 1;
            goto done;
        }
        nfft = good_size(nin + (int)len);
    }

    /* a block of traces in memory at a time, a few per thread (a raw
     * day of a dense array is larger than the node it runs on),
     * filtered in parallel with a plan and a scratch row per thread. */
    ntr  = total / nin;
    nc   = nfft / 2 + 1;
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    nblk = 4 * nthr;
    if (nblk > ntr) nblk = (int)ntr;
    if (dbl) ddat = malloc((size_t)nblk * (size_t)nin * sizeof *ddat);
    else     data = malloc((size_t)nblk * (size_t)nin * sizeof *data);
    hc   = malloc((size_t)nthr * (size_t)nfft * sizeof *hc);
    h    = malloc((size_t)nc * sizeof *h);
    plan = calloc((size_t)nthr, sizeof *plan);
    if ((data == NULL && ddat == NULL) || hc == NULL || h == NULL ||
        plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (t = 0; t < nthr; t++) {
        plan[t] = make_rfft_plan((size_t)nfft);
        if (plan[t] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }

    for (k = 0; k < nc; k++)
        h[k] = response((double)k / ((double)nfft * ax1.d),
                        flo, fhi, nlo, nhi, band, passes);

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("bandpass", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("bandpass"), &a, 1, &e) != 0) {
        rc = gbcli_fail("bandpass", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("bandpass", &e);
        goto done;
    }

    for (tr = 0; tr < ntr; tr += nblk) {
        const int nb  = ntr - tr < nblk ? (int)(ntr - tr) : nblk;
        int       bad = 0;
        int       b;

        got = dbl ? gb_read_reals(in, ddat, (size_t)nb * (size_t)nin, &e)
                  : gb_read_floats(in, data, (size_t)nb * (size_t)nin, &e);
        if (got < 0) { rc = gbcli_fail("bandpass", &e); goto done; }
        if (got < (ssize_t)nb * nin) {
            rc = fail_msg("the input ended early");
            goto done;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
        for (b = 0; b < nb; b++) {
            size_t at = (size_t)b * (size_t)nin;
            int    th = 0;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            if (filter_trace(dbl ? NULL : data + at, dbl ? ddat + at : NULL,
                             h, hc + (size_t)th * (size_t)nfft, plan[th],
                             nin, nfft) != 0)
                bad = 1;
        }
        if (bad) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        got = dbl ? gb_write_reals(out, ddat, (size_t)nb * (size_t)nin, &e)
                  : gb_write_floats(out, data, (size_t)nb * (size_t)nin, &e);
        if (got < 0) {
            rc = gbcli_fail("bandpass", &e);
            goto done;
        }
    }

done:
    free(data);
    free(ddat);
    free(hc);
    free(h);
    if (plan) {
        for (t = 0; t < nthr; t++) if (plan[t]) destroy_rfft_plan(plan[t]);
        free(plan);
    }
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("bandpass", &e);
    gbcli_free(&a);
    return rc;
}
