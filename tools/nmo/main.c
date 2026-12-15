/* the nmo tool: Normal moveout correction of a CMP gather.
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
    fprintf(stderr, "nmo: %s\n", msg);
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
    fprintf(stderr, "nmo: %s=%s is not finite\n", key, num(b, v));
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

int gb_tool_nmo(int argc, char **argv)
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
    double   *tmap = NULL;      /* one offset's moveout map */
    unsigned char *kept = NULL; /* samples below every deeper one */
    gb_axis   ax1, ax2;
    const char *xpath;
    double    vconst, str;
    int       have_v, have_vel, n1, n2, i, j;
    int       nback = 0;        /* offsets with a band written */
    int       wide  = 0;        /* the longest band, in samples */
    int       jwide = 0;        /* its offset */
    int       iwide = 0;        /* and its first sample */
    int64_t   nband = 0;        /* samples of the bands written */
    int       nturn = 0;        /* offsets with a corner written */
    int       jdeep = 0;        /* the offset of the deepest turn */
    int       ideep = 0;        /* and its sample */
    int64_t   ncorn = 0;        /* samples of the corners written */
    int64_t   total, nrest, rest;
    int       dbl_in, dbl;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("nmo"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("nmo", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("nmo"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("nmo %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("nmo"), a.help);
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

        fprintf(stderr, "nmo: v=%s is not a velocity\n", num(b1, vconst));
        rc = 1;
        goto done;
    }
    str = gbcli_float(&a, "str", 0.0);
    if (need_finite("str", str)) {
        rc = 1;
        goto done;
    }
    if (str != 0.0 && str <= 1.0) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "nmo: str=%s must be above 1 (0 mutes "
                "nothing)\n", num(b1, str));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("nmo", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("nmo", in, NULL, GB_REAL_TAKES);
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

        fprintf(stderr, "nmo: the time axis starts at o1=%s; moveout "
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
        if (gbcli_read_offsets("nmo", xpath, n2, xoff, NULL, 0) != 0) {
            rc = 1;
            goto done;
        }
    }

    if (have_vel) {
        gb_axis     vax;
        const char *vstr = gbcli_str(&a, "vel", NULL);
        double      vnum;

        /* vel= names a file and v= a number; a number given as vel=
         * is the one slip "cannot open '-1500'" would not explain. */
        if (gb_parse_double(vstr, &vnum)) {
            fprintf(stderr, "nmo: vel=%s is a number, and vel= names a "
                    "velocity file; a constant velocity is v=%s\n",
                    vstr, vstr);
            rc = 1;
            goto done;
        }
        vf = gb_open_read(vstr, &e);
        if (vf == NULL) { rc = gbcli_fail("nmo", &e); goto done; }
        if (gb_real_kind(vf) == GB_REAL_NONE) {
            rc = gb_refuse_type("nmo", vf, NULL,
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
            rc = got < 0 ? gbcli_fail("nmo", &e)
                         : fail_msg("the velocity file ended early");
            goto done;
        }
        for (i = 0; i < n1; i++) {
            if (!(vel[i] > 0.0)) {
                char b1[GB_NUM_MAX];

                fprintf(stderr, "nmo: vel= holds %s at sample %d, "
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
        rc = fail_msg("the input holds nothing to correct");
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
    if (got < 0) { rc = gbcli_fail("nmo", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    if (xpath == NULL) gbcli_warn_trace_axis(in, "nmo");

    for (rest = 0; rest < nrest; rest++) {
        for (j = 0; j < n2; j++) {
            const int64_t at = (rest * n2 + j) * n1;
            double        x  = xoff != NULL ? xoff[j]
                                            : ax2.o + (double)j * ax2.d;

            for (i = 0; i < n1; i++) {
                double t0 = ax1.o + (double)i * ax1.d;
                double xv = x / vel[i];
                double t  = sqrt(t0 * t0 + xv * xv);
                double p;
                int    k;
                double f;

                if (str != 0.0 && t > str * t0) {
                    put(res, dres, at + i, 0.0);
                    continue;
                }
                p = (t - ax1.o) / ax1.d;
                if (p > (double)(n1 - 1)) {
                    put(res, dres, at + i, 0.0);
                    continue;
                }
                if (p < 0.0) p = 0.0;
                k = (int)p;
                if (k > n1 - 2) k = n1 - 2;
                f = p - (double)k;
                put(res, dres, at + i,
                    (1.0 - f) * get(data, ddat, at + k)
                  + f         * get(data, ddat, at + k + 1));
            }
        }
    }

    /* a velocity that jumps upward at depth makes the moveout map
     * turn back past its minimum at a far offset: the samples just
     * before the jump read input times that deeper samples read
     * again, so the output holds those times twice. they are the
     * bands inmo zeroes (issue 440), found as it finds them past the
     * turn, and counted here, once for the run, leaving out the
     * samples the mute or the end of the trace zeroes; the output is
     * as computed above. so is the folded corner of issue 259 before
     * the turn, which a velocity rising from zero time makes: its
     * samples read input times that the samples past the turn read
     * again, since the map rises from its minimum past the end of the
     * trace (t >= t0); counted on a line of its own, as inmo counts
     * the corner it zeroes. */
    for (j = 0; j < n2; j++) {
        double x    = xoff != NULL ? xoff[j]
                                   : ax2.o + (double)j * ax2.d;
        double low;
        int    turn = 0;
        int    nb   = 0;
        int    nc   = 0;
        int    run  = 0;

        for (i = 0; i < n1; i++) {
            double t0 = ax1.o + (double)i * ax1.d;
            double xv = x / vel[i];

            tmap[i] = sqrt(t0 * t0 + xv * xv);
            if (!(tmap[i] > tmap[turn])) turn = i;
        }
        for (i = 0; i < turn; i++) {
            double t0 = ax1.o + (double)i * ax1.d;

            if ((str != 0.0 && tmap[i] > str * t0) ||
                (tmap[i] - ax1.o) / ax1.d > (double)(n1 - 1))
                continue;
            nc++;
        }
        if (nc > 0) {
            nturn++;
            ncorn += nrest * (int64_t)nc;
            if (turn > ideep) {
                ideep = turn;
                jdeep = j;
            }
        }
        kept[n1 - 1] = 1;
        low = tmap[n1 - 1];
        for (i = n1 - 2; i > turn; i--) {
            kept[i] = (unsigned char)(tmap[i] < low);
            if (kept[i]) low = tmap[i];
        }
        for (i = turn + 1; i < n1; i++) {
            double t0 = ax1.o + (double)i * ax1.d;

            if (kept[i] || (str != 0.0 && tmap[i] > str * t0) ||
                (tmap[i] - ax1.o) / ax1.d > (double)(n1 - 1)) {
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
        if (nb > 0) {
            nback++;
            nband += nrest * (int64_t)nb;
        }
    }
    if (nturn > 0) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "nmo: wrote twice the input times of %lld %s "
                "before the turn of the moveout map, which folds at %d of "
                "%d offsets, up to zero-offset time %s at offset %s\n",
                (long long)ncorn, ncorn == 1 ? "sample" : "samples",
                nturn, n2,
                num(b1, gb_snap_sum(ax1.o, (double)ideep * ax1.d)),
                num(b2, gb_snap_sum(ax2.o, (double)jdeep * ax2.d)));
    }
    if (nback > 0) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];

        num(b1, gb_snap_sum(ax1.o, (double)iwide * ax1.d));
        num(b2, gb_snap_sum(ax1.o, (double)(iwide + wide - 1) * ax1.d));
        num(b3, shown_offset(xoff, &ax2, jwide));
        fprintf(stderr, "nmo: wrote twice the input times of %lld %s "
                "before the moveout map turns back past its minimum, "
                "which it does at %d of %d offsets, at most %d in a row, ",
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
    if (out == NULL) { rc = gbcli_fail("nmo", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("nmo"), &a, 1, &e) != 0) {
        rc = gbcli_fail("nmo", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("nmo", &e);
        goto done;
    }
    /* the output is double when the gather or vel= is: copy_meta
     * gave it the gather's type, so a float gather's is set here. */
    if (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0) {
        rc = gbcli_fail("nmo", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)total, &e)
             : gb_write_floats(out, res, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("nmo", &e);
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
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("nmo", &e);
    gbcli_free(&a);
    return rc;
}
