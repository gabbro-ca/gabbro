/* the psd tool: The one-sided power spectral density of every trace.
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
 * Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
 *             doi:10.26182/5d1ad35f77f01;
 *             Girard and Shragge (2020), Geophysical Prospecting
 *             68(1):293-312, doi:10.1111/1365-2478.12794;
 *             after Draganov, Campman, Thorbecke and Verdel (2013),
 *             JGR Solid Earth 118:4345-4360.
 */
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
    fprintf(stderr, "psd: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* one trace to its one-sided density: taper, transform, and the
 * bins squared under welch's scale. the trace and its density are ft
 * and fp for a float input, dt and dp for a double one (the others
 * NULL); hc is this thread's scratch. */
static int psd_trace(const float *ft, const double *dt, float *fp,
                     double *dp, const double *w, double *hc,
                     rfft_plan plan, int nin, int nf, double scale)
{
    int i, k;

    if (dt) for (i = 0; i < nin; i++) hc[i] = w[i] * dt[i];
    else    for (i = 0; i < nin; i++) hc[i] = w[i] * ft[i];
    if (rfft_forward(plan, hc, 1.0) != 0) return -1;
    /* halfcomplex: hc[0] is bin 0; bin k is (hc[2k-1], hc[2k]); an
     * even length puts the nyquist bin alone at hc[n-1]. bin 0 and
     * nyquist are their own mirror, so they carry no factor 2. */
    if (dp) {
        dp[0] = 0.5 * scale * hc[0] * hc[0];
        for (k = 1; k < nf; k++) {
            if (2 * k == nin)
                dp[k] = 0.5 * scale * hc[nin - 1] * hc[nin - 1];
            else
                dp[k] = scale * (hc[2 * k - 1] * hc[2 * k - 1]
                               + hc[2 * k]     * hc[2 * k]);
        }
        return 0;
    }
    fp[0] = (float)(0.5 * scale * hc[0] * hc[0]);
    for (k = 1; k < nf; k++) {
        if (2 * k == nin)
            fp[k] = (float)(0.5 * scale * hc[nin - 1] * hc[nin - 1]);
        else
            fp[k] = (float)(scale * (hc[2 * k - 1] * hc[2 * k - 1]
                                   + hc[2 * k]     * hc[2 * k]));
    }
    return 0;
}

int gb_tool_psd(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    float      *data  = NULL;
    float      *spec  = NULL;
    double     *ddat  = NULL;      /* a double input's block */
    double     *dspec = NULL;      /* and its densities      */
    double     *hc    = NULL;
    double     *w     = NULL;
    rfft_plan  *plan  = NULL;
    const char *taper;
    gb_axis     ax1, oax;
    char        unit_buf[128];
    double      u, scale;
    int         hann, nin, nf, i, nthr = 1, nblk, t, dbl;
    int64_t     total, ntr, tr;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("psd"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("psd", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("psd"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("psd %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("psd"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    taper = gbcli_str(&a, "taper", "hann");
    if (strcmp(taper, "hann") != 0 && strcmp(taper, "none") != 0) {
        fprintf(stderr, "psd: taper=%s is not hann or none\n", taper);
        rc = 1;
        goto done;
    }
    hann = strcmp(taper, "hann") == 0;

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("psd", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("psd", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples for a spectrum");
        goto done;
    }
    if (!(ax1.d > 0.0) || !isfinite(ax1.d)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "psd: d1=%s must be finite and positive to give a "
                "frequency axis\n", num(b1, ax1.d));
        rc = 1;
        goto done;
    }
    nf = nin / 2 + 1;

    total = gb_size(in);
    if (total <= 0) {
        rc = fail_msg("the input holds nothing to transform");
        goto done;
    }
    /* a block of traces in memory at a time, a few per thread (a
     * component of a dense array is larger than the node it runs
     * on), transformed in parallel with a plan and a scratch row per
     * thread. */
    ntr  = total / nin;
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    nblk = 4 * nthr;
    if (nblk > ntr) nblk = (int)ntr;
    if (dbl) {
        ddat  = malloc((size_t)nblk * (size_t)nin * sizeof *ddat);
        dspec = malloc((size_t)nblk * (size_t)nf * sizeof *dspec);
    } else {
        data  = malloc((size_t)nblk * (size_t)nin * sizeof *data);
        spec  = malloc((size_t)nblk * (size_t)nf * sizeof *spec);
    }
    hc   = malloc((size_t)nthr * (size_t)nin * sizeof *hc);
    w    = malloc((size_t)nin * sizeof *w);
    plan = calloc((size_t)nthr, sizeof *plan);
    if ((dbl ? (ddat == NULL || dspec == NULL)
             : (data == NULL || spec == NULL)) || hc == NULL || w == NULL ||
        plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (t = 0; t < nthr; t++) {
        plan[t] = make_rfft_plan((size_t)nin);
        if (plan[t] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }

    /* the taper and its mean square, welch's normalisation */
    u = 0.0;
    for (i = 0; i < nin; i++) {
        double s = hann ? sin(M_PI * (i + 1) / (double)(nin + 1)) : 1.0;

        w[i] = hann ? s * s : 1.0;
        u   += w[i] * w[i];
    }
    u     /= (double)nin;
    scale  = 2.0 * ax1.d / ((double)nin * u);

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("psd", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("psd"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("psd", &e);
        goto done;
    }
    oax       = ax1;
    oax.n     = nf;
    oax.d     = gb_snap(1.0 / ((double)nin * ax1.d));
    oax.o     = 0.0;
    oax.label = "Frequency";
    if (ax1.unit == NULL || ax1.unit[0] == '\0') {
        oax.unit = NULL;
    } else if (strcmp(ax1.unit, "s") == 0) {
        oax.unit = "Hz";
    } else {
        snprintf(unit_buf, sizeof unit_buf, "1/%s", ax1.unit);
        oax.unit = unit_buf;
    }
    if (gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("psd", &e);
        goto done;
    }

    for (tr = 0; tr < ntr; tr += nblk) {
        const int nb  = ntr - tr < nblk ? (int)(ntr - tr) : nblk;
        int       bad = 0;
        int       b;

        got = dbl ? gb_read_reals(in, ddat, (size_t)nb * (size_t)nin, &e)
                  : gb_read_floats(in, data, (size_t)nb * (size_t)nin, &e);
        if (got < 0) { rc = gbcli_fail("psd", &e); goto done; }
        if (got < (ssize_t)nb * nin) {
            rc = fail_msg("the input ended early");
            goto done;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
        for (b = 0; b < nb; b++) {
            size_t at = (size_t)b * (size_t)nin;
            size_t ko = (size_t)b * (size_t)nf;
            int    th = 0;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            if (psd_trace(dbl ? NULL : data + at, dbl ? ddat + at : NULL,
                          dbl ? NULL : spec + ko, dbl ? dspec + ko : NULL,
                          w, hc + (size_t)th * (size_t)nin, plan[th],
                          nin, nf, scale) != 0)
                bad = 1;
        }
        if (bad) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        if ((dbl ? gb_write_reals(out, dspec, (size_t)nb * (size_t)nf, &e)
                 : gb_write_floats(out, spec, (size_t)nb * (size_t)nf, &e)) < 0) {
            rc = gbcli_fail("psd", &e);
            goto done;
        }
    }

done:
    free(data);
    free(spec);
    free(ddat);
    free(dspec);
    free(hc);
    free(w);
    if (plan) {
        for (t = 0; t < nthr; t++) if (plan[t]) destroy_rfft_plan(plan[t]);
        free(plan);
    }
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("psd", &e);
    gbcli_free(&a);
    return rc;
}
