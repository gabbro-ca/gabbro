/* the deco tool: Predictive deconvolution along axis 1.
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
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "deco: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* solve the symmetric toeplitz system sum_k p[k] r[|j-k|] = g[j],
 * j = 0..n-1, by the levinson recursion (robinson and treitel 1980).
 * a and tmp are work arrays of n doubles. returns 0, or -1 when a
 * step degenerates, which the caller reports as singular. */
static int levinson(const double *r, const double *g, double *p,
                    double *a, double *tmp, int n)
{
    double alpha = r[0];
    int    m, j;

    if (!(alpha > 0.0)) return -1;
    a[0] = 1.0;
    p[0] = g[0] / alpha;

    for (m = 1; m < n; m++) {
        double e = 0.0, nu, q, k;

        for (j = 0; j < m; j++) e += a[j] * r[m - j];
        k = -e / alpha;
        for (j = 0; j <= m; j++)
            tmp[j] = (j < m ? a[j] : 0.0)
                   + k * (j > 0 ? a[m - j] : 0.0);
        for (j = 0; j <= m; j++) a[j] = tmp[j];
        alpha *= 1.0 - k * k;
        if (!(alpha > 0.0)) return -1;

        nu = g[m];
        for (j = 0; j < m; j++) nu -= p[j] * r[m - j];
        q = nu / alpha;
        for (j = 0; j <= m; j++)
            p[j] = (j < m ? p[j] : 0.0) + q * a[m - j];
    }
    return 0;
}

/* the lagged autocorrelation of one trace, accumulated into r. */
static void autocorr(const float *x, int n, double *r, int nlag)
{
    int j, t;

    for (j = 0; j < nlag; j++)
        for (t = 0; t + j < n; t++)
            r[j] += (double)x[t] * (double)x[t + j];
}

/* the prediction error, causal, zeros before the trace starts. */
static void apply(const float *x, float *y, int n, const double *p,
                  int nf, int gap)
{
    int t, k;

    for (t = 0; t < n; t++) {
        double acc = x[t];

        for (k = 0; k < nf; k++) {
            int j = t - gap - k;

            if (j >= 0) acc -= p[k] * (double)x[j];
        }
        y[t] = (float)acc;
    }
}

/* autocorr and apply for a double input, the same sums unnarrowed. */
static void autocorr_d(const double *x, int n, double *r, int nlag)
{
    int j, t;

    for (j = 0; j < nlag; j++)
        for (t = 0; t + j < n; t++)
            r[j] += x[t] * x[t + j];
}

static void apply_d(const double *x, double *y, int n, const double *p,
                    int nf, int gap)
{
    int t, k;

    for (t = 0; t < n; t++) {
        double acc = x[t];

        for (k = 0; k < nf; k++) {
            int j = t - gap - k;

            if (j >= 0) acc -= p[k] * x[j];
        }
        y[t] = acc;
    }
}

int gb_tool_deco(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *ddat = NULL;      /* the input and output when double */
    double   *dres = NULL;
    double   *r    = NULL;
    double   *p    = NULL;
    double   *wa   = NULL;
    double   *wt   = NULL;
    double    eps;
    int       nf, gap, ensemble, nlag, nin, dbl;
    int64_t   total, ntr, tr;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("deco"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("deco", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("deco"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("deco %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("deco"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "nf")) {
        rc = fail_msg("no nf= says how many taps the filter has");
        goto done;
    }
    nf       = gbcli_int(&a, "nf", 0);
    gap      = gbcli_int(&a, "gap", 1);
    eps      = gbcli_float(&a, "eps", 0.001);
    ensemble = gbcli_bool(&a, "ensemble", 0);
    if (nf < 1) {
        fprintf(stderr, "deco: nf=%d must be positive\n", nf);
        rc = 1;
        goto done;
    }
    if (gap < 1) {
        fprintf(stderr, "deco: gap=%d must be at least 1\n", gap);
        rc = 1;
        goto done;
    }
    if (!isfinite(eps)) {
        fprintf(stderr, "deco: eps=%s is not finite\n",
                gbcli_str(&a, "eps", ""));
        rc = 1;
        goto done;
    }
    if (eps < 0.0) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "deco: eps=%s must not be negative\n",
                num(b1, eps));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("deco", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("deco", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nin  = gb_axis_get(in, 1).n;
    nlag = nf + gap;
    if (gb_ndim(in) < 1 || nin < nlag) {
        fprintf(stderr, "deco: nf=%d with gap=%d needs %d lags of "
                "autocorrelation, and the traces hold only %d samples\n",
                nf, gap, nlag, nin);
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to deconvolve");
        goto done;
    }
    ntr  = total / nin;
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dres = malloc((size_t)total * sizeof *dres);
    } else {
        data = malloc((size_t)total * sizeof *data);
        res  = malloc((size_t)total * sizeof *res);
    }
    r    = malloc((size_t)nlag * sizeof *r);
    p    = malloc((size_t)nf * sizeof *p);
    wa   = malloc((size_t)nf * sizeof *wa);
    wt   = malloc((size_t)nf * sizeof *wt);
    if ((dbl ? (ddat == NULL || dres == NULL)
             : (data == NULL || res == NULL)) || r == NULL || p == NULL ||
        wa == NULL || wt == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("deco", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    if (ensemble) {
        int j;

        for (j = 0; j < nlag; j++) r[j] = 0.0;
        for (tr = 0; tr < ntr; tr++) {
            if (dbl) autocorr_d(ddat + tr * nin, nin, r, nlag);
            else     autocorr(data + tr * nin, nin, r, nlag);
        }
        if (r[0] > 0.0) {
            r[0] *= 1.0 + eps;
            if (levinson(r, r + gap, p, wa, wt, nf) != 0) {
                rc = fail_msg("the normal equations are singular; "
                              "raise eps=");
                goto done;
            }
        } else {
            for (j = 0; j < nf; j++) p[j] = 0.0;
        }
        for (tr = 0; tr < ntr; tr++) {
            if (dbl) apply_d(ddat + tr * nin, dres + tr * nin, nin, p, nf, gap);
            else     apply(data + tr * nin, res + tr * nin, nin, p, nf, gap);
        }
    } else {
        for (tr = 0; tr < ntr; tr++) {
            int j;

            for (j = 0; j < nlag; j++) r[j] = 0.0;
            if (dbl) autocorr_d(ddat + tr * nin, nin, r, nlag);
            else     autocorr(data + tr * nin, nin, r, nlag);
            if (r[0] > 0.0) {
                r[0] *= 1.0 + eps;
                if (levinson(r, r + gap, p, wa, wt, nf) != 0) {
                    fprintf(stderr, "deco: the normal equations are "
                            "singular on trace %lld; raise eps=\n",
                            (long long)(tr + 1));
                    rc = 1;
                    goto done;
                }
            } else {
                for (j = 0; j < nf; j++) p[j] = 0.0;
            }
            if (dbl) apply_d(ddat + tr * nin, dres + tr * nin, nin, p, nf, gap);
            else     apply(data + tr * nin, res + tr * nin, nin, p, nf, gap);
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("deco", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("deco"), &a, 1, &e) != 0) {
        rc = gbcli_fail("deco", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("deco", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)total, &e)
             : gb_write_floats(out, res, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("deco", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    free(r);
    free(p);
    free(wa);
    free(wt);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("deco", &e);
    gbcli_free(&a);
    return rc;
}
