/* the dix tool: Interval velocity from rms velocity, and back.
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
    fprintf(stderr, "dix: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* sample k of the input, held as float (data) or as double (ddat, the
 * other NULL), read as a double. */
static double get(const float *data, const double *ddat, int64_t k)
{
    return ddat != NULL ? ddat[k] : (double)data[k];
}

/* and written back: a float input takes the value narrowed by a cast,
 * the narrowing the tool has always written. */
static void put(float *data, double *ddat, int64_t k, double x)
{
    if (ddat != NULL) ddat[k] = x;
    else              data[k] = (float)x;
}

int gb_tool_dix(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ddat = NULL;      /* a double input's values */
    gb_axis   ax1;
    int       inverse, n1, i, dbl;
    int64_t   total, ntr, tr;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("dix"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("dix", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("dix"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("dix %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("dix"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    inverse = gbcli_bool(&a, "inv", 0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("dix", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("dix", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    ax1 = gb_axis_get(in, 1);
    n1  = ax1.n;
    if (gb_ndim(in) < 1 || n1 < 1) {
        rc = fail_msg("the input has no axis 1 to invert along");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (!(ax1.o >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "dix: the time axis starts at o1=%s; Dix wants "
                "zero-offset time, at or after zero\n", num(b1, ax1.o));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof *ddat : sizeof *data)) {
        rc = fail_msg("the input holds nothing to invert");
        goto done;
    }
    ntr = total / n1;
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    if (data == NULL && ddat == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("dix", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        const int64_t at = tr * n1;

        for (i = 0; i < n1; i++) {
            if (!(get(data, ddat, at + i) > 0.0)) {
                char b1[GB_NUM_MAX];

                fprintf(stderr, "dix: trace %lld holds %s at sample "
                        "%d, not a velocity\n", (long long)(tr + 1),
                        num(b1, get(data, ddat, at + i)), i + 1);
                rc = 1;
                goto done;
            }
        }

        if (!inverse) {
            /* rms to interval: vint^2 is the slope of w = t vrms^2,
             * the first sample keeping its rms value. walk from the
             * deep end so each step still reads the rms pair. */
            for (i = n1 - 1; i >= 1; i--) {
                double t1 = ax1.o + (double)i * ax1.d;
                double t0 = t1 - ax1.d;
                double dw = t1 * get(data, ddat, at + i)
                               * get(data, ddat, at + i)
                          - t0 * get(data, ddat, at + i - 1)
                               * get(data, ddat, at + i - 1);

                if (!(dw > 0.0)) {
                    fprintf(stderr, "dix: trace %lld falls too fast "
                            "into sample %d: Dix gives a negative "
                            "squared interval velocity there\n",
                            (long long)(tr + 1), i + 1);
                    rc = 1;
                    goto done;
                }
                put(data, ddat, at + i, sqrt(dw / ax1.d));
            }
        } else {
            /* interval to rms: accumulate w and read it back. the
             * first sample is its own rms (w = t v^2 either way). */
            double w = (ax1.o) * get(data, ddat, at)
                               * get(data, ddat, at);

            for (i = 1; i < n1; i++) {
                double t = ax1.o + (double)i * ax1.d;

                w += get(data, ddat, at + i) * get(data, ddat, at + i)
                   * ax1.d;
                put(data, ddat, at + i, sqrt(w / t));
            }
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("dix", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("dix"), &a, 1, &e) != 0) {
        rc = gbcli_fail("dix", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("dix", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, ddat, (size_t)total, &e)
             : gb_write_floats(out, data, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("dix", &e);
        goto done;
    }

done:
    free(data);
    free(ddat);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("dix", &e);
    gbcli_free(&a);
    return rc;
}
