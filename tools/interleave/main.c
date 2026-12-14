/* the interleave tool: Merge files plane by plane along an axis.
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
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define MAXIN 64

/* row k of input i goes to (k - 1) * nin + i + 1 along axis 1, the
 * rows alternating; ctx holds the rows of each input and nin. */
static int weave_row(int i, int k, const void *ctx)
{
    const int *c = ctx;

    return k <= c[0] ? (k - 1) * c[1] + i + 1 : 0;
}

/* no row keeps its name. */
static int drop_row(int i, int k, const void *ctx)
{
    (void)i;
    (void)k;
    (void)ctx;
    return 0;
}

int gb_tool_interleave(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in[MAXIN] = { NULL };
    gb_file       *out = NULL;
    unsigned char *blk = NULL;
    gb_axis        cax[GB_MAX_DIM + 1];
    int            wmap[2];
    const char    *dup = NULL;  /* a row name the weave would repeat */
    int            rep = 0;
    int            nin, i, ax, nd, axis, na, k, ascii;
    size_t         esize;
    int64_t        inner, outer, t;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("interleave"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("interleave", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("interleave"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("interleave %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("interleave"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    gbcli_stdin_unread(&a, "interleave");
    nin = gbcli_ninput(&a);
    if (nin < 2 || nin > MAXIN) {
        fprintf(stderr, "interleave: between 2 and %d inputs\n", MAXIN);
        gbcli_free(&a);
        return 1;
    }
    for (i = 0; i < nin; i++) {
        in[i] = gb_open_read(gbcli_input(&a, i), &e);
        if (in[i] == NULL) { rc = gbcli_fail("interleave", &e); goto done; }
    }

    nd = gb_ndim(in[0]);
    for (i = 1; i < nin; i++)
        if (gb_ndim(in[i]) > nd) nd = gb_ndim(in[i]);
    axis = gbcli_int(&a, "axis", 2);
    if (axis < 1 || axis > nd) {
        fprintf(stderr, "interleave: axis=%d outside the inputs' %d\n",
                axis, nd);
        rc = 1;
        goto done;
    }

    /* one shape and one format across the board, every axis included,
     * checked before the output exists. */
    for (i = 1; i < nin; i++) {
        if (gb_format_get(in[i]) != gb_format_get(in[0])) {
            fprintf(stderr,
                    "interleave: input %d has a different data format; "
                    "run dd first\n", i + 1);
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            int na1 = ax <= gb_ndim(in[i]) ? gb_axis_get(in[i], ax).n : 1;
            int na0 = ax <= gb_ndim(in[0]) ? gb_axis_get(in[0], ax).n : 1;

            if (na1 != na0) {
                fprintf(stderr,
                        "interleave: input %d has n%d=%d, the first "
                        "has %d\n", i + 1, ax, na1, na0);
                rc = 1;
                goto done;
            }
        }
    }
    /* the inputs' common shape: each axis as the first input that
     * declares it has it, so an axis past the first input's last n<i>
     * (length 1 by the check above) is not read there as n=0, and the
     * order of the inputs does not change the output (issue #481). */
    for (ax = 1; ax <= nd; ax++) {
        i = 0;
        while (gb_ndim(in[i]) < ax) i++;
        cax[ax] = gb_axis_get(in[i], ax);
    }
    na = cax[axis].n;
    if ((int64_t)na * nin > INT_MAX) {
        fprintf(stderr, "interleave: axis %d would hold %lld samples, past "
                "the int limit\n", axis, (long long)na * nin);
        rc = 1;
        goto done;
    }

    /* along axis 1 the names key1..keyN of a header table alternate
     * as the rows do, each row keeping its input's name, while they
     * stay unique: rows are picked by name, so where two rows would
     * share one (tables that share names) the names are dropped, said
     * once (issue #483). */
    wmap[0] = na;
    wmap[1] = nin;
    if (axis == 1) rep = gb_row_names_repeat(in, nin, weave_row, wmap, &dup);
    if (rep < 0) {
        fprintf(stderr, "interleave: out of memory\n");
        rc = 1;
        goto done;
    }

    out = gbcli_open_output(&a, -1, &e);
    if (out == NULL) { rc = gbcli_fail("interleave", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("interleave"), &a, gbcli_ninput(&a), &e) != 0) {
        rc = gbcli_fail("interleave", &e);
        goto done;
    }
    if ((axis == 1 ? gb_copy_meta_rows(in, nin, out, rep ? drop_row : weave_row,
                                       wmap, &e)
                   : gb_copy_meta(in[0], out, &e)) != 0) {
        rc = gbcli_fail("interleave", &e);
        goto done;
    }
    if (rep)
        fprintf(stderr, "interleave: axis=1 would give two rows the name "
                "\"%s\", so the row names key1=, key2=, ... are dropped\n",
                dup);
    {
        gb_axis oax = cax[axis];

        oax.n = na * nin;
        if (gb_axis_set(out, axis, oax, &e) != 0) {
            rc = gbcli_fail("interleave", &e);
            goto done;
        }
    }

    ascii = gb_format_get(in[0]) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in[0]);
    inner = 1;
    for (ax = 1; ax < axis; ax++) inner *= cax[ax].n;
    outer = 1;
    for (ax = axis + 1; ax <= nd; ax++) outer *= cax[ax].n;

    if ((uint64_t)inner > SIZE_MAX / esize) {
        fprintf(stderr, "interleave: plane too large\n");
        rc = 1;
        goto done;
    }
    blk = malloc((size_t)inner * esize);
    if (blk == NULL) {
        fprintf(stderr, "interleave: out of memory\n");
        rc = 1;
        goto done;
    }

    for (t = 0; t < outer; t++) {
        for (k = 0; k < na; k++) {
            for (i = 0; i < nin; i++) {
                if (ascii)
                    got = gb_read_floats(in[i], (float *)(void *)blk,
                                         (size_t)inner, &e);
                else
                    got = gb_read_raw(in[i], blk,
                                      (size_t)inner * esize, &e);
                if (got < 0) {
                    rc = gbcli_fail("interleave", &e);
                    goto done;
                }
                if ((ascii && got < (ssize_t)inner) ||
                    (!ascii && (size_t)got < (size_t)inner * esize)) {
                    fprintf(stderr,
                            "interleave: input %d ended early\n", i + 1);
                    rc = 1;
                    goto done;
                }
                if (ascii)
                    got = gb_write_floats(out,
                                          (const float *)(const void *)blk,
                                          (size_t)inner, &e);
                else
                    got = gb_write_raw(out, blk,
                                       (size_t)inner * esize, &e);
                if (got < 0) {
                    rc = gbcli_fail("interleave", &e);
                    goto done;
                }
            }
        }
    }

done:
    free(blk);
    for (i = 0; i < MAXIN; i++) if (in[i] != NULL) gb_close(in[i], &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("interleave", &e);
    gbcli_free(&a);
    return rc;
}
