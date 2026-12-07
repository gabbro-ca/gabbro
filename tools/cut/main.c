/* the cut tool: Zero a portion of a hypercube.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_cut(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in  = NULL;
    gb_file  *out = NULL;
    float    *tr  = NULL;
    double   *dtr = NULL;       /* a double input's trace */
    gb_win    w[GB_MAX_DIM + 1];
    int       nin[GB_MAX_DIM + 1];
    int       nd, ax, i, dbl;
    int64_t   ntr, t;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("cut"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("cut", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("cut"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("cut %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("cut"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("cut", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("cut", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];
        int  fam;
        static const char *fmt[] = { "n%d", "f%d", "j%d", "min%d", "max%d" };

        for (fam = 0; fam < 5; fam++) {
            snprintf(key, sizeof key, fmt[fam], ax);
            if (gbcli_has(&a, key)) {
                fprintf(stderr,
                        "cut: axis %d outside the input's %d\n", ax, nd);
                rc = 1;
                goto done;
            }
        }
    }
    for (ax = 1; ax <= nd; ax++) {
        gb_axis iax = gb_axis_get(in, ax);

        nin[ax] = iax.n;
        if (gbcli_axis_window(&a, "cut", ax, iax, &w[ax]) != 0) {
            rc = 1;
            goto done;
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("cut", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("cut"), &a, 1, &e) != 0) {
        rc = gbcli_fail("cut", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("cut", &e);
        goto done;
    }

    if (dbl) dtr = malloc((size_t)nin[1] * sizeof *dtr);
    else     tr  = malloc((size_t)nin[1] * sizeof *tr);
    if (tr == NULL && dtr == NULL) {
        fprintf(stderr, "cut: out of memory\n");
        rc = 1;
        goto done;
    }

    ntr = 1;
    for (ax = 2; ax <= nd; ax++) ntr *= nin[ax];

    for (t = 0; t < ntr; t++) {
        int64_t rest = t;
        int     hit  = 1;

        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % nin[ax]) - w[ax].f;

            rest /= nin[ax];
            if (idx < 0 || idx % w[ax].j != 0 || idx / w[ax].j >= w[ax].n)
                hit = 0;
        }

        got = dbl ? gb_read_reals(in, dtr, (size_t)nin[1], &e)
                  : gb_read_floats(in, tr, (size_t)nin[1], &e);
        if (got < 0) { rc = gbcli_fail("cut", &e); goto done; }
        if (got < (ssize_t)nin[1]) {
            fprintf(stderr, "cut: the input ended early\n");
            rc = 1;
            goto done;
        }
        if (hit)
            for (i = 0; i < w[1].n; i++) {
                if (dbl) dtr[w[1].f + i * w[1].j] = 0.0;
                else     tr[w[1].f + i * w[1].j]  = 0.0f;
            }
        if ((dbl ? gb_write_reals(out, dtr, (size_t)nin[1], &e)
                 : gb_write_floats(out, tr, (size_t)nin[1], &e)) < 0) {
            rc = gbcli_fail("cut", &e);
            goto done;
        }
    }

done:
    free(tr);
    free(dtr);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("cut", &e);
    gbcli_free(&a);
    return rc;
}
