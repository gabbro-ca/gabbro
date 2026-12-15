/* the mutter tool: Mute above or below a linear time-offset line.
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

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes with when it is nan or inf: it
 * would write a nan output with exit 0, or index with it. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "mutter: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_mutter(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *xoff = NULL;      /* the offsets of x=, when given */
    const char *xpath;
    gb_axis   ax1, ax2;
    double    t0, slope, x0, tlen;
    int       inner, have_v0, dbl;
    int64_t   total, nrest, rest;
    int       n1, n2, i, j;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("mutter"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("mutter", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("mutter"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("mutter %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("mutter"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_v0 = gbcli_has(&a, "v0");
    if (have_v0 && gbcli_has(&a, "slope")) {
        fprintf(stderr, "mutter: slope= and v0= say the same line twice; "
                "use one\n");
        rc = 1;
        goto done;
    }
    if (!gbcli_has(&a, "t0") && !gbcli_has(&a, "slope") && !have_v0) {
        fprintf(stderr, "mutter: no t0=, slope=, or v0= names a mute "
                "line\n");
        rc = 1;
        goto done;
    }
    t0    = gbcli_float(&a, "t0", 0.0);
    x0    = gbcli_float(&a, "x0", 0.0);
    tlen  = gbcli_float(&a, "tlen", 0.0);
    inner = gbcli_bool(&a, "inner", 0);
    xpath = gbcli_str(&a, "x", NULL);
    if (need_finite("t0", t0) || need_finite("x0", x0) ||
        need_finite("tlen", tlen)) {
        rc = 1;
        goto done;
    }
    if (have_v0) {
        double v0 = gbcli_float(&a, "v0", 0.0);

        if (need_finite("v0", v0)) {
            rc = 1;
            goto done;
        }
        if (v0 == 0.0) {
            fprintf(stderr, "mutter: v0=0 is not a velocity\n");
            rc = 1;
            goto done;
        }
        slope = 1.0 / v0;
    } else {
        slope = gbcli_float(&a, "slope", 0.0);
        if (need_finite("slope", slope)) {
            rc = 1;
            goto done;
        }
    }
    if (tlen < 0.0) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "mutter: tlen=%s must not be negative\n",
                num(b1, tlen));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("mutter", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("mutter", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (gb_ndim(in) < 2) {
        fprintf(stderr, "mutter: the input has no axis 2 to carry "
                "offsets\n");
        rc = 1;
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        fprintf(stderr, "mutter: the input holds nothing to mute\n");
        rc = 1;
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    /* x= gives one offset per trace in place of o2 and d2 (issue
     * #285); without it the offsets are o2 + j d2, as they were */
    if (xpath != NULL) {
        xoff = malloc((size_t)n2 * sizeof *xoff);
        if (xoff == NULL) {
            fprintf(stderr, "mutter: out of memory\n");
            rc = 1;
            goto done;
        }
        if (gbcli_read_offsets("mutter", xpath, n2, xoff, NULL, 0) != 0) {
            rc = 1;
            goto done;
        }
    }
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    if (data == NULL && ddat == NULL) {
        fprintf(stderr, "mutter: out of memory\n");
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("mutter", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "mutter: the input ended early\n");
        rc = 1;
        goto done;
    }
    if (xpath == NULL) gbcli_warn_trace_axis(in, "mutter");

    for (rest = 0; rest < nrest; rest++) {
        for (j = 0; j < n2; j++) {
            int64_t at    = (rest * n2 + j) * n1;
            double  x     = xoff != NULL ? xoff[j]
                                         : ax2.o + (double)j * ax2.d;
            double  tmute = t0 + slope * fabs(x - x0);

            for (i = 0; i < n1; i++) {
                double t = ax1.o + (double)i * ax1.d;
                double s = inner ? tmute - t : t - tmute;
                double w;

                if (tlen > 0.0) {
                    w = s / tlen;
                    if (w < 0.0) w = 0.0;
                    if (w > 1.0) w = 1.0;
                } else {
                    w = s >= 0.0 ? 1.0 : 0.0;
                }
                if (dbl) ddat[at + i] = ddat[at + i] * w;
                else     data[at + i] = (float)((double)data[at + i] * w);
            }
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("mutter", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("mutter"), &a, 1, &e) != 0) {
        rc = gbcli_fail("mutter", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("mutter", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, ddat, (size_t)total, &e)
             : gb_write_floats(out, data, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("mutter", &e);
        goto done;
    }

done:
    free(data);
    free(ddat);
    free(xoff);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("mutter", &e);
    gbcli_free(&a);
    return rc;
}
