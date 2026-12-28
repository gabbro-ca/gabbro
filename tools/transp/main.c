/* the transp tool: Swap two axes of a hypercube.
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
#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define TARGET_READ ((int64_t)4 << 20)      /* [bytes] a read worth a seek */
#define GROUP       4                       /* slices gathered at a time   */

static int fail_msg(const char *msg)
{
    fprintf(stderr, "transp: %s\n", msg);
    return 1;
}

/* 1 for a row name key<k> (digits, no leading zero), else 0. */
static int row_key(const char *key)
{
    int k;

    return strncmp(key, "key", 3) == 0 && key[3] >= '1' && key[3] <= '9' &&
           gb_parse_int(key + 3, &k);
}

/* gb_copy_meta with the keys bound to an axis by number moved as to
 * says (issue #367), less the row names key1..keyN when drop is set
 * and the header has them: they name the rows of axis 1, which a swap
 * moves away (issue #155). the other keys keep their order. */
static int copy_meta(const gb_file *in, gb_file *out, int drop,
                     const int *to, int nto, gb_error *e)
{
    int k, named = 0;

    for (k = 0; drop && k < gb_key_count(in) && !named; k++)
        named = row_key(gb_key_at(in, k));
    if (!named) return gb_copy_meta_moved(in, out, to, nto, NULL, e);
    if (gb_copy_meta_moved(in, out, to, nto, "key", e) != 0) return -1;
    for (k = 0; k < gb_key_count(in); k++) {
        const char *key = gb_key_at(in, k);
        const char *val;

        if (strncmp(key, "key", 3) != 0 || row_key(key)) continue;
        if (gb_get_string(in, key, &val) &&
            gb_put_carried(out, key, val, in, key, e) != 0)
            return -1;
    }
    return 0;
}

#define PIECES(W)                                                         \
    for (c = 0; c < ncol; c++) {                                          \
        const unsigned char *s = src + (size_t)c * sstep;                 \
        unsigned char       *d = dst + (size_t)c * (W);                   \
                                                                          \
        for (j = 0; j < g; j++)                                           \
            memcpy(d + (size_t)j * dstep, s + (size_t)j * (W), (W));      \
    }

/* 1 for a piece that a group of rows moves as one load and one store. */
static int fixed_width(size_t w)
{
    return w == 1 || w == 2 || w == 4 || w == 8 || w == 16;
}

/* g rows of ncol pieces of w bytes each, out of a tile: piece c of
 * row j goes from src + c * sstep + j * w to dst + j * dstep + c * w.
 * one row is the loop this tool always had, a memcpy per piece. in a
 * group the g pieces of one c lie together in the tile, so one pass
 * over it serves g rows, where a row gathered alone meets a new line
 * of the cache at every piece, and the widths of fixed_width() move
 * as a load and a store each. */
static void gather(unsigned char *dst, size_t dstep,
                   const unsigned char *src, size_t sstep,
                   int64_t g, int64_t ncol, size_t w)
{
    int64_t c, j;

    if (g == 1) {
        for (c = 0; c < ncol; c++)
            memcpy(dst + (size_t)c * w, src + (size_t)c * sstep, w);
        return;
    }
    switch (w) {
    case 1:  PIECES(1)  break;
    case 2:  PIECES(2)  break;
    case 4:  PIECES(4)  break;
    case 8:  PIECES(8)  break;
    case 16: PIECES(16) break;
    default: PIECES(w)  break;
    }
}

/* the swap of axes a < b, seen from the memory: an element sits at
 * r + run * (ia + na * (im + mid * (ib + nb * io))) on the way in
 * and at r + run * (ib + nb * (im + mid * (ia + na * io))) on the
 * way out, with run the axes below a (contiguous, moved whole), mid
 * the axes between, and outer the axes above b. the work is a tile
 * of k consecutive ia by kb consecutive ib: for every (ib, im) of
 * the tile one read of k * run elements, then for every (ia, im)
 * one write of kb * run. with k = na and kb = nb the reads are the
 * input in sequence and the writes the output in sequence, and any
 * stream will do. past the budget the tile shrinks: kb = nb keeps
 * the output in order and needs a seekable input; when the reads
 * that leaves would be short (a small run under a large upper axis)
 * and the output can seek too, k grows to make each read worth its
 * seek and kb shrinks to fit, so both sides move in pieces of about
 * TARGET_READ. a write is one (ia, im) of the tile, in that order;
 * where a piece (run elements) has one of the widths of fixed_width()
 * and the budget has room past the tile, the writes of up to GROUP
 * consecutive ia are gathered in one pass and then written, the same
 * writes in the same order. a group is at most a quarter of the ia
 * of the tile, so what the tool holds grows by no more than a quarter
 * of the tile, and never past the budget. */
int gb_tool_transp(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *buf = NULL;
    unsigned char *slc = NULL;
    gb_axis        oax[GB_MAX_DIM + 1];
    int64_t        n[GB_MAX_DIM + 1];
    int            to[GB_MAX_DIM];
    int            plane, pa, pb, nd, ax, ascii, fits, oseek;
    size_t         esize;
    int64_t        run, na, mid, nb, outer, unit, budget, k, kb;
    int64_t        io, ia, ib, im, a0, b0, g, m, i, j;
    size_t         w;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("transp"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("transp", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("transp"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("transp %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("transp"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    plane = gbcli_int(&a, "plane", 12);
    pa    = plane / 10;
    pb    = plane % 10;
    if (pa < 1 || pa > GB_MAX_DIM || pb < 1 || pb > GB_MAX_DIM ||
        pa == pb || plane > 99) {
        fprintf(stderr, "transp: plane=%d is not two distinct axes\n",
                plane);
        gbcli_free(&a);
        return 1;
    }
    if (pa > pb) { ax = pa; pa = pb; pb = ax; }
    budget = gbcli_mem_budget(&a, "transp");
    if (budget < 0) { gbcli_free(&a); return 1; }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("transp", &e); goto done; }

    nd = gb_ndim(in);
    if (pb > nd) nd = pb;

    for (ax = 1; ax <= nd; ax++) {
        if (ax <= gb_ndim(in)) {
            oax[ax] = gb_axis_get(in, ax);
        } else {
            oax[ax].n     = 1;
            oax[ax].d     = 1.0;
            oax[ax].o     = 0.0;
            oax[ax].label = NULL;
            oax[ax].unit  = NULL;
        }
        n[ax]      = oax[ax].n;
        to[ax - 1] = ax;
    }
    to[pa - 1] = pb;
    to[pb - 1] = pa;

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    if (gb_size(in) <= 0 || esize == 0) {
        rc = fail_msg("the input holds nothing to move");
        goto done;
    }

    run = mid = outer = 1;
    for (ax = 1;      ax < pa;  ax++) run   *= n[ax];
    for (ax = pa + 1; ax < pb;  ax++) mid   *= n[ax];
    for (ax = pb + 1; ax <= nd; ax++) outer *= n[ax];
    na   = n[pa];
    nb   = n[pb];
    unit = run * mid * (int64_t)esize;          /* bytes per (ia, ib) */
    fits = na <= budget / (nb * unit);
    if (!fits) {
        if (ascii) {
            rc = fail_msg("the ascii input does not fit mem= and cannot "
                          "be read out of order; dd it to native first");
            goto done;
        }
        if (gb_binary_bytes(in) < 0) {
            rc = fail_msg("the input does not fit mem= and a pipe cannot "
                          "be read out of order; name a file");
            goto done;
        }
    }

    {
        gb_axis tax = oax[pa];

        oax[pa] = oax[pb];
        oax[pb] = tax;
    }
    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("transp", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("transp"), &a, 1, &e) != 0) {
        rc = gbcli_fail("transp", &e);
        goto done;
    }
    if (copy_meta(in, out, pa == 1, to, nd, &e) != 0) {
        rc = gbcli_fail("transp", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++)
        if (gb_axis_set(out, ax, oax[ax], &e) != 0) {
            rc = gbcli_fail("transp", &e);
            goto done;
        }

    /* the tile. */
    if (fits) {
        k  = na;
        kb = nb;
    } else {
        k  = budget / (nb * unit) - 1;
        kb = nb;
        if (k < 1) k = 1;
        oseek = 0;
        if (k * run * (int64_t)esize < TARGET_READ) {
            oseek = gb_seek(out, 0, GB_SEEK_SET, &e) == 0;
            if (!oseek) gb_error_clear(&e);
        }
        if (oseek) {
            k = TARGET_READ / (run * (int64_t)esize);
            if (k > na) k = na;
            if (k < 1)  k = 1;
            kb = (budget - k * run * (int64_t)esize) / (k * unit);
            if (kb < 1) {
                kb = 1;
                k  = budget / unit - 1;
                if (k > na) k = na;
                if (k < 1)  k = 1;
            }
            if (kb > nb) kb = nb;
        }
    }
    /* the writes gathered at a time: those of g consecutive ia, every
     * im of each, when the pieces are of a fixed width, g is no more
     * than a quarter of the ia of the tile, and the budget holds the
     * tile and g * mid rows; one write, as it always was, otherwise. */
    w = (size_t)run * esize;
    g = 1;
    if (fixed_width(w)) {
        const int64_t room = budget - k * kb * unit;

        g = k / 4 < GROUP ? k / 4 : GROUP;
        if (g > room / (kb * unit)) g = room / (kb * unit);
        if (g < 2) g = 1;
    }
    m   = g > 1 ? mid : 1;
    buf = malloc((size_t)(k * kb * unit));
    slc = malloc((size_t)(g * m * kb) * w);
    if (buf == NULL || slc == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    for (io = 0; io < outer; io++) {
        for (b0 = 0; b0 < nb; b0 += kb) {
            const int64_t kbb = nb - b0 < kb ? nb - b0 : kb;

            for (a0 = 0; a0 < na; a0 += k) {
                const int64_t kk  = na - a0 < k ? na - a0 : k;
                const int64_t cnt = kk * run;

                /* the tile in: k * run elements for every (ib, im),
                 * laid out ((ib - b0) * mid + im) * kk + ia - a0)
                 * runs deep. */
                for (ib = b0; ib < b0 + kbb; ib++) {
                    for (im = 0; im < mid; im++) {
                        unsigned char *dst = buf +
                            (size_t)(((ib - b0) * mid + im) * cnt) * esize;

                        if (!fits) {
                            const int64_t at = run * (a0 + na *
                                (im + mid * (ib + nb * io)));

                            if (gb_seek(in, at, GB_SEEK_SET, &e) != 0) {
                                rc = gbcli_fail("transp", &e);
                                goto done;
                            }
                        }
                        if (ascii)
                            got = gb_read_floats(in, (float *)(void *)dst,
                                                 (size_t)cnt, &e);
                        else
                            got = gb_read_raw(in, dst, (size_t)cnt * esize, &e);
                        if (got < 0) { rc = gbcli_fail("transp", &e); goto done; }
                        if ((ascii && got < (ssize_t)cnt) ||
                            (!ascii && (size_t)got < (size_t)cnt * esize)) {
                            rc = fail_msg("the input ended early");
                            goto done;
                        }
                    }
                }

                /* the tile out: for every (ia, im) the runs over ib,
                 * at their place when the tile is not the whole
                 * upper axis. row j * m + i of slc is (ia + j, im + i),
                 * the piece of ib at ((ib - b0) * mid + im + i) * kk +
                 * ia + j - a0 pieces into the tile. */
                for (ia = a0; ia < a0 + kk; ia += g) {
                    const int64_t gg = a0 + kk - ia < g ? a0 + kk - ia : g;

                    for (im = 0; im < mid; im += m) {
                        for (i = 0; i < m; i++)
                            gather(slc + (size_t)(i * kbb) * w,
                                   (size_t)(m * kbb) * w,
                                   buf + (size_t)((im + i) * kk + ia - a0) * w,
                                   (size_t)(mid * kk) * w, gg, kbb, w);
                        for (j = 0; j < gg; j++) {
                            for (i = 0; i < m; i++) {
                                const unsigned char *row = slc +
                                    (size_t)((j * m + i) * kbb) * w;

                                if (kb < nb) {
                                    const int64_t at = run * (b0 + nb *
                                        (im + i + mid * (ia + j + na * io)));

                                    if (gb_seek(out, at, GB_SEEK_SET, &e) != 0) {
                                        rc = gbcli_fail("transp", &e);
                                        goto done;
                                    }
                                }
                                if (ascii)
                                    got = gb_write_floats(out,
                                        (const float *)(const void *)row,
                                        (size_t)(kbb * run), &e);
                                else
                                    got = gb_write_raw(out, row,
                                        (size_t)(kbb * run) * esize, &e);
                                if (got < 0) {
                                    rc = gbcli_fail("transp", &e);
                                    goto done;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

done:
    free(buf);
    free(slc);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("transp", &e);
    gbcli_free(&a);
    return rc;
}
