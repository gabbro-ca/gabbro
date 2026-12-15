/* the inmo tool: Inverse normal moveout: put the hyperbolas back.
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
    fprintf(stderr, "inmo: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool would index with when it is nan or inf:
 * every range test is false for nan, and (int) of either is
 * undefined. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "inmo: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* sample k of a buffer held as float (fv) or as double (dv, the other
 * NULL), read as a double. */
static double get(const float *fv, const double *dv, int64_t k)
{
    return dv != NULL ? dv[k] : (double)fv[k];
}

/* and written: a float buffer takes the value narrowed by a cast, the
 * narrowing the tool has always written. */
static void put(float *fv, double *dv, int64_t k, double x)
{
    if (dv != NULL) dv[k] = x;
    else            fv[k] = (float)x;
}

/* the offset of trace j for a message: x='s value, or o2 + j d2
 * snapped as the header formatter would print it. */
static double shown_offset(const double *xoff, const gb_axis *ax2, int j)
{
    return xoff != NULL ? xoff[j] : gb_snap_sum(ax2->o, (double)j * ax2->d);
}

int gb_tool_inmo(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *vf   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *ddat = NULL;      /* a double gather's samples */
    double   *dres = NULL;      /* the output, when it is double */
    double   *vel  = NULL;
    double   *xoff = NULL;      /* the offsets of x=, when given */
    double   *tmap = NULL;
    unsigned char *kept = NULL; /* samples below every deeper one */
    gb_axis   ax1, ax2;
    const char *xpath;
    double    vconst;
    int       have_v, have_vel, n1, n2, i, j;
    int       nturn = 0;        /* offsets whose map turns */
    int       jdeep = 0;        /* the offset of the deepest turn */
    int       ideep = 0;        /* and its sample */
    int64_t   nzero = 0;        /* input samples before a turn */
    int       nback = 0;        /* offsets whose map turns back */
    int       wide  = 0;        /* the longest band, in samples */
    int       jwide = 0;        /* its offset */
    int       iwide = 0;        /* and its first sample */
    int64_t   nband = 0;        /* input samples in the bands */
    int64_t   total, nrest, rest;
    int       dbl_in, dbl;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("inmo"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("inmo", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("inmo"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("inmo %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("inmo"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_v   = gbcli_has(&a, "v");
    have_vel = gbcli_has(&a, "vel");
    if (have_v && have_vel) {
        rc = fail_msg("v= and vel= say the velocity twice; use one");
        goto done;
    }
    if (!have_v && !have_vel) {
        rc = fail_msg("no v= or vel= names a velocity");
        goto done;
    }
    vconst = gbcli_float(&a, "v", 0.0);
    xpath  = gbcli_str(&a, "x", NULL);
    if (have_v && need_finite("v", vconst)) {
        rc = 1;
        goto done;
    }
    if (have_v && !(vconst > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "inmo: v=%s is not a velocity\n", num(b1, vconst));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("inmo", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("inmo", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl_in = gb_real_kind(in) == GB_REAL_DOUBLE;
    dbl    = dbl_in;
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to carry offsets");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 2) {
        rc = fail_msg("axis 1 needs at least two samples to "
                      "interpolate between");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (need_finite("d1", ax1.d) || need_finite("o1", ax1.o) ||
        (xpath == NULL &&
         (need_finite("d2", ax2.d) || need_finite("o2", ax2.o)))) {
        rc = 1;
        goto done;
    }
    if (!(ax1.o >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "inmo: the time axis starts at o1=%s; moveout "
                "wants zero-offset time, at or after zero\n", num(b1, ax1.o));
        rc = 1;
        goto done;
    }

    vel  = malloc((size_t)n1 * sizeof *vel);
    tmap = malloc((size_t)n1 * sizeof *tmap);
    kept = malloc((size_t)n1 * sizeof *kept);
    if (vel == NULL || tmap == NULL || kept == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    /* x= gives one offset per trace in place of o2 and d2 (issue
     * #285); without it the offsets are o2 + j d2, as they were */
    if (xpath != NULL) {
        xoff = malloc((size_t)n2 * sizeof *xoff);
        if (xoff == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        if (gbcli_read_offsets("inmo", xpath, n2, xoff, NULL, 0) != 0) {
            rc = 1;
            goto done;
        }
    }

    if (have_vel) {
        gb_axis vax;

        vf = gb_open_read(gbcli_str(&a, "vel", NULL), &e);
        if (vf == NULL) { rc = gbcli_fail("inmo", &e); goto done; }
        if (gb_real_kind(vf) == GB_REAL_NONE) {
            rc = gb_refuse_type("inmo", vf, NULL,
                                "the velocity file must be float or double");
            goto done;
        }
        /* a double velocity makes the output double, whatever the
         * gather holds: the moveout is double either way. */
        if (gb_real_kind(vf) == GB_REAL_DOUBLE) dbl = 1;
        vax = gb_axis_get(vf, 1);
        if (gb_size(vf) != (int64_t)vax.n || vax.n != n1 ||
            vax.d != ax1.d || vax.o != ax1.o) {
            rc = fail_msg("vel= must hold a single trace on the "
                          "input's exact time axis (same n1, d1, o1)");
            goto done;
        }
        got = gb_read_reals(vf, vel, (size_t)n1, &e);
        if (got < (ssize_t)n1) {
            rc = got < 0 ? gbcli_fail("inmo", &e)
                         : fail_msg("the velocity file ended early");
            goto done;
        }
        for (i = 0; i < n1; i++) {
            if (!(vel[i] > 0.0)) {
                char b1[GB_NUM_MAX];

                fprintf(stderr, "inmo: vel= holds %s at sample %d, "
                        "not a velocity\n", num(b1, vel[i]), i + 1);
                rc = 1;
                goto done;
            }
        }
    } else {
        for (i = 0; i < n1; i++) vel[i] = vconst;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof *ddat : sizeof *data)) {
        rc = fail_msg("the input holds nothing to restore");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    if (dbl_in) ddat = malloc((size_t)total * sizeof *ddat);
    else        data = malloc((size_t)total * sizeof *data);
    if (dbl)    dres = malloc((size_t)total * sizeof *dres);
    else        res  = malloc((size_t)total * sizeof *res);
    if ((data == NULL && ddat == NULL) || (res == NULL && dres == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl_in ? gb_read_reals(in, ddat, (size_t)total, &e)
                 : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("inmo", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    if (xpath == NULL) gbcli_warn_trace_axis(in, "inmo");

    for (j = 0; j < n2; j++) {
        double x    = xoff != NULL ? xoff[j]
                                   : ax2.o + (double)j * ax2.d;
        double low;
        int    turn = 0;
        int    none;
        int    lo, hi, nb, run;

        /* the moveout map t(t0) on this offset's grid, and its turn:
         * the last sample of its minimum, 0 when the map rises from
         * its first sample. a velocity that rises from zero time
         * makes the map fall first, and the samples before the turn
         * are the folded corner: their moveout times are reached
         * again past the turn, and one output time takes one input
         * time (issue 259). */
        for (i = 0; i < n1; i++) {
            double t0 = ax1.o + (double)i * ax1.d;
            double xv = x / vel[i];

            tmap[i] = sqrt(t0 * t0 + xv * xv);
            if (!(tmap[i] > tmap[turn])) turn = i;
        }
        /* a sample is kept when its moveout time lies below that of
         * every deeper sample. the others are reached again deeper:
         * the corner before the turn, and past it a band before each
         * place where the map turns back, as a velocity that jumps
         * upward at depth makes it at a far offset (issue 440). the
         * kept samples rise, and only they are read. */
        kept[n1 - 1] = 1;
        low = tmap[n1 - 1];
        for (i = n1 - 2; i >= 0; i--) {
            kept[i] = (unsigned char)(tmap[i] < low);
            if (kept[i]) low = tmap[i];
        }
        nb  = 0;
        run = 0;
        for (i = turn + 1; i < n1; i++) {
            if (kept[i]) {
                run = 0;
                continue;
            }
            nb++;
            run++;
            if (run > wide) {
                wide  = run;
                iwide = i - run + 1;
                jwide = j;
            }
        }
        /* a map whose minimum is its last sample never rises: the
         * offset has no branch to invert and is zero throughout. */
        none = turn == n1 - 1;
        if (turn > 0) {
            nturn++;
            nzero += nrest * (int64_t)(none ? n1 : turn);
            if (turn > ideep) {
                ideep = turn;
                jdeep = j;
            }
        }
        if (nb > 0) {
            nback++;
            nband += nrest * (int64_t)nb;
        }

        for (rest = 0; rest < nrest; rest++) {
            const int64_t at = (rest * n2 + j) * n1;

            lo = turn;
            hi = turn + 1;
            while (hi < n1 - 1 && !kept[hi]) hi++;
            for (i = 0; i < n1; i++) {
                double t = ax1.o + (double)i * ax1.d;
                double t0, p, f;
                int    k;

                if (none || t < tmap[turn] || t > tmap[n1 - 1]) {
                    put(res, dres, at + i, 0.0);
                    continue;
                }
                /* lo and hi are neighbours among the kept samples,
                 * hi the first whose moveout time is not below t */
                while (hi < n1 - 1 && tmap[hi] < t) {
                    lo = hi;
                    hi = lo + 1;
                    while (hi < n1 - 1 && !kept[hi]) hi++;
                }
                /* across a band, interpolated in moveout time between
                 * the kept samples on either side of it */
                if (hi > lo + 1) {
                    f = (t - tmap[lo]) / (tmap[hi] - tmap[lo]);
                    put(res, dres, at + i,
                        (1.0 - f) * get(data, ddat, at + lo)
                      + f         * get(data, ddat, at + hi));
                    continue;
                }
                t0 = ax1.o + ax1.d * ((double)lo
                   + (t - tmap[lo]) / (tmap[hi] - tmap[lo]));
                p = (t0 - ax1.o) / ax1.d;
                if (p < 0.0)             p = 0.0;
                if (p > (double)(n1 - 1)) p = (double)(n1 - 1);
                k = (int)p;
                if (k > n1 - 2) k = n1 - 2;
                f = p - (double)k;
                /* rounding can leave p a hair outside lo to hi: a
                 * zeroed neighbour there is not read either */
                if (k < lo && !kept[k]) {
                    k = lo;
                    f = 0.0;
                }
                if (k > lo && !kept[k + 1]) {
                    k = lo;
                    f = 1.0;
                }
                put(res, dres, at + i,
                    (1.0 - f) * get(data, ddat, at + k)
                  + f         * get(data, ddat, at + k + 1));
            }
        }
    }
    /* the folded corner is counted, once for the run; a gather whose
     * map rises at every offset has none and nothing is said. */
    if (nturn > 0) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "inmo: zeroed %lld %s before the turn of the "
                "moveout map, which folds at %d of %d offsets, up to "
                "zero-offset time %s at offset %s\n",
                (long long)nzero, nzero == 1 ? "sample" : "samples",
                nturn, n2,
                num(b1, gb_snap_sum(ax1.o, (double)ideep * ax1.d)),
                num(b2, shown_offset(xoff, &ax2, jdeep)));
    }
    /* and the bands past the turn, on a line of their own, naming
     * the longest: its zero-offset times and its offset */
    if (nback > 0) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];

        num(b1, gb_snap_sum(ax1.o, (double)iwide * ax1.d));
        num(b2, gb_snap_sum(ax1.o, (double)(iwide + wide - 1) * ax1.d));
        num(b3, shown_offset(xoff, &ax2, jwide));
        fprintf(stderr, "inmo: zeroed %lld %s before the moveout map "
                "turns back past its minimum, which it does at %d of %d "
                "offsets, at most %d in a row, ",
                (long long)nband, nband == 1 ? "sample" : "samples",
                nback, n2, wide);
        if (wide == 1)
            fprintf(stderr, "at zero-offset time %s at offset %s\n",
                    b1, b3);
        else
            fprintf(stderr, "from zero-offset time %s to %s at offset "
                    "%s\n", b1, b2, b3);
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("inmo", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("inmo"), &a, 1, &e) != 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }
    /* the output is double when the gather or vel= is: copy_meta
     * gave it the gather's type, so a float gather's is set here. */
    if (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)total, &e)
             : gb_write_floats(out, res, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    free(vel);
    free(tmap);
    free(xoff);
    free(kept);
    gb_close(in, &e);
    gb_close(vf, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("inmo", &e);
    gbcli_free(&a);
    return rc;
}
