/* the scale tool: Multiply by a constant, or normalize blockwise.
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
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK        65536
#define BLOCK_FLOATS ((int64_t)1 << 24)     /* the most a parallel run holds */

/* one block normalized by its own largest magnitude, or with l2 by
 * the square root of its sum of squares, summed in double, in place */
static void normalize_block(float *buf, int64_t n, int l2)
{
    double  top = 0.0;
    int64_t i;

    if (l2) {
        for (i = 0; i < n; i++) top += (double)buf[i] * (double)buf[i];
        top = sqrt(top);
    } else {
        for (i = 0; i < n; i++)
            if (fabs((double)buf[i]) > top) top = fabs((double)buf[i]);
    }
    if (top > 0.0)
        for (i = 0; i < n; i++)
            buf[i] = (float)((double)buf[i] / top);
}

/* the same for a block of a double input, in double */
static void normalize_block_d(double *buf, int64_t n, int l2)
{
    double  top = 0.0;
    int64_t i;

    if (l2) {
        for (i = 0; i < n; i++) top += buf[i] * buf[i];
        top = sqrt(top);
    } else {
        for (i = 0; i < n; i++)
            if (fabs(buf[i]) > top) top = fabs(buf[i]);
    }
    if (top > 0.0)
        for (i = 0; i < n; i++)
            buf[i] = buf[i] / top;
}

int gb_tool_scale(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *buf  = NULL;
    double   *dbuf = NULL;      /* a double input's samples */
    double    factor;
    const char *norm;
    int       axis, nd, ax, nthr, nblk, dbl, l2;
    int64_t   block, nblocks, t, i, left;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("scale"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("scale", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("scale"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("scale %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("scale"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    axis   = gbcli_int(&a, "axis", 0);
    factor = gbcli_float(&a, "dscale", gbcli_float(&a, "rscale", 1.0));
    if (gbcli_has(&a, "dscale") && gbcli_has(&a, "rscale")) {
        fprintf(stderr, "scale: dscale= and rscale= name one parameter; "
                "give one\n");
        gbcli_free(&a);
        return 1;
    }
    norm = gbcli_str(&a, "norm", "max");
    if (strcmp(norm, "max") != 0 && strcmp(norm, "l2") != 0) {
        fprintf(stderr, "scale: norm=%s is not max or l2\n", norm);
        gbcli_free(&a);
        return 1;
    }
    l2 = strcmp(norm, "l2") == 0;
    if (axis == 0 && gbcli_has(&a, "norm")) {
        fprintf(stderr, "scale: norm= says how to normalize, and with "
                "axis=0 there is no block to normalize; give axis= too\n");
        gbcli_free(&a);
        return 1;
    }
    if (axis != 0 &&
        (gbcli_has(&a, "dscale") || gbcli_has(&a, "rscale"))) {
        fprintf(stderr,
                "scale: a constant and a normalization together; "
                "pick one\n");
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("scale", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("scale", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    /* a double input is held and scaled in double; a float one is
     * held as float, as it always was */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nd = gb_ndim(in);
    if (axis < 0 || axis > nd) {
        fprintf(stderr, "scale: axis=%d outside the input's %d\n",
                axis, nd);
        rc = 1;
        goto done;
    }

    for (ax = 1; ax <= axis; ax++) {
        if (gb_axis_get(in, ax).n == 0) {
            fprintf(stderr, "scale: axis %d is empty, so there is no block to normalize\n", ax);
            rc = 1;
            goto done;
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("scale", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("scale"), &a, 1, &e) != 0) {
        rc = gbcli_fail("scale", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("scale", &e);
        goto done;
    }

    if (axis == 0) {
        /* one pass, a chunk at a time, the count the header's: a pipe
         * cannot be measured at open, so a short stream and a long one
         * are both found here. */
        if (dbl) dbuf = malloc(CHUNK * sizeof *dbuf);
        else     buf  = malloc(CHUNK * sizeof *buf);
        if (buf == NULL && dbuf == NULL) {
            fprintf(stderr, "scale: out of memory\n");
            rc = 1;
            goto done;
        }
        left = gb_size(in);
        while (left > 0) {
            size_t want = left > CHUNK ? CHUNK : (size_t)left;

            got = dbl ? gb_read_reals(in, dbuf, want, &e)
                      : gb_read_floats(in, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("scale", &e); goto done; }
            if ((size_t)got < want) {
                fprintf(stderr, "scale: the input ended early\n");
                rc = 1;
                goto done;
            }
            if (dbl)
                for (i = 0; i < got; i++) dbuf[i] = factor * dbuf[i];
            else
                for (i = 0; i < got; i++)
                    buf[i] = (float)(factor * (double)buf[i]);
            if ((dbl ? gb_write_reals(out, dbuf, (size_t)got, &e)
                     : gb_write_floats(out, buf, (size_t)got, &e)) < 0) {
                rc = gbcli_fail("scale", &e);
                goto done;
            }
            left -= got;
        }
        got = dbl ? gb_read_reals(in, dbuf, 1, &e)
                  : gb_read_floats(in, buf, 1, &e);
        if (got < 0) { rc = gbcli_fail("scale", &e); goto done; }
        if (got > 0) {
            fprintf(stderr, "scale: the input holds more than the header declares\n");
            rc = 1;
        }
        goto done;
    }

    /* a block is everything on axes 1..axis; each is normalized by
     * its own largest magnitude (norm=l2: its own euclidean norm),
     * found before any of it is written. */
    block = 1;
    for (ax = 1; ax <= axis; ax++) block *= gb_axis_get(in, ax).n;
    nblocks = gb_size(in) / block;

    /* a few blocks per thread at a time, each normalized on its own
     * in parallel, the run bounded so a large block (axis=2 on a
     * wide cube) never multiplies into the whole input. */
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    nblk = 4 * nthr;
    if (nblk > nblocks)              nblk = (int)nblocks;
    if (nblk > BLOCK_FLOATS / block) nblk = (int)(BLOCK_FLOATS / block);
    if (nblk < 1)                    nblk = 1;
    if ((uint64_t)block >
        SIZE_MAX / (dbl ? sizeof *dbuf : sizeof *buf) / (size_t)nblk) {
        fprintf(stderr, "scale: block too large\n");
        rc = 1;
        goto done;
    }
    if (dbl) dbuf = malloc((size_t)nblk * (size_t)block * sizeof *dbuf);
    else     buf  = malloc((size_t)nblk * (size_t)block * sizeof *buf);
    if (buf == NULL && dbuf == NULL) {
        fprintf(stderr, "scale: out of memory\n");
        rc = 1;
        goto done;
    }

    for (t = 0; t < nblocks; t += nblk) {
        const int nb = nblocks - t < nblk ? (int)(nblocks - t) : nblk;
        int       b;

        got = dbl ? gb_read_reals(in, dbuf, (size_t)nb * (size_t)block, &e)
                  : gb_read_floats(in, buf, (size_t)nb * (size_t)block, &e);
        if (got < 0) { rc = gbcli_fail("scale", &e); goto done; }
        if (got < (ssize_t)(nb * block)) {
            fprintf(stderr, "scale: the input ended early\n");
            rc = 1;
            goto done;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
        for (b = 0; b < nb; b++) {
            if (dbl) normalize_block_d(dbuf + (size_t)b * (size_t)block, block, l2);
            else     normalize_block(buf + (size_t)b * (size_t)block, block, l2);
        }
        if ((dbl ? gb_write_reals(out, dbuf, (size_t)nb * (size_t)block, &e)
                 : gb_write_floats(out, buf, (size_t)nb * (size_t)block,
                                   &e)) < 0) {
            rc = gbcli_fail("scale", &e);
            goto done;
        }
    }
    got = dbl ? gb_read_reals(in, dbuf, 1, &e) : gb_read_floats(in, buf, 1, &e);
    if (got < 0) { rc = gbcli_fail("scale", &e); goto done; }
    if (got > 0) {
        fprintf(stderr, "scale: the input holds more than the header declares\n");
        rc = 1;
        goto done;
    }

done:
    free(buf);
    free(dbuf);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("scale", &e);
    gbcli_free(&a);
    return rc;
}
