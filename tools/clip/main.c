/* the clip tool: Clip amplitudes to a symmetric or one-sided range.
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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536     /* samples held at a time */

int gb_tool_clip(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *buf  = NULL;
    double   *dbuf = NULL;      /* a double input's samples */
    double    clip, lower, upper;
    float     lo, hi;
    int       have_clip, have_lo, have_hi, dbl;
    int64_t   total, left, i;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("clip"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("clip", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("clip"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("clip %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("clip"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_clip = gbcli_has(&a, "clip");
    have_lo   = gbcli_has(&a, "lower");
    have_hi   = gbcli_has(&a, "upper");
    if (have_clip && (have_lo || have_hi)) {
        fprintf(stderr,
                "clip: clip= and lower=/upper= are two grammars; use one\n");
        rc = 1;
        goto done;
    }
    if (!have_clip && !have_lo && !have_hi) {
        fprintf(stderr, "clip: no clip=, lower=, or upper= says where "
                "to clip\n");
        rc = 1;
        goto done;
    }
    if (have_clip) {
        clip = gbcli_float(&a, "clip", 0.0);
        if (clip < 0.0) {
            fprintf(stderr, "clip: clip= must not be negative; "
                    "lower=/upper= take a signed range\n");
            rc = 1;
            goto done;
        }
        lower = -clip;
        upper =  clip;
        have_lo = have_hi = 1;
    } else {
        lower = gbcli_float(&a, "lower", 0.0);
        upper = gbcli_float(&a, "upper", 0.0);
        if (have_lo && have_hi && lower > upper) {
            fprintf(stderr, "clip: lower= is above upper=, an empty "
                    "range\n");
            rc = 1;
            goto done;
        }
    }
    lo = (float)lower;
    hi = (float)upper;

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("clip", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("clip", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "clip: the input holds nothing to clip\n");
        rc = 1;
        goto done;
    }
    if (dbl) dbuf = malloc(CHUNK * sizeof *dbuf);
    else     buf  = malloc(CHUNK * sizeof *buf);
    if (buf == NULL && dbuf == NULL) {
        fprintf(stderr, "clip: out of memory\n");
        rc = 1;
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("clip", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("clip"), &a, 1, &e) != 0) {
        rc = gbcli_fail("clip", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("clip", &e);
        goto done;
    }

    /* one pass, a chunk at a time, the count the header's: a pipe
     * cannot be measured at open, so a short stream is found here,
     * after the output exists, and the refusal discards it. */
    left = total;
    while (left > 0) {
        size_t want = left > CHUNK ? CHUNK : (size_t)left;

        got = dbl ? gb_read_reals(in, dbuf, want, &e)
                  : gb_read_floats(in, buf, want, &e);
        if (got < 0) { rc = gbcli_fail("clip", &e); goto done; }
        if ((size_t)got < want) {
            fprintf(stderr, "clip: the input ended early\n");
            rc = 1;
            goto done;
        }
        /* a double input is clipped at the bounds as given, a float
         * one at the bounds narrowed to float, as it always was. */
        if (dbl)
            for (i = 0; i < got; i++) {
                if (have_lo && dbuf[i] < lower) dbuf[i] = lower;
                if (have_hi && dbuf[i] > upper) dbuf[i] = upper;
            }
        else
            for (i = 0; i < got; i++) {
                if (have_lo && buf[i] < lo) buf[i] = lo;
                if (have_hi && buf[i] > hi) buf[i] = hi;
            }
        if ((dbl ? gb_write_reals(out, dbuf, (size_t)got, &e)
                 : gb_write_floats(out, buf, (size_t)got, &e)) < 0) {
            rc = gbcli_fail("clip", &e);
            goto done;
        }
        left -= got;
    }

done:
    free(buf);
    free(dbuf);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("clip", &e);
    gbcli_free(&a);
    return rc;
}
