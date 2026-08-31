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

static const char *summary = "Pad a hypercube with zeros.";

static void usage(void)
{
    gbcli_usage_head("pad", summary);
    fprintf(stderr,
            "usage: pad [beg1=...] [end1=...] in.rsf out.rsf\n"
            "       pad n1out=512 < in.rsf > out.rsf\n"
            "\n"
            "  beg1= .. beg9=      zeros before each axis; the origin\n"
            "                      moves to o-beg*d\n"
            "  end1= .. end9=      zeros after each axis\n"
            "  n1out= .. n9out=    total samples; sets end when end is\n"
            "                      not given, and both must agree when\n"
            "                      it is\n"
            "  --help              this text\n"
            "\n"
            "Padding never removes anything: an n#out smaller than what\n"
            "the axis holds is refused, before the output exists.\n");
}

int gb_tool_pad(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *row = NULL;  /* one padded output row of axis 1 */
    int            nin[GB_MAX_DIM + 1];
    int            nout[GB_MAX_DIM + 1];
    int            beg[GB_MAX_DIM + 1];
    int            nd, ax, ascii;
    size_t         esize, rowbytes;
    int64_t        otr, t;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pad"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pad", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pad"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pad %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("pad"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pad", &e); goto done; }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];
        int  fam;
        static const char *fmt[] = { "beg%d", "end%d", "n%dout" };

        for (fam = 0; fam < 3; fam++) {
            snprintf(key, sizeof key, fmt[fam], ax);
            if (gbcli_has(&a, key)) {
                fprintf(stderr,
                        "pad: axis %d outside the input's %d\n", ax, nd);
                rc = 1;
                goto done;
            }
        }
    }

    /* the whole padding is settled and checked before the output
     * exists, so a refusal leaves nothing behind. */
    for (ax = 1; ax <= nd; ax++) {
        char bkey[16], ekey[16], okey[16];
        int  end;

        snprintf(bkey, sizeof bkey, "beg%d",  ax);
        snprintf(ekey, sizeof ekey, "end%d",  ax);
        snprintf(okey, sizeof okey, "n%dout", ax);

        nin[ax] = gb_axis_get(in, ax).n;
        beg[ax] = gbcli_int(&a, bkey, 0);
        end     = gbcli_int(&a, ekey, 0);
        if (beg[ax] < 0 || end < 0) {
            fprintf(stderr, "pad: negative padding on axis %d\n", ax);
            rc = 1;
            goto done;
        }
        if (gbcli_has(&a, okey)) {
            int total = gbcli_int(&a, okey, 0);

            if (gbcli_has(&a, ekey)) {
                if (total != beg[ax] + nin[ax] + end) {
                    fprintf(stderr,
                            "pad: %s=%d disagrees with beg+n+end=%d\n",
                            okey, total, beg[ax] + nin[ax] + end);
                    rc = 1;
                    goto done;
                }
            } else {
                end = total - beg[ax] - nin[ax];
                if (end < 0) {
                    fprintf(stderr,
                            "pad: %s=%d holds less than the axis; pad "
                            "never removes anything\n", okey, total);
                    rc = 1;
                    goto done;
                }
            }
        }
        nout[ax] = beg[ax] + nin[ax] + end;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("pad", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pad"), &a, 1, &e) != 0) {
        rc = gbcli_fail("pad", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pad", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++) {
        gb_axis oax = gb_axis_get(in, ax);

        oax.n  = nout[ax];
        oax.o -= (double)beg[ax] * oax.d;
        if (gb_axis_set(out, ax, oax, &e) != 0) {
            rc = gbcli_fail("pad", &e);
            goto done;
        }
    }

    ascii    = gb_format_get(in) == GB_ASCII_FLOAT;
    esize    = ascii ? sizeof(float) : gb_esize(in);
    rowbytes = (size_t)nout[1] * esize;
    row      = malloc(rowbytes);
    if (row == NULL) {
        fprintf(stderr, "pad: out of memory\n");
        rc = 1;
        goto done;
    }

    otr = 1;
    for (ax = 2; ax <= nd; ax++) otr *= nout[ax];

    /* rows of the output in order: one inside the input's box carries
     * the next input row between its zero margins, one outside is
     * zeros end to end. the mapping is monotonic, so the input is
     * read exactly once, in order. */
    for (t = 0; t < otr; t++) {
        int64_t rest   = t;
        int     inside = 1;

        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % nout[ax]) - beg[ax];

            rest /= nout[ax];
            if (idx < 0 || idx >= nin[ax]) inside = 0;
        }
        memset(row, 0, rowbytes);
        if (inside) {
            unsigned char *at = row + (size_t)beg[1] * esize;

            if (ascii)
                got = gb_read_floats(in, (float *)(void *)at,
                                     (size_t)nin[1], &e);
            else
                got = gb_read_raw(in, at, (size_t)nin[1] * esize, &e);
            if (got < 0) { rc = gbcli_fail("pad", &e); goto done; }
            if ((ascii && got < (ssize_t)nin[1]) ||
                (!ascii && (size_t)got < (size_t)nin[1] * esize)) {
                fprintf(stderr, "pad: the input ended early\n");
                rc = 1;
                goto done;
            }
        }
        if (ascii)
            got = gb_write_floats(out, (const float *)(const void *)row,
                                  (size_t)nout[1], &e);
        else
            got = gb_write_raw(out, row, rowbytes, &e);
        if (got < 0) { rc = gbcli_fail("pad", &e); goto done; }
    }

done:
    free(row);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pad", &e);
    gbcli_free(&a);
    return rc;
}
