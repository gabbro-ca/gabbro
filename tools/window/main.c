/* the window tool: Keep a portion of a hypercube.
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

#include "carry.h"
#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

/* the row a header key names: k for key<k> (digits, no leading zero),
 * 0 for any other key, "keyword" included. */
static int row_key(const char *key)
{
    int k;

    if (strncmp(key, "key", 3) != 0 || key[3] < '1' || key[3] > '9')
        return 0;
    return gb_parse_int(key + 3, &k) ? k : 0;
}

/* the free keys gb_copy_meta_skip left behind that are not row names
 * go back in their order; then, when named, the rows kept are named
 * key1..keym in output order, from rname for rows= (the name of input
 * row ridx + 1) or else from the names of the rows f + m j, found by
 * walking the header's keys (issue #155). each is written as the
 * input read it, bare or quoted (issue #708). returns 0, -1 on a
 * header error in e, or -2 when memory ran out, said on stderr. */
static int put_keys(const gb_file *in, gb_file *out, gb_win w1,
                    char **rname, const int *ridx, int nrows, int named,
                    gb_error *e)
{
    const char **nkey = NULL;   /* the input key naming each kept row */
    char         key[32];
    char         src[32];
    int          k, m, rc = 0;

    for (k = 0; k < gb_key_count(in); k++) {
        const char *ik = gb_key_at(in, k);
        const char *val;

        if (strncmp(ik, "key", 3) != 0 || row_key(ik) > 0) continue;
        if (gb_get_string(in, ik, &val) &&
            gb_put_carried(out, ik, val, in, ik, e) != 0)
            return -1;
    }
    if (!named || w1.n <= 0) return 0;
    if (nrows > 0) {
        for (m = 0; m < nrows; m++) {
            snprintf(key, sizeof key, "key%d", m + 1);
            snprintf(src, sizeof src, "key%d", ridx[m] + 1);
            if (gb_put_carried(out, key, rname[m], in, src, e) != 0)
                return -1;
        }
        return 0;
    }
    nkey = calloc((size_t)w1.n, sizeof *nkey);
    if (nkey == NULL) {
        fprintf(stderr, "window: out of memory\n");
        return -2;
    }
    for (k = 0; k < gb_key_count(in); k++) {
        const char *ik  = gb_key_at(in, k);
        int         off = row_key(ik) - 1 - w1.f;

        if (row_key(ik) < 1 || off < 0 || off % w1.j != 0 ||
            off / w1.j >= w1.n) continue;
        nkey[off / w1.j] = ik;
    }
    for (m = 0; m < w1.n && rc == 0; m++) {
        const char *val;

        if (nkey[m] == NULL || !gb_get_string(in, nkey[m], &val)) continue;
        snprintf(key, sizeof key, "key%d", m + 1);
        rc = gb_put_carried(out, key, val, in, nkey[m], e);
    }
    free(nkey);
    return rc;
}

int gb_tool_window(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *tr  = NULL;  /* one input row of axis 1        */
    unsigned char *row = NULL;  /* the selected part of that row  */
    gb_win         w[GB_MAX_DIM + 1];
    gb_axis        oax[GB_MAX_DIM + 1];
    int            nin[GB_MAX_DIM + 1];
    int            nd, ax, i, nu;
    size_t         esize;
    int64_t        ntr, t;
    int            ascii, can_seek;
    const char    *rows;
    char          *rbuf  = NULL;  /* the rows= list, tokenized in place */
    char         **rname = NULL;  /* selected row names, in given order */
    int           *ridx  = NULL;  /* their 0-based axis-1 indices       */
    int            nrows = 0;
    int            squeeze, named, moved, cut, k;
    int            to[GB_MAX_DIM];
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("window"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("window", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("window"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("window %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("window"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("window", &e); goto done; }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];
        int  fam;
        static const char *fmt[] = { "n%d", "f%d", "j%d", "min%d", "max%d" };

        for (fam = 0; fam < 5; fam++) {
            snprintf(key, sizeof key, fmt[fam], ax);
            if (gbcli_has(&a, key)) {
                fprintf(stderr,
                        "window: axis %d outside the input's %d\n", ax, nd);
                rc = 1;
                goto done;
            }
        }
    }

    /* rows= trades the f/j/n machinery on axis 1 for a gather of
     * named rows, resolved against the input's key1=..keyN= names
     * before the output exists. */
    rows = gbcli_str(&a, "rows", NULL);
    if (rows != NULL) {
        static const char *excl[] = { "n1", "f1", "j1", "min1", "max1" };
        gb_axis iax1 = gb_axis_get(in, 1);
        char   *tok;

        for (i = 0; i < 5; i++)
            if (gbcli_has(&a, excl[i])) {
                fprintf(stderr,
                        "window: rows= replaces %s= on axis 1\n", excl[i]);
                rc = 1;
                goto done;
            }

        rbuf  = malloc(strlen(rows) + 1);
        rname = malloc((strlen(rows) / 2 + 1) * sizeof *rname);
        ridx  = malloc((strlen(rows) / 2 + 1) * sizeof *ridx);
        if (rbuf == NULL || rname == NULL || ridx == NULL) {
            fprintf(stderr, "window: out of memory\n");
            rc = 1;
            goto done;
        }
        strcpy(rbuf, rows);

        /* the lowest row whose key<k> holds the name, found by walking
         * the header's keys rather than every row of axis 1. */
        for (tok = strtok(rbuf, ","); tok; tok = strtok(NULL, ",")) {
            int hit = 0;

            for (k = 0; k < gb_key_count(in); k++) {
                const char *key = gb_key_at(in, k);
                const char *val;
                int         r   = row_key(key);

                if (r < 1 || r > iax1.n || (hit > 0 && r >= hit)) continue;
                if (gb_get_string(in, key, &val) && strcmp(val, tok) == 0)
                    hit = r;
            }
            if (hit > 0) {
                rname[nrows] = tok;
                ridx[nrows]  = hit - 1;
                nrows++;
            } else {
                fprintf(stderr,
                        "window: rows= names \"%s\" but no key1=..key%d= "
                        "holds it\n", tok, iax1.n);
                rc = 1;
                goto done;
            }
        }
        if (nrows == 0) {
            fprintf(stderr, "window: rows= names nothing\n");
            rc = 1;
            goto done;
        }
    }

    /* the whole window is settled and checked before the output
     * exists, so a refusal leaves nothing behind. */
    for (ax = 1; ax <= nd; ax++) {
        gb_axis iax = gb_axis_get(in, ax);

        nin[ax] = iax.n;
        if (ax == 1 && nrows > 0) {
            w[1].f = ridx[0];
            w[1].j = 1;
            w[1].n = nrows;
        } else if (gbcli_axis_window(&a, "window", ax, iax, &w[ax]) != 0) {
            rc = 1;
            goto done;
        }
        oax[ax]    = iax;
        oax[ax].n  = w[ax].n;
        /* what the window does not change is written as it was read
         * (issue #294); what it derives is snapped, and an origin
         * that cancels is zero (issue #268). */
        if (w[ax].f != 0)
            oax[ax].o = gb_snap_sum(iax.o, (double)w[ax].f * iax.d);
        if (w[ax].j != 1)
            oax[ax].d = gb_snap(iax.d * (double)w[ax].j);
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("window", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("window"), &a, 1, &e) != 0) {
        rc = gbcli_fail("window", &e);
        goto done;
    }
    /* the names key1..keyN belong to the rows of axis 1. a gather by
     * rows=, or a window of axis 1 by f1, j1, n1 on a header that
     * names its rows, leaves the stale names behind and names the
     * kept rows key1..keym, so the output is a header table whose
     * names are true again; where squeeze moves a single kept row
     * behind the other axes, axis 1 holds no rows and no name is
     * written. any other header keeps every key as it was. */
    squeeze = gbcli_bool(&a, "squeeze", 1);
    moved   = 0;
    if (squeeze && nd >= 1 && oax[1].n == 1)
        for (ax = 2; ax <= nd; ax++) if (oax[ax].n != 1) moved = 1;
    cut   = nd >= 1 && (nrows > 0 || w[1].f != 0 || w[1].j != 1 ||
                        w[1].n != nin[1]);
    named = nrows > 0;
    for (k = 0; k < gb_key_count(in) && !named; k++)
        named = row_key(gb_key_at(in, k)) > 0;
    /* where each axis goes under the squeeze below, so the keys bound
     * to an axis by number follow it (issue #367). */
    nu = 0;
    for (ax = 1; ax <= nd; ax++)
        to[ax - 1] = (!squeeze || oax[ax].n != 1) ? ++nu : 0;
    for (ax = 1; ax <= nd; ax++)
        if (to[ax - 1] == 0) to[ax - 1] = nu > 0 ? ++nu : ax;
    if (named && (cut || moved)) {
        int pk = 0;

        if (gb_copy_meta_moved(in, out, to, nd, "key", &e) != 0 ||
            (pk = put_keys(in, out, w[1], rname, ridx, nrows, !moved,
                           &e)) != 0) {
            rc = pk == -2 ? 1 : gbcli_fail("window", &e);
            goto done;
        }
    } else if (gb_copy_meta_moved(in, out, to, nd, NULL, &e) != 0) {
        rc = gbcli_fail("window", &e);
        goto done;
    }

    /* squeezing moves every length-1 axis behind the others, axes
     * keeping their order otherwise. the binary does not care: a
     * length-1 axis contributes nothing to the linearization. an
     * empty axis (n = 0) is not length 1 and keeps its place, so the
     * header still declares the zero elements the binary holds. */
    nu = 0;
    if (squeeze) {
        int fell_back = 0;

        for (ax = 1; ax <= nd; ax++)
            if (oax[ax].n != 1) {
                if (gb_axis_set(out, ++nu, oax[ax], &e) != 0) {
                    rc = gbcli_fail("window", &e);
                    goto done;
                }
            }
        if (nu == 0) {  /* every axis is length 1; keep the first */
            if (gb_axis_set(out, ++nu, oax[1], &e) != 0) {
                rc = gbcli_fail("window", &e);
                goto done;
            }
            fell_back = 1;
        }
        for (ax = 1; ax <= nd; ax++)
            if (oax[ax].n == 1 && !(fell_back && ax == 1)) {
                if (gb_axis_set(out, ++nu, oax[ax], &e) != 0) {
                    rc = gbcli_fail("window", &e);
                    goto done;
                }
            }
    } else {
        for (ax = 1; ax <= nd; ax++)
            if (gb_axis_set(out, ax, oax[ax], &e) != 0) {
                rc = gbcli_fail("window", &e);
                goto done;
            }
    }

    ascii    = gb_format_get(in) == GB_ASCII_FLOAT;
    esize    = ascii ? sizeof(float) : gb_esize(in);
    can_seek = !ascii;                  /* ascii elements have no fixed width */
    tr       = malloc((size_t)nin[1] * esize);
    row      = malloc((size_t)w[1].n * esize);
    if (tr == NULL || row == NULL) {
        fprintf(stderr, "window: out of memory\n");
        rc = 1;
        goto done;
    }

    ntr = 1;
    for (ax = 2; ax <= nd; ax++) ntr *= nin[ax];

    for (t = 0; t < ntr; t++) {
        int64_t rest = t;
        int     keep = 1;
        ssize_t got;

        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % nin[ax]) - w[ax].f;

            rest /= nin[ax];
            if (idx < 0 || idx % w[ax].j != 0 || idx / w[ax].j >= w[ax].n)
                keep = 0;
        }

        /* an unselected row is skipped by a seek where the input can
         * seek (a file, whose binary was measured against the header
         * at open), and consumed by a read where it cannot (a pipe);
         * the first failed seek settles which. */
        if (!keep && can_seek) {
            gb_error es;

            gb_error_clear(&es);
            if (gb_seek(in, nin[1], GB_SEEK_CUR, &es) == 0) continue;
            can_seek = 0;
        }
        if (ascii)
            got = gb_read_floats(in, (float *)(void *)tr,
                                 (size_t)nin[1], &e);
        else
            got = gb_read_raw(in, tr, (size_t)nin[1] * esize, &e);
        if (got < 0) { rc = gbcli_fail("window", &e); goto done; }
        if ((size_t)got < (ascii ? (size_t)nin[1]
                                 : (size_t)nin[1] * esize)) {
            fprintf(stderr, "window: the input ended early\n");
            rc = 1;
            goto done;
        }
        if (!keep) continue;

        for (i = 0; i < w[1].n; i++) {
            size_t src = nrows > 0
                       ? (size_t)ridx[i]
                       : (size_t)w[1].f + (size_t)i * (size_t)w[1].j;

            memcpy(row + (size_t)i * esize, tr + src * esize, esize);
        }
        if (ascii)
            got = gb_write_floats(out, (const float *)(const void *)row,
                                  (size_t)w[1].n, &e);
        else
            got = gb_write_raw(out, row, (size_t)w[1].n * esize, &e);
        if (got < 0) { rc = gbcli_fail("window", &e); goto done; }
    }

done:
    free(tr);
    free(row);
    free(rbuf);
    free(rname);
    free(ridx);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("window", &e);
    gbcli_free(&a);
    return rc;
}
