/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>

#include "gb/file.h"
#include "gbcli.h"
#include "tools.h"

#define CHUNK 4096

static const char *summary = "Print element values with their indices.";

static void usage(void)
{
    gbcli_usage_head("disfil", summary);
    fprintf(stderr,
            "usage: disfil [file]\n"
            "       disfil < file\n"
            "\n"
            "  number=<n>    values per line (default 5, or 3 for complex)\n"
            "  count=<n>     stop after n elements\n"
            "  --help        this text\n"
            "\n"
            "Values are printed in storage order, axis 1 varying fastest,\n"
            "each line prefixed with the index of its first element.\n");
}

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

static void put_scalar(writer *w, double v)
{
    begin_line(w);
    printf("%13g", v);
    end_value(w);
}

static void put_complex(writer *w, double re, double im)
{
    char pair[64];

    begin_line(w);
    snprintf(pair, sizeof pair, "(%g,%g)", re, im);
    printf("%21s", pair);
    end_value(w);
}

int gb_tool_disfil(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *f;
    gb_format fmt;
    writer    w;
    int64_t   limit;
    int       rc = 0;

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
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("disfil"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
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
    if (w.per_line < 1) w.per_line = 1;
    limit = (int64_t)gbcli_int(&a, "count", 0);

    for (;;) {
        ssize_t got;
        ssize_t i;

        if (fmt == GB_NATIVE_COMPLEX) {
            gb_complex buf[CHUNK];

            got = gb_read_complex(f, buf, CHUNK, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) {
                if (limit > 0 && w.pos >= limit) break;
                put_complex(&w, (double)buf[i].re, (double)buf[i].im);
            }
        } else if (fmt == GB_NATIVE_INT) {
            int32_t buf[CHUNK];

            got = gb_read_ints(f, buf, CHUNK, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) {
                if (limit > 0 && w.pos >= limit) break;
                put_scalar(&w, (double)buf[i]);
            }
        } else if (fmt == GB_NATIVE_UCHAR) {
            uint8_t buf[CHUNK];

            got = gb_read_uchars(f, buf, CHUNK, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) {
                if (limit > 0 && w.pos >= limit) break;
                put_scalar(&w, (double)buf[i]);
            }
        } else {
            float buf[CHUNK];

            got = gb_read_floats(f, buf, CHUNK, &e);
            if (got < 0) { rc = gbcli_fail("disfil", &e); break; }
            for (i = 0; i < got; i++) {
                if (limit > 0 && w.pos >= limit) break;
                put_scalar(&w, (double)buf[i]);
            }
        }
        if (got == 0 || (limit > 0 && w.pos >= limit)) break;
    }

    if (w.col != 0) fputc('\n', stdout);

    gb_close(f, &e);
    gbcli_free(&a);
    return rc;
}
