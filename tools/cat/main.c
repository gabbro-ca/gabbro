/* the cat tool: Concatenate files along an axis.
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
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* t in seconds, rounded to the nanosecond */
static double nano(double t)
{
    return floor(t * 1e9 + 0.5) / 1e9;
}

/* along the joined axis, inputs that bind epoch<axis> must follow on:
 * the output keeps the first's epoch and origin and counts every later
 * sample from them, so each input must begin where the one before ends,
 * to half a sample (docs/specs/rsf-v1.md: the time of sample j is the
 * epoch plus o plus j d). 0, or 1 after the refusal; an input without
 * the key, or with one not of the form, is said once and the check
 * stops there (issue #503). */
static int follows_on(gb_file **in, int nin, int axis)
{
    char        key[32], b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];
    char        b4[GB_NUM_MAX];
    const char *ep0 = NULL, *epi = NULL;
    long long   s0 = 0, si = 0;
    long        n0 = 0, ni = 0;
    double      end = 0.0;      /* [s] where the inputs so far end, from the first's epoch */
    int         i;

    snprintf(key, sizeof key, "epoch%d", axis);
    for (i = 0; i < nin; i++) {
        gb_axis ai  = gb_axis_get(in[i], axis);
        int     na  = axis <= gb_ndim(in[i]) ? ai.n : 1;
        int     has = gb_get_string(in[i], key, &epi) && epi != NULL;
        double  start, gap;

        if (i == 0) {
            if (!has) {
                for (i = 1; i < nin; i++)
                    if (gb_get_string(in[i], key, &epi) && epi != NULL) {
                        fprintf(stderr, "cat: input %d has %s and the first "
                                "none, so whether the inputs follow on in "
                                "time is not checked\n", i + 1, key);
                        break;
                    }
                return 0;
            }
            if (gb_parse_epoch(epi, &s0, &n0) != 0) {
                fprintf(stderr, "cat: the first input's %s=%s is not an "
                        "instant of the form YYYY-MM-DDTHH:MM:SS[.f]Z, so "
                        "whether the inputs follow on in time is not "
                        "checked\n", key, epi);
                return 0;
            }
            ep0 = epi;
            end = nano(ai.o + na * ai.d);
            continue;
        }
        if (!has) {
            fprintf(stderr, "cat: input %d has no %s, so whether it starts "
                    "where input %d ends is not checked\n", i + 1, key, i);
            return 0;
        }
        if (gb_parse_epoch(epi, &si, &ni) != 0) {
            fprintf(stderr, "cat: input %d's %s=%s is not an instant of the "
                    "form YYYY-MM-DDTHH:MM:SS[.f]Z, so whether it starts "
                    "where input %d ends is not checked\n", i + 1, key, epi,
                    i);
            return 0;
        }
        /* nanoseconds are the epoch's own resolution: the times are
         * said to it, so 0.01 s is not 0.010000000000000009 s */
        start = nano((double)(si - s0) + (double)(ni - n0) * 1e-9 + ai.o);
        gap   = nano(start - end);
        if (gap > 0.5 * ai.d || gap < -0.5 * ai.d) {
            fprintf(stderr, "cat: input %d starts %s s %s input %d ends: "
                    "counted from the first's %s=%s, the inputs before it "
                    "end at %s s and it starts at %s s (its %s=%s, o%d=%s), "
                    "so joined along axis %d every sample from it on would "
                    "be at the wrong time; window or pad the inputs so that "
                    "each starts where the one before ends\n", i + 1,
                    num(b1, gap > 0 ? gap : -gap),
                    gap > 0 ? "after" : "before", i, key, ep0, num(b2, end),
                    num(b3, start), key, epi, axis, num(b4, ai.o), axis);
            return 1;
        }
        end = nano(start + na * ai.d);
    }
    return 0;
}

/* keys that name what the traces of a record are, or of the record a
 * table was made from: inputs that bind one must bind the same value,
 * since the output keeps the first's (issue #503). mseed_ids names the
 * traces of axis 2, so it is held only on a join along another axis;
 * the record_ keys of a table are held on any join. 0, or 1 after the
 * refusal; a key some inputs lack is said once. */
static int same_names(gb_file **in, int nin, int axis)
{
    static const char *keys[] = { "mseed_ids", "record_mseed_ids",
                                  "record_epoch1" };
    char        i0[256], ii[256];
    const char *v0, *vi;
    int         k, i, at;

    for (k = 0; k < (int)(sizeof keys / sizeof keys[0]); k++) {
        int said = 0;

        if (k == 0 && axis == 2) continue;
        if (!gb_get_string(in[0], keys[k], &v0)) v0 = NULL;
        for (i = 1; i < nin; i++) {
            if (!gb_get_string(in[i], keys[k], &vi)) vi = NULL;
            if ((v0 == NULL) != (vi == NULL)) {
                if (!said)
                    fprintf(stderr, "cat: input %d %s %s and the first %s, "
                            "so whether they name the same %s is not "
                            "checked\n", i + 1, vi ? "has" : "has no",
                            keys[k], v0 ? "has" : "none",
                            k == 2 ? "record" : "traces");
                said = 1;
                continue;
            }
            if (v0 == NULL) continue;
            if (k == 2) {
                if (!gb_same_epoch(v0, vi)) {
                    fprintf(stderr, "cat: input %d has record_epoch1=%s and "
                            "the first %s, so its times are counted from "
                            "another instant and joined they would be "
                            "wrong\n", i + 1, vi, v0);
                    return 1;
                }
                continue;
            }
            at = gb_ids_differ(v0, vi, i0, ii, sizeof i0);
            if (at >= 0) {
                fprintf(stderr, "cat: input %d names trace %d %s in its %s "
                        "and the first names it %s, so joined the output, "
                        "which keeps the first's, would give its samples "
                        "the wrong names; put the traces of every input in "
                        "one order first\n", i + 1, at, ii[0] ? ii : "none",
                        keys[k], i0[0] ? i0 : "none");
                return 1;
            }
        }
    }
    return 0;
}

/* on a join along axis 2 the output's traces are every input's in
 * input order, so mseed_ids, which names them, is the inputs' lists
 * joined. an input without the key, or whose list names another
 * number of traces than its n2, leaves the output without one, said
 * once: the first's alone would name only the first input's traces,
 * and a wrong name is worse than none. the joined list (the caller
 * frees it), or NULL with *drop 1 when the key is left behind and 0
 * when no input has one; *drop -1 when memory ran out. */
/* input i's mseed_ids, or NULL when it has none */
static const char *ids_of(gb_file *f)
{
    const char *v;

    return gb_get_string(f, "mseed_ids", &v) ? v : NULL;
}

static char *joined_ids(gb_file **in, int nin, int *drop)
{
    size_t      len = 0;
    char       *ids, *at;
    int         i, has = 0;

    *drop = 0;
    for (i = 0; i < nin; i++) has += ids_of(in[i]) != NULL;
    if (has == 0) return NULL;
    for (i = 0; i < nin; i++) {
        const char *v     = ids_of(in[i]);
        int         n2    = gb_ndim(in[i]) >= 2 ? gb_axis_get(in[i], 2).n : 1;
        int         names = 0;

        if (v != NULL && v[0] != '\0') {
            const char *c;

            names = 1;
            for (c = v; *c; c++) names += *c == ',';
        }
        if (v == NULL || names != n2) {
            if (v == NULL)
                fprintf(stderr, "cat: input %d has no mseed_ids, so the "
                        "output, whose traces are every input's, names none "
                        "of them; give it its mseed_ids with put\n", i + 1);
            else
                fprintf(stderr, "cat: input %d names %d traces in its "
                        "mseed_ids and has n2=%d, so the output, whose "
                        "traces are every input's, names none of them; "
                        "give it its mseed_ids with put\n", i + 1, names, n2);
            *drop = 1;
            return NULL;
        }
        len += strlen(v) + 1;
    }
    ids = malloc(len);
    if (ids == NULL) {
        fprintf(stderr, "cat: out of memory\n");
        *drop = -1;
        return NULL;
    }
    at = ids;
    for (i = 0; i < nin; i++) {
        const char *v = ids_of(in[i]);
        size_t      l = strlen(v);

        memcpy(at, v, l);
        at += l;
        *at++ = i + 1 < nin ? ',' : '\0';
    }
    return ids;
}

int gb_tool_cat(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file      **in  = NULL;
    gb_file       *out = NULL;
    unsigned char *buf = NULL;
    int            nin = 0;
    int            i, ax, axis, nd;
    int            n[GB_MAX_DIM + 1];
    int            ascii;
    size_t         esize;
    int64_t        inner, outer, t, nsum;
    int            o_in = 0, o_ax = 0, o_cnt = 0, d_in = 0;
    double         o_val = 0.0, d_val = 0.0;
    char           b1[GB_NUM_MAX], b2[GB_NUM_MAX];
    char          *ids = NULL;
    int            drop = 0;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("cat"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("cat", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("cat"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("cat %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("cat"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    gbcli_stdin_unread(&a, "cat");
    nin = gbcli_ninput(&a);
    if (nin < 1) {
        fprintf(stderr, "cat: nothing to concatenate\n");
        gbcli_free(&a);
        return 1;
    }
    /* every input is open at once, as many as the command names: the
     * open-file limit (ulimit -n) is the only bound */
    in = calloc((size_t)nin, sizeof *in);
    if (in == NULL) {
        fprintf(stderr, "cat: out of memory\n");
        nin = 0;
        rc  = 1;
        goto done;
    }
    for (i = 0; i < nin; i++) {
        in[i] = gb_open_read(gbcli_input(&a, i), &e);
        if (in[i] == NULL) { rc = gbcli_fail("cat", &e); goto done; }
    }

    /* the frame covers every input's axes, or an input with more of
     * them than the first would have its extra elements silently
     * never read; a missing higher axis counts as length one. */
    nd = gb_ndim(in[0]);
    for (i = 1; i < nin; i++)
        if (gb_ndim(in[i]) > nd) nd = gb_ndim(in[i]);
    axis = gbcli_int(&a, "axis", nd + 1);
    if (axis < 1 || axis > GB_MAX_DIM) {
        fprintf(stderr, "cat: axis=%d outside 1..%d\n", axis, GB_MAX_DIM);
        rc = 1;
        goto done;
    }
    if (axis > nd) nd = axis;

    for (ax = 1; ax <= nd; ax++)
        n[ax] = ax <= gb_ndim(in[0]) ? gb_axis_get(in[0], ax).n : 1;

    /* every input must agree everywhere but on the concatenated axis,
     * checked before the output exists. on an axis both inputs have,
     * a sampling d that differs (through gb_snap, where the axis holds
     * more than one sample) is refused, and an origin o that differs
     * is joined and said once; on the joined axis a d that differs is
     * said once (issue #152). */
    nsum = 0;
    for (i = 0; i < nin; i++) {
        int o_diff = 0;

        if (gb_format_get(in[i]) != gb_format_get(in[0])) {
            fprintf(stderr,
                    "cat: input %d has a different data format; "
                    "run dd first\n", i + 1);
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            int     na   = ax <= gb_ndim(in[i]) ? gb_axis_get(in[i], ax).n : 1;
            int     both = ax <= gb_ndim(in[i]) && ax <= gb_ndim(in[0]);
            gb_axis ai   = gb_axis_get(in[i], ax);
            gb_axis a0   = gb_axis_get(in[0], ax);
            int     dd   = both && ai.n > 1 && a0.n > 1 &&
                           gb_snap(ai.d) != gb_snap(a0.d);

            if (ax == axis) {
                nsum += na;
                if (dd && d_in == 0) { d_in = i + 1; d_val = ai.d; }
                continue;
            }
            if (na != n[ax]) {
                fprintf(stderr,
                        "cat: input %d has n%d=%d, the first has %d; every "
                        "axis but the joined one must agree, so a trace one "
                        "input lacks goes in as a trace of zeros (window "
                        "either side of its place, a zero trace from math, "
                        "cat along axis %d), as cat's manual says\n",
                        i + 1, ax, na, n[ax], ax);
                rc = 1;
                goto done;
            }
            if (dd) {
                fprintf(stderr,
                        "cat: input %d has d%d=%s, the first has d%d=%s\n",
                        i + 1, ax, num(b1, ai.d), ax, num(b2, a0.d));
                rc = 1;
                goto done;
            }
            if (both && gb_snap(ai.o) != gb_snap(a0.o)) {
                if (o_in == 0) { o_in = i + 1; o_ax = ax; o_val = ai.o; }
                o_diff = 1;
            }
        }
        o_cnt += o_diff;
    }
    if (nsum > INT_MAX) {
        fprintf(stderr, "cat: axis %d would hold %lld samples, past the "
                "int limit\n", axis, (long long)nsum);
        rc = 1;
        goto done;
    }
    if (o_in > 0) {
        char more[64] = "";

        if (o_cnt > 1)
            snprintf(more, sizeof more, " (%d inputs differ from it)", o_cnt);
        fprintf(stderr, "cat: input %d has o%d=%s, the first has o%d=%s; "
                "the output keeps the first's origins%s\n", o_in, o_ax,
                num(b1, o_val), o_ax, num(b2, gb_axis_get(in[0], o_ax).o),
                more);
    }
    if (d_in > 0)
        fprintf(stderr, "cat: input %d has d%d=%s on the joined axis, the "
                "first has d%d=%s; the output keeps the first's\n", d_in,
                axis, num(b1, d_val), axis,
                num(b2, gb_axis_get(in[0], axis).d));

    if (follows_on(in, nin, axis) != 0 || same_names(in, nin, axis) != 0) {
        rc = 1;
        goto done;
    }
    if (axis == 2) {
        ids = joined_ids(in, nin, &drop);
        if (drop < 0) { rc = 1; goto done; }
    }

    out = gbcli_open_output(&a, -1, &e);
    if (out == NULL) { rc = gbcli_fail("cat", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("cat"), &a, gbcli_ninput(&a), &e) != 0) {
        rc = gbcli_fail("cat", &e);
        goto done;
    }
    if (drop ? gb_format_set(out, gb_format_get(in[0]), &e) != 0 ||
               gb_copy_meta_skip(in[0], out, "mseed_ids", &e) != 0
             : gb_copy_meta(in[0], out, &e) != 0) {
        rc = gbcli_fail("cat", &e);
        goto done;
    }
    if (ids != NULL && gb_put_string(out, "mseed_ids", ids, &e) != 0) {
        rc = gbcli_fail("cat", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++) {
        gb_axis oax;

        if (ax <= gb_ndim(in[0])) {
            oax = gb_axis_get(in[0], ax);
        } else {
            oax.n     = 1;
            oax.d     = 1.0;
            oax.o     = 0.0;
            oax.label = NULL;
            oax.unit  = NULL;
        }
        if (ax == axis) oax.n = (int)nsum;
        if (gb_axis_set(out, ax, oax, &e) != 0) {
            rc = gbcli_fail("cat", &e);
            goto done;
        }
    }

    /* one block is everything below the concatenated axis times that
     * input's own length along it; blocks rotate through the inputs
     * once per position of the axes above. */
    ascii = gb_format_get(in[0]) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in[0]);
    inner = 1;
    for (ax = 1; ax < axis; ax++) inner *= n[ax];
    outer = 1;
    for (ax = axis + 1; ax <= nd; ax++) outer *= n[ax];

    for (t = 0; t < outer; t++) {
        for (i = 0; i < nin; i++) {
            int     na = axis <= gb_ndim(in[i])
                         ? gb_axis_get(in[i], axis).n : 1;
            int64_t left = inner * na;

            while (left > 0) {
                size_t  want = left > 65536 ? 65536 : (size_t)left;
                ssize_t got;

                if (buf == NULL) {
                    buf = malloc(65536 * esize);
                    if (buf == NULL) {
                        fprintf(stderr, "cat: out of memory\n");
                        rc = 1;
                        goto done;
                    }
                }
                if (ascii)
                    got = gb_read_floats(in[i], (float *)(void *)buf,
                                         want, &e);
                else
                    got = gb_read_raw(in[i], buf, want * esize, &e);
                if (got < 0) { rc = gbcli_fail("cat", &e); goto done; }
                if (got == 0) {
                    fprintf(stderr, "cat: input %d ended early\n", i + 1);
                    rc = 1;
                    goto done;
                }
                if (ascii)
                    got = gb_write_floats(out, (const float *)(const void *)buf,
                                          (size_t)got, &e);
                else
                    got = gb_write_raw(out, buf, (size_t)got, &e);
                if (got < 0) { rc = gbcli_fail("cat", &e); goto done; }
                left -= ascii ? got : got / (ssize_t)esize;
            }
        }
    }

done:
    free(buf);
    free(ids);
    for (i = 0; i < nin; i++) if (in[i] != NULL) gb_close(in[i], &e);
    free(in);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("cat", &e);
    gbcli_free(&a);
    return rc;
}
