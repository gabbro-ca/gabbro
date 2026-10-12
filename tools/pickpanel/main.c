/* the pickpanel tool: A dispersion curve from a panel: the guided maximum per frequency.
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
 * Algorithm:  Park, Miller and Xia (1998), SEG Technical Program
 *             Expanded Abstracts, 1377-1380, doi:10.1190/1.1820161;
 *             after Olafsdottir, Erlingsson and Bessason (2018),
 *             Canadian Geotechnical Journal 55:217-233,
 *             doi:10.1139/cgj-2016-0302;
 *             as used in Girard, Shragge and Olofsson (2023),
 *             Geophysics 88(1):B21-B32, doi:10.1190/geo2021-0732.1
 *             and Girard and others (2024), Geophysical Journal
 *             International 239(1):17-36, doi:10.1093/gji/ggae249.
 */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "pickpanel: %s\n", msg);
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
    fprintf(stderr, "pickpanel: %s=%s is not finite\n", key, num(b, v));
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

/* the index of the largest panel value at bin k among velocities
 * lo..hi; -1 when the range is empty */
static int argmax_v(const float *panel, int nk, int k, int lo, int hi,
                    float *val)
{
    int   iv, best = -1;
    float m = 0.0f;

    for (iv = lo; iv <= hi; iv++) {
        float p = panel[(int64_t)iv * nk + k];

        if (best < 0 || p > m) { m = p; best = iv; }
    }
    if (best >= 0) *val = m;
    return best;
}

/* walk from k0 in steps of dir, corridor around the previous pick */
static void walk(const float *panel, int nk, int nv, double o2, double d2,
                 int k0, int dir, double prev, double corr, double qcut,
                 int blo, int bhi, float *pick, float *q)
{
    int k;

    for (k = k0 + dir; k >= 0 && k < nk; k += dir) {
        double vlo = prev * (1.0 - corr), vhi = prev * (1.0 + corr);
        int    lo  = sat_int(ceil ((vlo - o2) / d2 - 1e-9));
        int    hi  = sat_int(floor((vhi - o2) / d2 + 1e-9));
        float  val;
        int    iv;

        if (lo < blo) lo = blo;
        if (hi > bhi) hi = bhi;
        if (hi < lo) break;
        iv = argmax_v(panel, nk, k, lo, hi, &val);
        if (iv < 0 || (double)val < qcut) break;
        prev    = o2 + iv * d2;
        pick[k] = (float)prev;
        q[k]    = val;
    }
    (void)nv;
}

int gb_tool_pickpanel(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    gb_file    *qf    = NULL;
    float      *data  = NULL;
    float      *pick  = NULL;
    float      *qual  = NULL;
    const char *qpath;
    gb_axis     ax1, ax2;
    double      corr, qmin, f0, vmin, vmax;
    int         nd, nk, nv, blo, bhi, npan, pn, ax;
    int64_t     total;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pickpanel"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pickpanel", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pickpanel"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pickpanel %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("pickpanel"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    corr  = gbcli_float(&a, "corr", 0.2);
    qmin  = gbcli_float(&a, "qmin", 0.0);
    if (gbcli_output_named(&a, "qout", &qpath, &e) != 0) {
        rc = gbcli_fail("pickpanel", &e);
        goto done;
    }
    if (need_finite("corr", corr) || need_finite("qmin", qmin)) {
        rc = 1;
        goto done;
    }
    if (!(corr >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "pickpanel: corr=%s must not be negative\n",
                num(b1, corr));
        rc = 1;
        goto done;
    }
    if (!(qmin >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "pickpanel: qmin=%s must not be negative\n",
                num(b1, qmin));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }
    nd = gb_ndim(in);
    if (nd < 2 || gb_axis_get(in, 2).n < 2) {
        rc = fail_msg("a panel needs phase velocity on axis 2");
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    nk  = ax1.n;
    nv  = ax2.n;
    if (need_finite("o1", ax1.o) || need_finite("d1", ax1.d) ||
        need_finite("o2", ax2.o) || need_finite("d2", ax2.d)) {
        rc = 1;
        goto done;
    }
    if (!(ax2.d > 0.0) || !(ax2.o + (nv - 1) * ax2.d > 0.0)) {
        rc = fail_msg("the velocity axis must increase and end positive");
        goto done;
    }
    vmin = gbcli_has(&a, "vmin") ? gbcli_float(&a, "vmin", 0.0) : ax2.o;
    vmax = gbcli_has(&a, "vmax") ? gbcli_float(&a, "vmax", 0.0)
                                 : ax2.o + (nv - 1) * ax2.d;
    if (need_finite("vmin", vmin) || need_finite("vmax", vmax)) {
        rc = 1;
        goto done;
    }
    blo  = sat_int(ceil ((vmin - ax2.o) / ax2.d - 1e-9));
    bhi  = sat_int(floor((vmax - ax2.o) / ax2.d + 1e-9));
    if (blo < 0) blo = 0;
    if (bhi > nv - 1) bhi = nv - 1;
    if (bhi < blo) {
        rc = fail_msg("no velocity of the panel lies between vmin= and vmax=");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to pick from");
        goto done;
    }
    if (total / ((int64_t)nk * nv) > INT_MAX) {
        rc = fail_msg("more panels than an int can count");
        goto done;
    }
    npan  = (int)(total / ((int64_t)nk * nv));
    data  = malloc((size_t)total * sizeof *data);
    pick  = calloc((size_t)nk * (size_t)npan, sizeof *pick);
    qual  = calloc((size_t)nk * (size_t)npan, sizeof *qual);
    if (data == NULL || pick == NULL || qual == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("pickpanel", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (pn = 0; pn < npan; pn++) {
        const float *panel = data + (int64_t)pn * nk * nv;
        float       *pk    = pick + (int64_t)pn * nk;
        float       *qq    = qual + (int64_t)pn * nk;
        float        gmax  = 0.0f, val;
        int          k, kg = 0, k0, iv;
        double       qcut, prev;

        for (k = 0; k < nk; k++) {
            int best = argmax_v(panel, nk, k, blo, bhi, &val);

            if (best >= 0 && (k == 0 || val > gmax)) { gmax = val; kg = k; }
        }
        qcut = qmin * (double)gmax;
        if (gbcli_has(&a, "f0")) {
            f0 = gbcli_float(&a, "f0", 0.0);
            if (need_finite("f0", f0)) {
                rc = 1;
                goto done;
            }
            k0 = sat_int(floor((f0 - ax1.o) / ax1.d + 0.5));
            if (k0 < 0) k0 = 0;
            if (k0 > nk - 1) k0 = nk - 1;
        } else {
            k0 = kg;
        }
        iv = argmax_v(panel, nk, k0, blo, bhi, &val);
        if (iv < 0 || (double)val < qcut) continue;
        prev   = ax2.o + iv * ax2.d;
        pk[k0] = (float)prev;
        qq[k0] = val;
        walk(panel, nk, nv, ax2.o, ax2.d, k0, +1, prev, corr, qcut,
             blo, bhi, pk, qq);
        walk(panel, nk, nv, ax2.o, ax2.d, k0, -1, prev, corr, qcut,
             blo, bhi, pk, qq);
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pickpanel"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pickpanel", &e);
        goto done;
    }
    /* the velocity axis goes; the panel axes beyond it move down one */
    for (ax = 2; ax <= nd; ax++) {
        gb_axis nax;

        if (ax < nd) {
            nax = gb_axis_get(in, ax + 1);
        } else {
            nax.n = 1; nax.d = 1.0; nax.o = 0.0;
            nax.label = NULL; nax.unit = NULL;
        }
        if (gb_axis_set(out, ax, nax, &e) != 0) {
            rc = gbcli_fail("pickpanel", &e);
            goto done;
        }
    }
    if (gb_write_floats(out, pick, (size_t)nk * (size_t)npan, &e) < 0) {
        rc = gbcli_fail("pickpanel", &e);
        goto done;
    }
    if (qpath != NULL) {
        qf = gb_open_write(qpath, &e);
        if (qf == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
        if (gbcli_stamp(qf, gb_tool_find("pickpanel"), &a, 1, &e) != 0 ||
            gb_copy_meta(out, qf, &e) != 0 ||
            gb_write_floats(qf, qual, (size_t)nk * (size_t)npan, &e) < 0) {
            rc = gbcli_fail("pickpanel", &e);
            goto done;
        }
    }

done:
    free(data);
    free(pick);
    free(qual);
    gb_close(in, &e);
    if (rc != 0) { gb_discard(out); gb_discard(qf); }
    gb_close(qf, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pickpanel", &e);
    gbcli_free(&a);
    return rc;
}
