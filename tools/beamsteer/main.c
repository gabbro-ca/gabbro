/* the beamsteer tool: The plane-wave dip spectrum of each window: semblance over a slowness grid.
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
 * Algorithm:  Cole (1995), PhD thesis, Stanford University (SEP-86);
 *             Cole, Claerbout, Nichols and Zhang (1989), "Ambient
 *             seismic field in three dimensions", SEG Expanded
 *             Abstracts 395-397, doi:10.1190/1.1889709; semblance after Neidell
 *             and Taner (1971), Geophysics 36:482-497; as used in
 *             Girard (2019), UWA PhD thesis, sect. 3.4.2,
 *             doi:10.26182/5d1ad35f77f01.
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

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static int fail_msg(const char *msg)
{
    fprintf(stderr, "beamsteer: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes an index from when it is nan or
 * inf: every range test is false for nan, and the index would
 * saturate to an end the user did not ask for. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "beamsteer: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* (int) of a double past int's range is undefined, and arm64 and
 * x86-64 give different bytes for it; saturate instead, so both
 * give the same. nan lands at INT_MIN. */
static int sat_int(double v)
{
    if (v >= 2147483647.0)    return INT_MAX;
    if (!(v > -2147483648.0)) return INT_MIN;
    return (int)v;
}

/* sample k of a buffer held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double val(const float *f, const double *d, int64_t k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* v added into sample k: a float panel takes it narrowed, as the
 * float path has always summed its panels. */
static void add(float *f, double *d, int64_t k, double v)
{
    if (d != NULL) d[k] += v;
    else           f[k] += (float)v;
}

int gb_tool_beamsteer(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *rf    = NULL;
    gb_file    *out   = NULL;
    float      *data  = NULL;
    float      *xy    = NULL;
    float      *panel = NULL;
    double     *ddat  = NULL;    /* a double input's samples */
    double     *dxy   = NULL;    /* a double recs= */
    double     *dpan  = NULL;    /* and a double input's panels */
    double     *hc    = NULL;
    double     *spec  = NULL;    /* re, im per (receiver, band bin) */
    double     *beam  = NULL;    /* re, im per band bin */
    double     *dx    = NULL;
    double     *dy    = NULL;
    rfft_plan   plan  = NULL;
    const char *rpath;
    gb_axis     ax1, axw;
    double      pmax, fmin, fmax, df, dp, x0, y0;
    int         np, ref, stack, nd, ax, nin, n2, nwin, nf, kmin, kmax, nk;
    int         j, k, ix, iy, i, dbl, rdbl;
    int64_t     total, w, npan;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("beamsteer"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("beamsteer", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("beamsteer"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("beamsteer %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("beamsteer"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    rpath = gbcli_str  (&a, "recs", NULL);
    np    = gbcli_int  (&a, "np",   51);
    fmin  = gbcli_float(&a, "fmin", 0.0);
    stack = gbcli_bool (&a, "stack", 0);
    ref   = gbcli_has(&a, "ref") ? gbcli_int(&a, "ref", 0) : -1;
    if (rpath == NULL) {
        rc = fail_msg("recs= must be given, the receiver coordinates");
        goto done;
    }
    if (!gbcli_has(&a, "pmax") || !(gbcli_float(&a, "pmax", 0.0) > 0.0)) {
        rc = fail_msg("pmax= must be given and positive, the slowness "
                      "half-width in s/m");
        goto done;
    }
    pmax = gbcli_float(&a, "pmax", 0.0);
    if (need_finite("pmax", pmax) || need_finite("fmin", fmin)) {
        rc = 1;
        goto done;
    }
    if (np < 3 || np % 2 == 0) {
        fprintf(stderr, "beamsteer: np=%d must be odd and at least 3, so "
                "the grid has a centre\n", np);
        rc = 1;
        goto done;
    }
    if (!(fmin >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "beamsteer: fmin=%s must not be negative\n",
                num(b1, fmin));
        rc = 1;
        goto done;
    }
    if (gbcli_has(&a, "ref") && ref < 0) {
        fprintf(stderr, "beamsteer: ref=%d is negative; omit ref= for "
                "the centroid\n", ref);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("beamsteer", &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("beamsteer", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    nd = gb_ndim(in);
    if (nd < 2) {
        rc = fail_msg("a window needs receivers on axis 2");
        goto done;
    }
    for (ax = 4; ax <= nd; ax++) {
        if (gb_axis_get(in, ax).n > 1) {
            fprintf(stderr, "beamsteer: axis %d has %d indices; windows "
                    "live on axis 3, so put or transp first\n",
                    ax, gb_axis_get(in, ax).n);
            rc = 1;
            goto done;
        }
    }
    ax1  = gb_axis_get(in, 1);
    nin  = ax1.n;
    n2   = gb_axis_get(in, 2).n;
    nwin = nd >= 3 ? gb_axis_get(in, 3).n : 1;
    if (nin < 2 || n2 < 2) {
        rc = fail_msg("a window needs at least two samples and two "
                      "receivers");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "beamsteer: d1=%s must be positive\n",
                num(b1, ax1.d));
        rc = 1;
        goto done;
    }
    if (ref >= n2) {
        fprintf(stderr, "beamsteer: ref=%d names a receiver the input "
                "lacks (%d)\n", ref, n2);
        rc = 1;
        goto done;
    }
    df   = 1.0 / ((double)nin * ax1.d);
    nf   = nin / 2 + 1;
    fmax = gbcli_has(&a, "fmax") ? gbcli_float(&a, "fmax", 0.0)
                                 : 0.5 / ax1.d;
    if (need_finite("fmax", fmax)) {
        rc = 1;
        goto done;
    }
    kmin = sat_int(ceil (fmin / df - 1e-9));
    kmax = sat_int(floor(fmax / df + 1e-9));
    if (kmin < 0) kmin = 0;
    if (kmax > nf - 1) kmax = nf - 1;
    if (kmax < kmin) {
        rc = fail_msg("no frequency bin lies between fmin= and fmax=");
        goto done;
    }
    nk = kmax - kmin + 1;

    rf = gb_open_read(rpath, &e);
    if (rf == NULL) { rc = gbcli_fail("beamsteer", &e); goto done; }
    if (gb_axis_get(rf, 1).n != 2 || gb_size(rf) != 2 * (int64_t)n2) {
        fprintf(stderr, "beamsteer: recs= must be n1=2 by n2=%d\n", n2);
        rc = 1;
        goto done;
    }
    /* recs= is a table of coordinates, not samples: a double one is
     * held as double, and the output's type follows the input alone */
    rdbl = gb_real_kind(rf) == GB_REAL_DOUBLE;

    total = gb_size(in);
    npan  = stack ? 1 : nwin;
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dpan = calloc((size_t)np * (size_t)np * (size_t)npan, sizeof *dpan);
    } else {
        data  = malloc((size_t)total * sizeof *data);
        panel = calloc((size_t)np * (size_t)np * (size_t)npan, sizeof *panel);
    }
    if (rdbl) dxy = malloc((size_t)n2 * 2 * sizeof *dxy);
    else      xy  = malloc((size_t)n2 * 2 * sizeof *xy);
    dx    = malloc((size_t)n2 * sizeof *dx);
    dy    = malloc((size_t)n2 * sizeof *dy);
    hc    = malloc((size_t)nin * sizeof *hc);
    spec  = malloc((size_t)n2 * (size_t)nk * 2 * sizeof *spec);
    beam  = malloc((size_t)nk * 2 * sizeof *beam);
    plan  = make_rfft_plan((size_t)nin);
    if ((dbl ? ddat == NULL || dpan == NULL : data == NULL || panel == NULL) ||
        (rdbl ? dxy == NULL : xy == NULL) || dx == NULL || dy == NULL ||
        hc == NULL || spec == NULL || beam == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if ((rdbl ? gb_read_reals(rf, dxy, (size_t)n2 * 2, &e)
              : gb_read_floats(rf, xy, (size_t)n2 * 2, &e)) < 2 * n2) {
        rc = fail_msg("recs= ended early");
        goto done;
    }
    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("beamsteer", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    /* the reference point, and every receiver relative to it */
    if (ref >= 0) {
        x0 = val(xy, dxy, 2 * ref);
        y0 = val(xy, dxy, 2 * ref + 1);
    } else {
        x0 = 0.0; y0 = 0.0;
        for (j = 0; j < n2; j++) {
            x0 += val(xy, dxy, 2 * j);
            y0 += val(xy, dxy, 2 * j + 1);
        }
        x0 /= n2; y0 /= n2;
    }
    for (j = 0; j < n2; j++) {
        dx[j] = val(xy, dxy, 2 * j)     - x0;
        dy[j] = val(xy, dxy, 2 * j + 1) - y0;
    }
    dp = 2.0 * pmax / (double)(np - 1);

    for (w = 0; w < nwin; w++) {
        /* the window and its panel, float or double as the input */
        const float  *win  = dbl ? NULL : data + w * nin * n2;
        const double *wind = dbl ? ddat + w * nin * n2 : NULL;
        float        *pan  = dbl ? NULL
                                 : panel + (stack ? 0 : w) * (int64_t)np * np;
        double       *pand = dbl ? dpan + (stack ? 0 : w) * (int64_t)np * np
                                 : NULL;
        double        energy = 0.0;

        /* the band spectra of every receiver, halfcomplex unpacked */
        for (j = 0; j < n2; j++) {
            for (i = 0; i < nin; i++)
                hc[i] = val(win, wind, (int64_t)j * nin + i);
            if (rfft_forward(plan, hc, 1.0) != 0) {
                rc = fail_msg("the transform failed (out of memory)");
                goto done;
            }
            for (k = kmin; k <= kmax; k++) {
                double re, im;

                if (k == 0)              { re = hc[0];       im = 0.0; }
                else if (2 * k == nin)   { re = hc[nin - 1]; im = 0.0; }
                else { re = hc[2 * k - 1]; im = hc[2 * k]; }
                spec[((int64_t)j * nk + (k - kmin)) * 2]     = re;
                spec[((int64_t)j * nk + (k - kmin)) * 2 + 1] = im;
                energy += re * re + im * im;
            }
        }
        energy /= (double)n2;
        if (!(energy > 0.0)) continue;      /* a dead window: zeros */

        for (iy = 0; iy < np; iy++) {
            double py = -pmax + iy * dp;

            for (ix = 0; ix < np; ix++) {
                double px = -pmax + ix * dp;
                double bsum = 0.0;

                for (k = 0; k < nk; k++) { beam[2 * k] = 0.0; beam[2 * k + 1] = 0.0; }
                for (j = 0; j < n2; j++) {
                    /* the phasor at the first bin and its step per bin,
                     * so no sincos runs inside the bin loop */
                    double tau = px * dx[j] + py * dy[j];
                    double zr  = cos(2.0 * M_PI * kmin * df * tau);
                    double zi  = sin(2.0 * M_PI * kmin * df * tau);
                    double sr  = cos(2.0 * M_PI * df * tau);
                    double si  = sin(2.0 * M_PI * df * tau);

                    for (k = 0; k < nk; k++) {
                        double re = spec[((int64_t)j * nk + k) * 2];
                        double im = spec[((int64_t)j * nk + k) * 2 + 1];
                        double t;

                        beam[2 * k]     += re * zr - im * zi;
                        beam[2 * k + 1] += re * zi + im * zr;
                        t  = zr * sr - zi * si;
                        zi = zr * si + zi * sr;
                        zr = t;
                    }
                }
                for (k = 0; k < nk; k++)
                    bsum += beam[2 * k] * beam[2 * k]
                          + beam[2 * k + 1] * beam[2 * k + 1];
                add(pan, pand, (int64_t)iy * np + ix,
                    bsum / ((double)n2 * n2) / energy);
            }
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("beamsteer", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("beamsteer"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("beamsteer", &e);
        goto done;
    }
    {
        gb_axis pax;

        pax.n = np; pax.d = gb_snap(dp); pax.o = -pmax;
        pax.label = "Slowness"; pax.unit = "s/m";
        /* which way p points goes with the panel, so that a reader
         * does not assume it (surface-wave D6, issue #69) */
        if (gb_axis_set(out, 1, pax, &e) != 0 ||
            gb_axis_set(out, 2, pax, &e) != 0 ||
            gb_put_string(out, "beamsteer_slowness", "propagation", &e) != 0) {
            rc = gbcli_fail("beamsteer", &e);
            goto done;
        }
    }
    if (nd >= 3) {
        axw = gb_axis_get(in, 3);
    } else {
        axw.d = 1.0; axw.o = 0.0; axw.label = "Window"; axw.unit = NULL;
    }
    axw.n = (int)npan;
    if (gb_axis_set(out, 3, axw, &e) != 0 ||
        (dbl ? gb_write_reals(out, dpan, (size_t)np * (size_t)np *
                                         (size_t)npan, &e)
             : gb_write_floats(out, panel, (size_t)np * (size_t)np *
                                           (size_t)npan, &e)) < 0) {
        rc = gbcli_fail("beamsteer", &e);
        goto done;
    }

done:
    free(data);
    free(xy);
    free(dx);
    free(dy);
    free(hc);
    free(spec);
    free(beam);
    free(panel);
    free(ddat);
    free(dxy);
    free(dpan);
    if (plan) destroy_rfft_plan(plan);
    gb_close(in, &e);
    gb_close(rf, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("beamsteer", &e);
    gbcli_free(&a);
    return rc;
}
