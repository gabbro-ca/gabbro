/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

static const char *summary = "Zero a portion of a hypercube.";

static void usage(void)
{
    gbcli_usage_head("cut", summary);
    fprintf(stderr,
            "usage: cut [n1=...] [f1=...] [j1=...] in.rsf out.rsf\n"
            "       cut min1=0.2 max1=0.4 < in.rsf > out.rsf\n"
            "\n"
            "  n1= .. n9=      samples to zero per axis; default all\n"
            "  f1= .. f9=      first sample, 0-based; negative counts\n"
            "                  from the end\n"
            "  j1= .. j9=      zero every j-th sample\n"
            "  min1= .. min9=  lowest coordinate to zero, inclusive\n"
            "  max1= .. max9=  highest coordinate to zero, inclusive\n"
            "  --help          this text\n"
            "\n"
            "The complement of window: the same selection, erased in\n"
            "place of extracted, the shape and header untouched. An\n"
            "element is zeroed only where every axis selects it.\n"
            "Float data only; run dd first for anything else.\n");
}

int gb_tool_cut(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in  = NULL;
    gb_file  *out = NULL;
    float    *tr  = NULL;
    gb_win    w[GB_MAX_DIM + 1];
    int       nin[GB_MAX_DIM + 1];
    int       nd, ax, i;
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
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("cut"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("cut", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "cut: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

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

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("cut", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("cut"), &a, 1, &e) != 0) {
        rc = gbcli_fail("cut", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("cut", &e);
        goto done;
    }

    tr = malloc((size_t)nin[1] * sizeof *tr);
    if (tr == NULL) {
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

        got = gb_read_floats(in, tr, (size_t)nin[1], &e);
        if (got < 0) { rc = gbcli_fail("cut", &e); goto done; }
        if (got < (ssize_t)nin[1]) {
            fprintf(stderr, "cut: the input ended early\n");
            rc = 1;
            goto done;
        }
        if (hit)
            for (i = 0; i < w[1].n; i++)
                tr[w[1].f + i * w[1].j] = 0.0f;
        if (gb_write_floats(out, tr, (size_t)nin[1], &e) < 0) {
            rc = gbcli_fail("cut", &e);
            goto done;
        }
    }

done:
    free(tr);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("cut", &e);
    gbcli_free(&a);
    return rc;
}
