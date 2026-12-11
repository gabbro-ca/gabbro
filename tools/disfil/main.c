/* the disfil tool: Print element values with their indices.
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

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "tools.h"

#define CHUNK 4096

typedef struct {
    int64_t pos;
    int     per_line;
    int     col;
} writer;

static void begin_line(writer *w)
{
    if (w->col == 0) printf("%4lld: ", (long long)w->pos);
}

static void end_value(writer *w)
{
    w->pos++;
    if (++w->col == w->per_line) {
        fputc('\n', stdout);
        w->col = 0;
    }
}

/* a float is printed with the fewest digits that name it, laid out
 * positionally, never an exponent (ADR 0006 as amended 2026-09-03);
 * a column may stretch for a very small or very large value, which
 * is rare and was ruled worth it. an integer is an integer. */
static void put_float(writer *w, float v)
{
    char tok[GB_NUM_MAX];

    begin_line(w);
    if (gb_fmt_float(tok, sizeof tok, v) < 0) snprintf(tok, sizeof tok, "?");
    printf(" %12s", tok);        /* a stretched token still gets its space */
    end_value(w);
}

static void put_double(writer *w, double v)
{
    char tok[GB_NUM_MAX];

    begin_line(w);
    if (gb_fmt_double(tok, sizeof tok, v) < 0) snprintf(tok, sizeof tok, "?");
    printf(" %12s", tok);        /* a stretched token still gets its space */
    end_value(w);
}

static void put_int(writer *w, long long v)
{
    begin_line(w);
    printf("%13lld", v);
    end_value(w);
}

static void put_complex(writer *w, float re, float im)
{
    char r[GB_NUM_MAX], i[GB_NUM_MAX], pair[2 * GB_NUM_MAX + 4];

    begin_line(w);
    if (gb_fmt_float(r, sizeof r, re) < 0) snprintf(r, sizeof r, "?");
    if (gb_fmt_float(i, sizeof i, im) < 0) snprintf(i, sizeof i, "?");
    snprintf(pair, sizeof pair, "(%s,%s)", r, i);
    printf(" %20s", pair);
    end_value(w);
}

/* one element past the header's count, read only to see whether the
 * stream has one: 1, 0, or -1. */
static ssize_t read_one(gb_file *f, gb_format fmt, gb_error *err)
{
    gb_complex c;
    int32_t    k;
    int16_t    h;
    uint8_t    u;
    double     g;
    float      x;

    if (fmt == GB_NATIVE_COMPLEX) return gb_read_complex(f, &c, 1, err);
    if (fmt == GB_NATIVE_INT)     return gb_read_ints(f, &k, 1, err);
    if (fmt == GB_NATIVE_SHORT)   return gb_read_shorts(f, &h, 1, err);
    if (fmt == GB_NATIVE_UCHAR)   return gb_read_uchars(f, &u, 1, err);
    if (fmt == GB_NATIVE_DOUBLE)  return gb_read_doubles(f, &g, 1, err);
    return gb_read_floats(f, &x, 1, err);
}

int gb_tool_disfil(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *f;
    gb_format   fmt;
    writer      w;
    const char *out;
    int64_t     limit;
    int64_t     left;
    int         whole;
    int         ended = 0;
    int         rc    = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("disfil"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("disfil", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("disfil"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("disfil %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("disfil"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (gbcli_report_output(&a, 1, &out, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("disfil", &e);
    }
    f = gb_open_read(gbcli_input(&a, 0), &e);
    if (f == NULL) {
        gbcli_free(&a);
        return gbcli_fail("disfil", &e);
    }

    fmt         = gb_format_get(f);
    w.pos       = 0;
    w.col       = 0;
    w.per_line  = gbcli_int(&a, "number",
                            (fmt == GB_NATIVE_COMPLEX) ? 3 : 5);
    limit       = (int64_t)gbcli_int(&a, "count", 0);
    if (w.per_line < 1) {
        fprintf(stderr, "disfil: number=%d must be positive\n", w.per_line);
        gb_close(f, &e);
        gbcli_free(&a);
        return 1;
    }
    if (limit < 0) {
        fprintf(stderr, "disfil: count=%lld must not be negative; 0 means "
                "all\n", (long long)limit);
        gb_close(f, &e);
        gbcli_free(&a);
        return 1;
    }

    if (gbcli_report_begin(out, &e) != 0) {
        gb_close(f, &e);
        gbcli_free(&a);
        return gbcli_fail("disfil", &e);
    }

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream is found here, after what
     * arrived is printed, and refused; so is a long one, unless count=
     * ended the listing first. */
    left = gb_size(f);
    if (limit > 0 && limit < left) left = limit;
    whole = left == gb_size(f);
    while (left > 0) {
        size_t  want = left > CHUNK ? CHUNK : (size_t)left;
        ssize_t got;
        ssize_t i;

        if (fmt == GB_NATIVE_COMPLEX) {
            gb_complex buf[CHUNK];

            got = gb_read_complex(f, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) put_complex(&w, buf[i].re, buf[i].im);
        } else if (fmt == GB_NATIVE_INT) {
            int32_t buf[CHUNK];

            got = gb_read_ints(f, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) put_int(&w, (long long)buf[i]);
        } else if (fmt == GB_NATIVE_SHORT) {
            int16_t buf[CHUNK];

            got = gb_read_shorts(f, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) put_int(&w, (long long)buf[i]);
        } else if (fmt == GB_NATIVE_UCHAR) {
            uint8_t buf[CHUNK];

            got = gb_read_uchars(f, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) put_int(&w, (long long)buf[i]);
        } else if (fmt == GB_NATIVE_DOUBLE) {
            double buf[CHUNK];

            got = gb_read_doubles(f, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) put_double(&w, buf[i]);
        } else {
            float buf[CHUNK];

            got = gb_read_floats(f, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) put_float(&w, buf[i]);
        }
        if ((size_t)got < want) { ended = 1; break; }
        left -= got;
    }

    if (w.col != 0) fputc('\n', stdout);
    if (rc == 0 && ended) {
        fflush(stdout);
        fprintf(stderr, "disfil: the input ended early\n");
        rc = 1;
    } else if (rc == 0 && whole) {
        ssize_t more = read_one(f, fmt, &e);

        if (more < 0) {
            rc = gbcli_fail("disfil", &e);
        } else if (more > 0) {
            fflush(stdout);
            fprintf(stderr, "disfil: the input holds more than the header declares\n");
            rc = 1;
        }
    }

    gb_close(f, &e);
    gbcli_free(&a);
    return rc;
}
