/* the segment tool: Cut axis 1 into overlapping segments on a new axis 2.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, October 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "carry.h"
#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

/* gb_copy_meta, with epoch<k> moved to epoch<k+1>: the record's time
 * (and its epoch) becomes axis 2, the window starts, and every axis
 * above moves up by one. axis 1, the time within a window, carries no
 * epoch (issue #337). a free key that only starts with epoch is
 * copied as it is. each is written as the input read it (issue
 * #708). */
static int copy_meta(const gb_file *in, gb_file *out, gb_error *e)
{
    char        key[32];
    const char *val;
    int         k, i;

    if (gb_format_set(out, gb_format_get(in), e) != 0 ||
        gb_copy_meta_skip(in, out, "epoch", e) != 0) return -1;
    for (k = 0; k < gb_key_count(in); k++) {
        const char *name = gb_key_at(in, k);

        if (strncmp(name, "epoch", 5) != 0 ||
            !gb_get_string(in, name, &val)) continue;
        if (name[5] >= '1' && name[5] <= '9' && gb_parse_int(name + 5, &i)) {
            snprintf(key, sizeof key, "epoch%d", i + 1);
            if (gb_put_carried(out, key, val, in, name, e) != 0) return -1;
        } else if (gb_put_carried(out, name, val, in, name, e) != 0) return -1;
    }
    return 0;
}

int gb_tool_segment(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *tr  = NULL;
    gb_axis        iax[GB_MAX_DIM + 1];
    gb_axis        ax;
    int64_t        n1, ntr, t, s, nseg;
    int            len, hop, nd, k, ascii;
    size_t         esize, want;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("segment"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("segment", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("segment"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("segment %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("segment"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("segment", &e); goto done; }

    /* everything is settled and checked before the output exists,
     * so a refusal leaves nothing behind. */
    nd = gb_ndim(in);
    if (nd >= GB_MAX_DIM) {
        fprintf(stderr, "segment: the input has %d axes, no room for "
                        "the segment axis\n", nd);
        rc = 1;
        goto done;
    }
    for (k = 1; k <= nd; k++) iax[k] = gb_axis_get(in, k);
    n1  = iax[1].n;
    len = gbcli_int(&a, "len", 0);
    hop = gbcli_int(&a, "hop", 0);
    if (!gbcli_has(&a, "len") || !gbcli_has(&a, "hop")) {
        fprintf(stderr, "segment: len= and hop= must both be given\n");
        rc = 1;
        goto done;
    }
    if (len < 1) {
        fprintf(stderr, "segment: len=%d must be positive\n", len);
        rc = 1;
        goto done;
    }
    if (hop < 1) {
        fprintf(stderr, "segment: hop=%d must be positive\n", hop);
        rc = 1;
        goto done;
    }
    if ((int64_t)len > n1) {
        fprintf(stderr, "segment: len=%d is more than the %lld samples "
                        "of axis 1\n", len, (long long)n1);
        rc = 1;
        goto done;
    }
    nseg = (n1 - len) / hop + 1;

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("segment", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("segment"), &a, 1, &e) != 0 ||
        copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("segment", &e);
        goto done;
    }

    /* axis 1 is the segment's own time, from zero; axis 2 the
     * segment starts; the axes above move up by one. */
    ax   = iax[1];
    ax.n = len;
    ax.o = 0.0;
    if (gb_axis_set(out, 1, ax, &e) != 0) {
        rc = gbcli_fail("segment", &e);
        goto done;
    }
    ax.n     = (int)nseg;
    ax.d     = gb_snap((double)hop * iax[1].d);
    ax.o     = iax[1].o;
    ax.label = "Window";
    ax.unit  = iax[1].unit;
    if (gb_axis_set(out, 2, ax, &e) != 0) {
        rc = gbcli_fail("segment", &e);
        goto done;
    }
    for (k = 2; k <= nd; k++)
        if (gb_axis_set(out, k + 1, iax[k], &e) != 0) {
            rc = gbcli_fail("segment", &e);
            goto done;
        }

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    tr    = malloc((size_t)n1 * esize);
    if (tr == NULL) {
        fprintf(stderr, "segment: out of memory\n");
        rc = 1;
        goto done;
    }
    want = ascii ? (size_t)n1 : (size_t)n1 * esize;

    ntr = 1;
    for (k = 2; k <= nd; k++) ntr *= iax[k].n;

    for (t = 0; t < ntr; t++) {
        if (ascii)
            got = gb_read_floats(in, (float *)(void *)tr, (size_t)n1, &e);
        else
            got = gb_read_raw(in, tr, (size_t)n1 * esize, &e);
        if (got < 0) { rc = gbcli_fail("segment", &e); goto done; }
        if ((size_t)got < want) {
            fprintf(stderr, "segment: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (s = 0; s < nseg; s++) {
            const unsigned char *src = tr + (size_t)s * (size_t)hop * esize;

            if (ascii)
                got = gb_write_floats(out, (const float *)(const void *)src,
                                      (size_t)len, &e);
            else
                got = gb_write_raw(out, src, (size_t)len * esize, &e);
            if (got < 0) { rc = gbcli_fail("segment", &e); goto done; }
        }
    }

done:
    free(tr);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("segment", &e);
    gbcli_free(&a);
    return rc;
}
