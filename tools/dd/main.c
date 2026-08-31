/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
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

static const char *summary = "Convert between element types and forms.";

static void usage(void)
{
    gbcli_usage_head("dd", summary);
    fprintf(stderr,
            "usage: dd type=<t> form=<f> < in.rsf > out.rsf\n"
            "       dd data_format=<d> in.rsf out.rsf\n"
            "\n"
            "  type=<t>          float, complex, int, or uchar\n"
            "  form=<f>          native, ascii, or xdr\n"
            "  data_format=<d>   name the pair outright, e.g. xdr_float\n"
            "  --help            this text\n"
            "\n"
            "type and form default to the input's. Only float has an\n"
            "ascii and an xdr form; naming either for another type is an\n"
            "error rather than a silent no-op.\n"
            "\n"
            "Converting complex to a real type keeps the real part.\n"
            "Converting a real type to complex sets the imaginary part\n"
            "to zero. Narrowing to int truncates toward zero; narrowing\n"
            "to uchar also clamps to 0..255.\n");
}

/* every conversion goes through a complex pair, so that one code path
 * covers the whole matrix instead of one per ordered pair of types. */
static ssize_t read_block(gb_file *f, gb_complex *buf, size_t n, gb_error *err)
{
    gb_format fmt = gb_format_get(f);
    ssize_t   got;
    ssize_t   i;

    if (fmt == GB_NATIVE_COMPLEX) return gb_read_complex(f, buf, n, err);

    if (fmt == GB_NATIVE_INT) {
        int32_t tmp[CHUNK];

        got = gb_read_ints(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (float)tmp[i];
            buf[i].im = 0.0f;
        }
        return got;
    }
    if (fmt == GB_NATIVE_UCHAR) {
        uint8_t tmp[CHUNK];

        got = gb_read_uchars(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = (float)tmp[i];
            buf[i].im = 0.0f;
        }
        return got;
    }
    {
        float tmp[CHUNK];

        got = gb_read_floats(f, tmp, n, err);
        for (i = 0; i < got; i++) {
            buf[i].re = tmp[i];
            buf[i].im = 0.0f;
        }
        return got;
    }
}

static double clampd(double v, double lo, double hi)
{
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static ssize_t write_block(gb_file *f, const gb_complex *buf, size_t n,
                           gb_error *err)
{
    gb_format fmt = gb_format_get(f);
    size_t    i;

    if (fmt == GB_NATIVE_COMPLEX) return gb_write_complex(f, buf, n, err);

    if (fmt == GB_NATIVE_INT) {
        int32_t tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = (int32_t)buf[i].re;
        return gb_write_ints(f, tmp, n, err);
    }
    if (fmt == GB_NATIVE_UCHAR) {
        uint8_t tmp[CHUNK];

        for (i = 0; i < n; i++)
            tmp[i] = (uint8_t)clampd((double)buf[i].re, 0.0, 255.0);
        return gb_write_uchars(f, tmp, n, err);
    }
    {
        float tmp[CHUNK];

        for (i = 0; i < n; i++) tmp[i] = buf[i].re;
        return gb_write_floats(f, tmp, n, err);
    }
}

/* resolve type and form into one of the six data_format values. */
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
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("dd"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("dd", &e); goto done; }

    want = resolve(&a, gb_format_get(in), &e);
    if (want == GB_FORMAT_UNKNOWN) { rc = gbcli_fail("dd", &e); goto done; }

    dst = gbcli_output(&a, 1);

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

    for (;;) {
        gb_complex buf[CHUNK];
        ssize_t    got = read_block(in, buf, CHUNK, &e);

        if (got < 0)  { rc = gbcli_fail("dd", &e); goto done; }
        if (got == 0) break;
        if (write_block(out, buf, (size_t)got, &e) < 0) {
            rc = gbcli_fail("dd", &e);
            goto done;
        }
    }

done:
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("dd", &e);
    gbcli_free(&a);
    return rc;
}
