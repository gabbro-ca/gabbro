/* the envelope tool: The envelope of each trace, or its Hilbert quadrature.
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
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "envelope: %s\n", msg);
    return 1;
}

int gb_tool_envelope(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *cx   = NULL;
    cfft_plan plan = NULL;
    int       hilb, nin, i, k, dbl;
    int64_t   total, ntr, tr;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("envelope"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("envelope", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("envelope"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("envelope %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("envelope"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    hilb = gbcli_bool(&a, "hilbert", 0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("envelope", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("envelope", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nin = gb_axis_get(in, 1).n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples for an "
                      "analytic signal");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to transform");
        goto done;
    }
    ntr  = total / nin;
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    cx   = malloc((size_t)nin * 2 * sizeof *cx);
    plan = make_cfft_plan((size_t)nin);
    if ((data == NULL && ddat == NULL) || cx == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("envelope", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        int64_t at = tr * nin;

        for (i = 0; i < nin; i++) {
            cx[2 * i]     = dbl ? ddat[at + i] : (double)data[at + i];
            cx[2 * i + 1] = 0.0;
        }
        if (cfft_forward(plan, cx, 1.0) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        /* the analytic weights: keep bin 0 (and the nyquist bin of an
         * even length), double 0 < k < n/2, zero the rest. */
        for (k = 1; k < nin; k++) {
            if (2 * k < nin) {
                cx[2 * k]     *= 2.0;
                cx[2 * k + 1] *= 2.0;
            } else if (2 * k > nin) {
                cx[2 * k]     = 0.0;
                cx[2 * k + 1] = 0.0;
            }
        }
        if (cfft_backward(plan, cx, 1.0 / (double)nin) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        for (i = 0; i < nin; i++) {
            double v = hilb
                     ? cx[2 * i + 1]
                     : sqrt(cx[2 * i]     * cx[2 * i]
                          + cx[2 * i + 1] * cx[2 * i + 1]);

            if (dbl) ddat[at + i] = v;
            else     data[at + i] = (float)v;
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("envelope", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("envelope"), &a, 1, &e) != 0) {
        rc = gbcli_fail("envelope", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("envelope", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, ddat, (size_t)total, &e)
             : gb_write_floats(out, data, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("envelope", &e);
        goto done;
    }

done:
    free(data);
    free(ddat);
    free(cx);
    if (plan) destroy_cfft_plan(plan);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("envelope", &e);
    gbcli_free(&a);
    return rc;
}
