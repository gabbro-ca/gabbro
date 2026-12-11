/* the dd tool: Convert between element types and forms.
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
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 4096

/* every conversion goes through a pair of doubles, so that one code
 * path covers the whole matrix instead of one per ordered pair of
 * types, and every element type the format holds passes it exactly. */
typedef struct {
    double re;
    double im;
} pair;

static ssize_t read_block(gb_file *f, pair *buf, size_t n, gb_error *err)
{
    gb_format fmt = gb_format_get(f);
    ssize_t   got;
    ssize_t   i;

    if (fmt == GB_NATIVE_COMPLEX) {
        gb_complex tmp[CHUNK];

        got = gb_read_complex(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (double)tmp[i].re;
            buf[i].im = (double)tmp[i].im;
        }
        return got;
    }
    if (fmt == GB_NATIVE_DOUBLE) {
        double tmp[CHUNK];

        got = gb_read_doubles(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = tmp[i];
            buf[i].im = 0.0;
        }
        return got;
    }
    if (fmt == GB_NATIVE_INT) {
        int32_t tmp[CHUNK];

        got = gb_read_ints(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (double)tmp[i];
            buf[i].im = 0.0;
        }
        return got;
    }
    if (fmt == GB_NATIVE_SHORT) {
        int16_t tmp[CHUNK];

        got = gb_read_shorts(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (double)tmp[i];
            buf[i].im = 0.0;
        }
        return got;
    }
    if (fmt == GB_NATIVE_UCHAR) {
        uint8_t tmp[CHUNK];

        got = gb_read_uchars(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (double)tmp[i];
            buf[i].im = 0.0;
        }
        return got;
    }
    {
        float tmp[CHUNK];

        got = gb_read_floats(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (double)tmp[i];
            buf[i].im = 0.0;
        }
        return got;
    }
}

static ssize_t write_block(gb_file *f, const pair *buf, size_t n,
                           gb_error *err)
{
    gb_format fmt = gb_format_get(f);
    size_t    i;

    if (fmt == GB_NATIVE_COMPLEX) {
        gb_complex tmp[CHUNK];

        for (i = 0; i < n; i++) {
            tmp[i].re = (float)buf[i].re;
            tmp[i].im = (float)buf[i].im;
        }
        return gb_write_complex(f, tmp, n, err);
    }
    if (fmt == GB_NATIVE_DOUBLE) {
        double tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = buf[i].re;
        return gb_write_doubles(f, tmp, n, err);
    }
    if (fmt == GB_NATIVE_INT) {
        int32_t tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = gb_sat_int32(buf[i].re);
        return gb_write_ints(f, tmp, n, err);
    }
    if (fmt == GB_NATIVE_SHORT) {
        int16_t tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = gb_sat_int16(buf[i].re);
        return gb_write_shorts(f, tmp, n, err);
    }
    if (fmt == GB_NATIVE_UCHAR) {
        uint8_t tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = gb_sat_uchar(buf[i].re);
        return gb_write_uchars(f, tmp, n, err);
    }
    {
        float tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = (float)buf[i].re;
        return gb_write_floats(f, tmp, n, err);
    }
}

/* resolve type and form into one of the eight data_format values. */
static gb_format resolve(const gb_args *a, gb_format src, gb_error *err)
{
    const char *df   = gbcli_str(a, "data_format", NULL);
    const char *type = gbcli_str(a, "type", NULL);
    const char *form = gbcli_str(a, "form", NULL);
    const char *src_type;
    const char *src_form;
    gb_format   out;

    if (df != NULL) {
        out = gb_format_parse(df);
        if (out == GB_FORMAT_UNKNOWN) {
            gb_error_set(err, GB_E_USAGE, "no data_format named '%s'", df);
            return GB_FORMAT_UNKNOWN;
        }
        return out;
    }

    switch (src) {
    case GB_NATIVE_COMPLEX: src_type = "complex"; src_form = "native"; break;
    case GB_NATIVE_INT:     src_type = "int";     src_form = "native"; break;
    case GB_NATIVE_UCHAR:   src_type = "uchar";   src_form = "native"; break;
    case GB_NATIVE_DOUBLE:  src_type = "double";  src_form = "native"; break;
    case GB_NATIVE_SHORT:   src_type = "short";   src_form = "native"; break;
    case GB_ASCII_FLOAT:    src_type = "float";   src_form = "ascii";  break;
    case GB_XDR_FLOAT:      src_type = "float";   src_form = "xdr";    break;
    default:                src_type = "float";   src_form = "native"; break;
    }
    if (type == NULL) type = src_type;
    if (form == NULL) form = src_form;

    if (strcmp(form, "native") == 0) {
        if (strcmp(type, "float")   == 0) return GB_NATIVE_FLOAT;
        if (strcmp(type, "complex") == 0) return GB_NATIVE_COMPLEX;
        if (strcmp(type, "int")     == 0) return GB_NATIVE_INT;
        if (strcmp(type, "uchar")   == 0) return GB_NATIVE_UCHAR;
        if (strcmp(type, "double")  == 0) return GB_NATIVE_DOUBLE;
        if (strcmp(type, "short")   == 0) return GB_NATIVE_SHORT;
        gb_error_set(err, GB_E_USAGE, "no type named '%s'", type);
        return GB_FORMAT_UNKNOWN;
    }
    if (strcmp(form, "ascii") == 0 || strcmp(form, "xdr") == 0) {
        if (strcmp(type, "float") != 0) {
            gb_error_set(err, GB_E_UNSUPPORTED,
                         "form=%s exists for type=float only, not '%s'",
                         form, type);
            return GB_FORMAT_UNKNOWN;
        }
        return (strcmp(form, "ascii") == 0) ? GB_ASCII_FLOAT : GB_XDR_FLOAT;
    }
    gb_error_set(err, GB_E_USAGE, "no form named '%s'", form);
    return GB_FORMAT_UNKNOWN;
}

int gb_tool_dd(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    const char *dst;
    gb_format   want;
    int64_t     left;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("dd"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("dd", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("dd"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("dd %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("dd"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("dd", &e); goto done; }

    want = resolve(&a, gb_format_get(in), &e);
    if (want == GB_FORMAT_UNKNOWN) { rc = gbcli_fail("dd", &e); goto done; }

    if (gbcli_output(&a, 1, &dst, &e) != 0) { rc = gbcli_fail("dd", &e); goto done; }

    out = gb_open_write(dst, &e);
    if (out == NULL) { rc = gbcli_fail("dd", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("dd"), &a, 1, &e) != 0) {
        rc = gbcli_fail("dd", &e);
        goto done;
    }

    if (gb_format_set(out, want, &e) != 0 ||
        gb_copy_meta_except_format(in, out, &e) != 0) {
        rc = gbcli_fail("dd", &e);
        goto done;
    }

    /* complex to a real type keeps the real part, as the manual says;
     * the reader is told once that the other part is gone, since a
     * tool that refused the complex file may have sent them here
     * (issue #260). */
    if (gb_format_get(in) == GB_NATIVE_COMPLEX && want != GB_NATIVE_COMPLEX)
        fprintf(stderr, "dd: complex data written as %s keeps the real part "
                "only; the imaginary part is dropped\n", gb_format_name(want));

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream and a long one are both
     * found here, and neither is copied under the declared shape. */
    left = gb_size(in);
    while (left > 0) {
        pair       buf[CHUNK];
        size_t     want_n = left > CHUNK ? CHUNK : (size_t)left;
        ssize_t    got    = read_block(in, buf, want_n, &e);

        if (got < 0) { rc = gbcli_fail("dd", &e); goto done; }
        if ((size_t)got < want_n) {
            fprintf(stderr, "dd: the input ended early\n");
            rc = 1;
            goto done;
        }
        if (write_block(out, buf, (size_t)got, &e) < 0) {
            rc = gbcli_fail("dd", &e);
            goto done;
        }
        left -= got;
    }
    {
        pair       probe[CHUNK];
        ssize_t    got = read_block(in, probe, 1, &e);

        if (got < 0) { rc = gbcli_fail("dd", &e); goto done; }
        if (got > 0) {
            fprintf(stderr, "dd: the input holds more than the header declares\n");
            rc = 1;
            goto done;
        }
    }

done:
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("dd", &e);
    gbcli_free(&a);
    return rc;
}
