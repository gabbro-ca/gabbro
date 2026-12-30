/* the matchfilter tool: The Wiener matching filter that takes one gather to another: a source wavelet from recorded and modelled traces.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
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

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#define PROG "matchfilter"

/* no multiply and add may fuse, so arm64 and x86-64 builds give the
 * same bits: clang on arm64 fuses them by default, and gcc does not
 * without an fma target */
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

/* the next length at or above n with no prime factor beyond 11, as
 * fft1 takes it; -1 past an int */
static int good_size(int n)
{
    for (;;) {
        int m = n;
        int p;
        static const int primes[] = { 2, 3, 5, 7, 11 };

        for (p = 0; p < 5; p++)
            while (m % primes[p] == 0) m /= primes[p];
        if (m == 1)       return n;
        if (n == INT_MAX) return -1;
        n++;
    }
}

static int refuse(const char *msg)
{
    fprintf(stderr, PROG ": %s\n", msg);
    return 1;
}

/* a number for a message, never an exponent */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* bin k of a half-complex spectrum of nf (fftpack order) */
static void bin_of(const double *hc, int k, int nf, double *re, double *im)
{
    if (k == 0)              { *re = hc[0];          *im = 0.0; }
    else if (2 * k == nf)    { *re = hc[nf - 1];     *im = 0.0; }
    else                     { *re = hc[2 * k - 1];  *im = hc[2 * k]; }
}

/* the l2 norm of n samples */
static double norm2(const double *x, int n)
{
    double s = 0.0;
    int    k;

    for (k = 0; k < n; k++) s += x[k] * x[k];
    return sqrt(s);
}

int gb_tool_matchfilter(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in   = NULL, *gin = NULL, *out = NULL, *spec = NULL;
    const char *gname, *spath = NULL;
    gb_axis     ax1, gx1;
    rfft_plan   plan = NULL;
    double     *d = NULL, *g = NULL, *nre = NULL, *nim = NULL, *den = NULL, *hc = NULL, *w = NULL;
    gb_complex *cw = NULL;
    double      eps, fmin, fmax, tmin, tmax, taper, df, mean, dn, gn, dr, di, gr, gi, s;
    int         n1, nf, nc, k, jmin, jmax, nlag, nband, ntap, norm, lagok, used = 0;
    int64_t     total, ntr, i;
    ssize_t     got;
    char        b1[GB_NUM_MAX], b2[GB_NUM_MAX];
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find(PROG), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail(PROG, &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find(PROG));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf(PROG " %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find(PROG), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    gname = gbcli_str(&a, "green", NULL);
    if (gname == NULL || gname[0] == '\0') {
        gbcli_free(&a);
        return refuse("green= must name the modelled gather, the one the filter takes to the input");
    }
    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    gin = gb_open_read(gname, &e);
    if (gin == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    if (gb_real_kind(gin) == GB_REAL_NONE) {
        gb_refuse_type(PROG, gin, NULL, "green= is not float or double data");
        rc = 1;
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    gx1 = gb_axis_get(gin, 1);
    n1  = ax1.n;
    if (n1 < 2 || !(ax1.d > 0.0)) {
        rc = refuse("a gather needs time on axis 1, two samples or more at a positive interval");
        goto done;
    }
    total = gb_size(in);
    if (gx1.n != n1 || gx1.d != ax1.d || gx1.o != ax1.o || gb_size(gin) != total) {
        fprintf(stderr, PROG ": green= must have the input's time axis and traces: it has n1=%d d1=%s o1=%s "
                "and %lld samples, the input n1=%d d1=%s o1=%s and %lld\n", gx1.n, num(b1, gx1.d),
                num(b2, gx1.o), (long long)gb_size(gin), n1, num(b1, ax1.d), num(b2, ax1.o),
                (long long)total);
        rc = 1;
        goto done;
    }
    ntr = total / n1;

    nf = n1 > INT_MAX / 2 ? -1 : good_size(2 * n1);
    if (nf < 0) { rc = refuse("a trace too long to transform"); goto done; }
    if (gbcli_has(&a, "nfft")) {
        nf = gbcli_int(&a, "nfft", nf);
        if (nf < 2 * n1 - 1) {
            fprintf(stderr, PROG ": nfft= is the padded length of the transform, at least %d (twice the trace's %d "
                    "samples less one), so that no lag wraps\n", 2 * n1 - 1, n1);
            rc = 1;
            goto done;
        }
    }
    nc    = nf / 2 + 1;
    df    = 1.0 / ((double)nf * ax1.d);
    eps   = gbcli_float(&a, "eps", 0.01);
    fmin  = gbcli_float(&a, "fmin", 0.0);
    fmax  = gbcli_float(&a, "fmax", df * (double)(nc - 1));
    tmin  = gbcli_float(&a, "tmin", -ax1.d * (double)(n1 - 1));
    tmax  = gbcli_float(&a, "tmax", ax1.d * (double)(n1 - 1));
    taper = gbcli_float(&a, "taper", 0.0);
    norm  = gbcli_bool(&a, "norm", 0);
    if (eps < 0.0) { rc = refuse("eps= is not negative: 0 divides by the green's functions' power alone"); goto done; }
    if (!(fmax > fmin) || fmin < 0.0) {
        rc = refuse("fmin= and fmax= give the band whose mean power eps= scales, fmin= from 0 and below fmax=");
        goto done;
    }
    /* the lags and the taper are held to the traces while they are
     * doubles: lround of nan, or of one past long, is unspecified
     * (C11 7.12.9.7), and a value past int has no conversion */
    lagok = fabs(tmin / ax1.d) < (double)n1 && fabs(tmax / ax1.d) < (double)n1;
    jmin  = lagok ? (int)lround(tmin / ax1.d) : 0;
    jmax  = lagok ? (int)lround(tmax / ax1.d) : 0;
    if (!lagok || jmax < jmin || jmin < -(n1 - 1) || jmax > n1 - 1) {
        fprintf(stderr, PROG ": tmin= and tmax= give the lags written, tmin= at or below tmax=, within the %s s "
                "each way that traces of %d samples hold\n", num(b1, ax1.d * (double)(n1 - 1)), n1);
        rc = 1;
        goto done;
    }
    nlag = jmax - jmin + 1;
    ntap = taper >= 0.0 && taper / ax1.d <= (double)nlag ? (int)lround(taper / ax1.d) : -1;
    if (gbcli_output_named(&a, "specout", &spath, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    if (ntap < 0 || 2 * ntap > nlag) {
        rc = refuse("taper= is the length of the cosine at each end of the window, from 0 to half of it");
        goto done;
    }

    d   = malloc((size_t)nf * sizeof *d);
    g   = malloc((size_t)nf * sizeof *g);
    hc  = malloc((size_t)nf * sizeof *hc);
    nre = calloc((size_t)nc, sizeof *nre);
    nim = calloc((size_t)nc, sizeof *nim);
    den = calloc((size_t)nc, sizeof *den);
    w   = malloc((size_t)nlag * sizeof *w);
    cw  = malloc((size_t)nc * sizeof *cw);
    plan = make_rfft_plan((size_t)nf);
    if (!d || !g || !hc || !nre || !nim || !den || !w || !cw || plan == NULL) {
        rc = refuse("out of memory");
        goto done;
    }

    /* the sums over the traces: conj(G) D and |G|^2 at every bin */
    for (i = 0; i < ntr; i++) {
        got = gb_read_reals(in, d, (size_t)n1, &e);
        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (got < n1) { rc = refuse("the input ended early"); goto done; }
        got = gb_read_reals(gin, g, (size_t)n1, &e);
        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (got < n1) { rc = refuse("green= ended early"); goto done; }
        dn = norm2(d, n1);
        gn = norm2(g, n1);
        if (!(dn > 0.0) || !(gn > 0.0) || !isfinite(dn) || !isfinite(gn)) continue;
        for (k = n1; k < nf; k++) d[k] = g[k] = 0.0;
        if (norm)
            for (k = 0; k < n1; k++) {
                d[k] /= dn;
                g[k] /= gn;
            }
        if (rfft_forward(plan, d, 1.0) != 0 || rfft_forward(plan, g, 1.0) != 0) {
            rc = refuse("the transform failed");
            goto done;
        }
        for (k = 0; k < nc; k++) {
            bin_of(d, k, nf, &dr, &di);
            bin_of(g, k, nf, &gr, &gi);
            nre[k] += gr * dr + gi * di;
            nim[k] += gr * di - gi * dr;
            den[k] += gr * gr + gi * gi;
        }
        used++;
    }
    if (used == 0) {
        rc = refuse("no trace pair holds samples in both gathers, so there is nothing to match");
        goto done;
    }

    /* W = sum conj(G) D / (sum |G|^2 + eps times its mean over the band) */
    mean  = 0.0;
    nband = 0;
    for (k = 0; k < nc; k++)
        if (df * k >= fmin && df * k <= fmax) {
            mean += den[k];
            nband++;
        }
    if (nband == 0) { rc = refuse("fmin= to fmax= holds no frequency of the transform"); goto done; }
    mean /= (double)nband;
    if (!(mean > 0.0)) { rc = refuse("the green's functions hold no power in fmin= to fmax="); goto done; }
    for (k = 0; k < nc; k++) {
        s = den[k] + eps * mean;
        nre[k] = s > 0.0 ? nre[k] / s : 0.0;
        nim[k] = s > 0.0 ? nim[k] / s : 0.0;
        cw[k].re = (float)nre[k];
        cw[k].im = (float)nim[k];
    }
    hc[0] = nre[0];
    for (k = 1; k < nc; k++) {
        if (2 * k == nf) hc[nf - 1] = nre[k];
        else {
            hc[2 * k - 1] = nre[k];
            hc[2 * k]     = nim[k];
        }
    }
    if (rfft_backward(plan, hc, 1.0 / (double)nf) != 0) { rc = refuse("the transform failed"); goto done; }
    for (k = 0; k < nlag; k++) {
        int j = jmin + k;

        w[k] = hc[j < 0 ? j + nf : j];
    }
    for (k = 0; k < ntap; k++) {
        double t = 0.5 - 0.5 * cos(M_PI * (double)k / (double)ntap);

        w[k]            *= t;
        w[nlag - 1 - k] *= t;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find(PROG), &a, 1, &e) != 0 || gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    {
        gb_axis lax = ax1, one;
        int     ax;

        lax.n     = nlag;
        lax.o     = ax1.d * (double)jmin;
        lax.label = "Lag";
        if (gb_axis_set(out, 1, lax, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
        memset(&one, 0, sizeof one);
        one.n = 1;
        one.d = 1.0;
        for (ax = 2; ax <= gb_ndim(in); ax++)
            if (gb_axis_set(out, ax, one, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    }
    if (gb_write_reals(out, w, (size_t)nlag, &e) < 0) { rc = gbcli_fail(PROG, &e); goto done; }

    if (spath != NULL) {
        gb_axis fax;
        int     ax;

        spec = gb_open_write(spath, &e);
        if (spec == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        if (gbcli_stamp(spec, gb_tool_find(PROG), &a, 1, &e) != 0 || gb_copy_meta(in, spec, &e) != 0
            || gb_format_set(spec, GB_NATIVE_COMPLEX, &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
        memset(&fax, 0, sizeof fax);
        fax.n     = nc;
        fax.d     = df;
        fax.o     = 0.0;
        fax.label = "Frequency";
        fax.unit  = "Hz";
        if (gb_axis_set(spec, 1, fax, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
        for (ax = 2; ax <= gb_ndim(in); ax++) {
            gb_axis one;

            memset(&one, 0, sizeof one);
            one.n = 1;
            one.d = 1.0;
            if (gb_axis_set(spec, ax, one, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
        }
        if (gb_write_complex(spec, cw, (size_t)nc, &e) < 0) { rc = gbcli_fail(PROG, &e); goto done; }
    }

done:
    free(d);
    free(g);
    free(hc);
    free(nre);
    free(nim);
    free(den);
    free(w);
    free(cw);
    if (plan != NULL) destroy_rfft_plan(plan);
    gb_close(in, &e);
    gb_close(gin, &e);
    if (rc != 0) {
        gb_discard(out);
        gb_discard(spec);
    }
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(spec, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
