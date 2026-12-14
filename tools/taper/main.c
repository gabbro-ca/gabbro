/* the taper tool: Taper the ends of chosen axes with a raised cosine or a ramp.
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
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

enum { TYPE_HANN, TYPE_LINEAR };

static int parse_type(const char *s)
{
    if (strcmp(s, "hann")   == 0) return TYPE_HANN;
    if (strcmp(s, "linear") == 0) return TYPE_LINEAR;
    return -1;
}

/* the weight i samples in from an end, 0-based, for a taper of L. */
static double weight(int type, int i, int L)
{
    double u = (double)(i + 1) / (double)(L + 1);

    if (type == TYPE_LINEAR) return u;
    return sin(M_PI * u / 2.0) * sin(M_PI * u / 2.0);
}

/* sample k times w, in place, held as float (f) or as double (d), the
 * other NULL: a float sample takes the product narrowed, as each axis
 * of the float path has always stored it. */
static void mul(float *f, double *d, int64_t k, double w)
{
    if (d != NULL) d[k] = d[k] * w;
    else           f[k] = (float)((double)f[k] * w);
}

int gb_tool_taper(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *w    = NULL;
    int       len[GB_MAX_DIM + 1];
    int       n[GB_MAX_DIM + 1];
    int       nd, ax, type, beg, end, maxlen, dbl;
    int64_t   total;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("taper"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("taper", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("taper"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("taper %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("taper"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    type = parse_type(gbcli_str(&a, "type", "hann"));
    if (type < 0) {
        fprintf(stderr, "taper: type=%s is not hann or linear\n",
                gbcli_str(&a, "type", "hann"));
        rc = 1;
        goto done;
    }
    beg = gbcli_bool(&a, "beg", 1);
    end = gbcli_bool(&a, "end", 1);
    if (!beg && !end) {
        fprintf(stderr, "taper: beg=n end=n tapers nothing\n");
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("taper", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("taper", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    /* a double input is held and tapered in double; a float one is
     * held as float and narrowed after each axis, as it always was */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];

        snprintf(key, sizeof key, "len%d", ax);
        if (gbcli_has(&a, key)) {
            fprintf(stderr,
                    "taper: axis %d outside the input's %d\n", ax, nd);
            rc = 1;
            goto done;
        }
    }

    maxlen = 0;
    for (ax = 1; ax <= nd; ax++) {
        char key[16];

        snprintf(key, sizeof key, "len%d", ax);
        n[ax]   = gb_axis_get(in, ax).n;
        len[ax] = gbcli_int(&a, key, 0);
        if (len[ax] < 0) {
            fprintf(stderr, "taper: %s=%d must not be negative\n",
                    key, len[ax]);
            rc = 1;
            goto done;
        }
        if (len[ax] > n[ax]) {
            fprintf(stderr, "taper: %s=%d reaches past the axis, which "
                    "holds %d samples\n", key, len[ax], n[ax]);
            rc = 1;
            goto done;
        }
        if (len[ax] > maxlen) maxlen = len[ax];
    }
    if (maxlen == 0) {
        fprintf(stderr, "taper: no len= names an axis to taper\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total >
        SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        fprintf(stderr, "taper: the input holds nothing to taper\n");
        rc = 1;
        goto done;
    }
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    w = malloc((size_t)maxlen * sizeof *w);
    if ((data == NULL && ddat == NULL) || w == NULL) {
        fprintf(stderr, "taper: out of memory\n");
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("taper", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "taper: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (ax = 1; ax <= nd; ax++) {
        int64_t stride, nlines, line;
        int     L = len[ax];
        int     i, l;

        if (L == 0) continue;

        for (l = 0; l < L; l++) w[l] = weight(type, l, L);

        stride = 1;
        for (l = 1; l < ax; l++) stride *= n[l];
        nlines = total / n[ax];

        /* line k starts at the k-th position of the axes around axis
         * ax: the slow part jumps a whole block, the fast part steps
         * inside it. */
        for (line = 0; line < nlines; line++) {
            int64_t base = (line / stride) * stride * n[ax]
                         + (line % stride);

            for (i = 0; i < L; i++) {
                int64_t lo = base + (int64_t)i * stride;
                int64_t hi = base + (int64_t)(n[ax] - 1 - i) * stride;

                if (beg) mul(data, ddat, lo, w[i]);
                if (end) mul(data, ddat, hi, w[i]);
            }
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("taper", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("taper"), &a, 1, &e) != 0) {
        rc = gbcli_fail("taper", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("taper", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, ddat, (size_t)total, &e)
             : gb_write_floats(out, data, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("taper", &e);
        goto done;
    }

done:
    free(data);
    free(ddat);
    free(w);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("taper", &e);
    gbcli_free(&a);
    return rc;
}
