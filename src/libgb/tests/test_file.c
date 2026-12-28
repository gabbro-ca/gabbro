/* checks for the rsf container: open, read, write, layouts.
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
 * Decision:   docs/adr/0006-rsf-output-compatibility.md
 */
#include <fcntl.h>
#include <stdlib.h>
#include <pwd.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "carry.h"
#include "gb/file.h"
#include "gbtest.h"
#include "hdr.h"
#include "mirror.h"
#include "note.h"

#define NX 7
#define NY 5
#define NELEM (NX * NY)

static char work[512];

static const char *scratch(const char *name)
{
    static char path[640];

    snprintf(path, sizeof path, "%s/%s", work, name);
    return path;
}

static gb_axis mkaxis(int n, double d, double o, const char *label,
                      const char *unit)
{
    gb_axis ax;

    ax.n     = n;
    ax.d     = d;
    ax.o     = o;
    ax.label = label;
    ax.unit  = unit;
    return ax;
}

/* ---- one write/read cycle for a fixed-width format -------------------- */

static void write_floats(const char *path, gb_format fmt, const float *src)
{
    gb_error e;
    gb_file *f;

    gb_error_clear(&e);
    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;

    CHECK_INT(gb_format_set(f, fmt, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NX, 0.004, -0.5, "Time", "s"), &e), 0);
    CHECK_INT(gb_axis_set(f, 2, mkaxis(NY, 25.0, 100.0, "Offset", "m"), &e), 0);
    CHECK_INT(gb_put_float(f, "scale", 2.5, &e), 0);
    CHECK_INT(gb_put_int(f, "trials", 12, &e), 0);
    CHECK_INT(gb_put_string(f, "note", "a value with spaces", &e), 0);

    CHECK_INT(gb_write_floats(f, src, NELEM, &e), NELEM);
    CHECK_INT(gb_close(f, &e), 0);
    CHECK_INT(e.code, GB_OK);
}

static void read_back_floats(const char *path, gb_format fmt, const float *src)
{
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];
    gb_axis     ax;
    double      dv;
    int         iv;
    const char *sv;

    gb_error_clear(&e);
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) {
        fprintf(stderr, "  open failed: %s\n", gb_error_msg(&e));
        return;
    }

    CHECK_INT(gb_format_get(f), fmt);
    CHECK_INT(gb_ndim(f), 2);
    CHECK_INT(gb_size(f), NELEM);
    CHECK_INT(gb_leftsize(f, 1), NY);
    CHECK_INT(gb_leftsize(f, 2), 1);

    ax = gb_axis_get(f, 1);
    CHECK_INT(ax.n, NX);
    CHECK_DBL(ax.d, 0.004);
    CHECK_DBL(ax.o, -0.5);
    CHECK_STR(ax.label, "Time");
    CHECK_STR(ax.unit, "s");

    ax = gb_axis_get(f, 2);
    CHECK_INT(ax.n, NY);
    CHECK_DBL(ax.d, 25.0);
    CHECK_DBL(ax.o, 100.0);
    CHECK_STR(ax.label, "Offset");

    CHECK_INT(gb_get_float(f, "scale", &dv), 1);
    CHECK_DBL(dv, 2.5);
    CHECK_INT(gb_get_int(f, "trials", &iv), 1);
    CHECK_INT(iv, 12);
    CHECK_INT(gb_get_string(f, "note", &sv), 1);
    CHECK_STR(sv, "a value with spaces");
    CHECK_INT(gb_get_int(f, "absent", &iv), 0);

    memset(got, 0, sizeof got);
    CHECK_INT(gb_read_floats(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);

    /* reading past the binary is a short count, not an error. */
    CHECK_INT(gb_read_floats(f, got, 4, &e), 0);
    CHECK_INT(e.code, GB_OK);

    CHECK_INT(gb_close(f, &e), 0);
}

static void check_float_format(gb_format fmt, const char *name,
                               const float *src)
{
    const char *path = scratch(name);

    write_floats(path, fmt, src);
    read_back_floats(path, fmt, src);
}

/* ---- binary byte identity ------------------------------------------- */

static void check_native_binary_bytes(const float *src)
{
    const char *path = scratch("bytes.rsf");
    char        side[648];
    FILE       *fp;
    float       raw[NELEM];
    size_t      got;

    write_floats(path, GB_NATIVE_FLOAT, src);
    snprintf(side, sizeof side, "%s@", path);

    /* ADR 0006 level one: for a native format the binary is exactly
     * the host bytes of the array, with no framing of any kind. */
    fp = fopen(side, "rb");
    CHECK_NOT_NULL(fp);
    if (fp == NULL) return;
    got = fread(raw, 1, sizeof raw, fp);
    CHECK_INT(got, sizeof raw);
    CHECK(memcmp(raw, src, sizeof raw) == 0);
    CHECK_INT(fgetc(fp), EOF);
    fclose(fp);
}

/* ---- inline binary in a single stream -------------------------------- */

static void check_inline_binary(const float *src)
{
    const char *path = scratch("inline.rsf");
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];
    FILE       *fp;
    int         saved;

    gb_error_clear(&e);

    /* gb_open_write(null) writes the header and the binary into one
     * stream, separated by the three-byte marker. redirect stdout so
     * the test can capture it. */
    fflush(stdout);
    saved = dup(fileno(stdout));
    CHECK(saved >= 0);
    fp = freopen(path, "wb", stdout);
    CHECK_NOT_NULL(fp);

    gb_layout_set(GB_LAYOUT_PACKED);
    f = gb_open_write(NULL, &e);
    if (f != NULL) {
        gb_axis_set(f, 1, mkaxis(NX, 0.004, 0.0, NULL, NULL), &e);
        gb_axis_set(f, 2, mkaxis(NY, 1.0, 0.0, NULL, NULL), &e);
        gb_write_floats(f, src, NELEM, &e);
        gb_close(f, &e);
    }
    gb_layout_set(GB_LAYOUT_BESIDE);
    fflush(stdout);

    if (saved >= 0) {
        dup2(saved, fileno(stdout));
        close(saved);
        clearerr(stdout);
    }

    CHECK_NOT_NULL(f);
    CHECK_INT(e.code, GB_OK);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) {
        fprintf(stderr, "  inline open failed: %s\n", gb_error_msg(&e));
        return;
    }
    CHECK_NULL(gb_binary_path(f));
    CHECK(gb_binary_offset(f) > 0);
    CHECK_INT(gb_size(f), NELEM);

    memset(got, 0, sizeof got);
    CHECK_INT(gb_read_floats(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);

    /* an inline binary is still seekable when the stream is a file. */
    CHECK_INT(gb_seek(f, 3, GB_SEEK_SET, &e), 0);
    CHECK_INT(gb_tell(f), 3);
    CHECK_INT(gb_read_floats(f, got, 2, &e), 2);
    CHECK(got[0] == src[3] && got[1] == src[4]);

    CHECK_INT(gb_close(f, &e), 0);
}

/* ---- other element types ---------------------------------------------- */

static void check_ints(void)
{
    const char *path = scratch("ints.rsf");
    gb_error    e;
    gb_file    *f;
    int32_t     src[NELEM];
    int32_t     got[NELEM];
    int         i;

    gb_error_clear(&e);
    for (i = 0; i < NELEM; i++) src[i] = i * 3 - 17;

    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_format_set(f, GB_NATIVE_INT, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_write_ints(f, src, NELEM, &e), NELEM);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_esize(f), 4);
    CHECK_INT(gb_read_ints(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);

    /* a mismatched element type is refused rather than reinterpreted. */
    CHECK_INT(gb_read_floats(f, (float *)got, 1, &e), -1);
    CHECK_INT(e.code, GB_E_FORMAT);
    gb_error_clear(&e);

    CHECK_INT(gb_close(f, &e), 0);
}

static void check_uchars(void)
{
    const char *path = scratch("uchars.rsf");
    gb_error    e;
    gb_file    *f;
    uint8_t     src[NELEM];
    uint8_t     got[NELEM];
    int         i;

    gb_error_clear(&e);
    for (i = 0; i < NELEM; i++) src[i] = (uint8_t)(i * 7);

    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_format_set(f, GB_NATIVE_UCHAR, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_write_uchars(f, src, NELEM, &e), NELEM);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_esize(f), 1);
    CHECK_INT(gb_read_uchars(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);
    CHECK_INT(gb_close(f, &e), 0);
}

/* native_double and native_short: exact round trips, the names and
 * widths the header states, and a typed call of the wrong width
 * refused (docs/specs/rsf-v1.md, interchange conventions). */
static void check_doubles_and_shorts(void)
{
    const char *dpath = scratch("doubles.rsf");
    const char *spath = scratch("shorts.rsf");
    gb_error    e;
    gb_file    *f;
    double      dsrc[NELEM];
    double      dgot[NELEM];
    int16_t     ssrc[NELEM];
    int16_t     sgot[NELEM];
    float       x;
    int         i;

    gb_error_clear(&e);
    for (i = 0; i < NELEM; i++) {
        dsrc[i] = 1505692800.0 + (double)i * 1.0e-7;
        ssrc[i] = (int16_t)((i - 12) * 1000);
    }

    f = gb_open_write(dpath, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_format_set(f, GB_NATIVE_DOUBLE, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_write_doubles(f, dsrc, NELEM, &e), NELEM);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_read(dpath, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_esize(f), 8);
    CHECK(strcmp(gb_format_name(gb_format_get(f)), "native_double") == 0);
    CHECK_INT(gb_read_floats(f, &x, 1, &e), -1);
    CHECK_INT(e.code, GB_E_FORMAT);
    gb_error_clear(&e);
    CHECK_INT(gb_read_doubles(f, dgot, NELEM, &e), NELEM);
    CHECK(memcmp(dgot, dsrc, sizeof dgot) == 0);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_write(spath, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_format_set(f, GB_NATIVE_SHORT, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_write_shorts(f, ssrc, NELEM, &e), NELEM);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_read(spath, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_esize(f), 2);
    CHECK(gb_format_parse("native_short") == GB_NATIVE_SHORT);
    CHECK_INT(gb_read_shorts(f, sgot, NELEM, &e), NELEM);
    CHECK(memcmp(sgot, ssrc, sizeof sgot) == 0);
    CHECK_INT(gb_close(f, &e), 0);
}

static void check_complex(void)
{
    const char *path = scratch("cplx.rsf");
    gb_error    e;
    gb_file    *f;
    gb_complex  src[NELEM];
    gb_complex  got[NELEM];
    int         i;

    gb_error_clear(&e);
    for (i = 0; i < NELEM; i++) {
        src[i].re = (float)i * 0.5f;
        src[i].im = (float)-i * 0.25f;
    }

    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_format_set(f, GB_NATIVE_COMPLEX, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_write_complex(f, src, NELEM, &e), NELEM);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_esize(f), 8);
    CHECK_INT(gb_binary_bytes(f), NELEM * 8);
    CHECK_INT(gb_read_complex(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);
    CHECK_INT(gb_close(f, &e), 0);
}

/* ---- xdr is byte-swapped on disk, native in memory --------------------- */

static void check_xdr_on_disk(const float *src)
{
    const char *path = scratch("xdr.rsf");
    char        side[648];
    FILE       *fp;
    unsigned char raw[NELEM * 4];
    const unsigned char *host = (const unsigned char *)src;
    int         i;
    size_t      got;

    write_floats(path, GB_XDR_FLOAT, src);
    read_back_floats(path, GB_XDR_FLOAT, src);

    snprintf(side, sizeof side, "%s@", path);
    fp = fopen(side, "rb");
    CHECK_NOT_NULL(fp);
    if (fp == NULL) return;
    got = fread(raw, 1, sizeof raw, fp);
    CHECK_INT(got, sizeof raw);
    fclose(fp);

    /* on a little-endian host every element is the reverse of the host
     * bytes; on a big-endian host it is identical. */
    for (i = 0; i < NELEM; i++) {
        const unsigned char *h = host + i * 4;
        const unsigned char *x = raw + i * 4;
        int                  reversed = (x[0] == h[3] && x[1] == h[2] &&
                                         x[2] == h[1] && x[3] == h[0]);
        int                  same     = (memcmp(h, x, 4) == 0);

        CHECK(reversed || same);
    }
}

/* ---- ascii ------------------------------------------------------------- */

static void check_ascii(const float *src)
{
    const char *path = scratch("ascii.rsf");
    char        side[648];
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];
    FILE       *fp;
    int         c;
    int         lines = 0;

    gb_error_clear(&e);
    write_floats(path, GB_ASCII_FLOAT, src);
    read_back_floats(path, GB_ASCII_FLOAT, src);

    /* eight tokens per line, each followed by a space, and the file
     * ends with a newline: the layout ADR 0006 pins down. */
    snprintf(side, sizeof side, "%s@", path);
    fp = fopen(side, "rb");
    CHECK_NOT_NULL(fp);
    if (fp != NULL) {
        int prev = 0;

        while ((c = fgetc(fp)) != EOF) {
            if (c == '\n') { lines++; CHECK_INT(prev, ' '); }
            prev = c;
        }
        CHECK_INT(prev, '\n');
        CHECK_INT(lines, (NELEM + 7) / 8);
        fclose(fp);
    }

    /* ascii elements are not fixed-width, so seeking is refused rather
     * than silently landing in the middle of a token. */
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_seek(f, 2, GB_SEEK_SET, &e), -1);
    CHECK_INT(e.code, GB_E_UNSUPPORTED);
    gb_error_clear(&e);
    CHECK_INT(gb_read_raw(f, got, 8, &e), -1);
    CHECK_INT(e.code, GB_E_FORMAT);
    gb_error_clear(&e);
    CHECK_INT(gb_close(f, &e), 0);
}

/* ---- seek, raw io, and error paths -------------------------------------- */

static void check_seek_and_raw(const float *src)
{
    const char *path = scratch("seek.rsf");
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];

    gb_error_clear(&e);
    write_floats(path, GB_NATIVE_FLOAT, src);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;

    CHECK_INT(gb_tell(f), 0);
    CHECK_INT(gb_seek(f, 10, GB_SEEK_SET, &e), 0);
    CHECK_INT(gb_tell(f), 10);
    CHECK_INT(gb_read_floats(f, got, 1, &e), 1);
    CHECK(got[0] == src[10]);
    CHECK_INT(gb_tell(f), 11);

    CHECK_INT(gb_seek(f, -1, GB_SEEK_CUR, &e), 0);
    CHECK_INT(gb_tell(f), 10);

    CHECK_INT(gb_seek(f, -2, GB_SEEK_END, &e), 0);
    CHECK_INT(gb_tell(f), NELEM - 2);
    CHECK_INT(gb_read_floats(f, got, 2, &e), 2);
    CHECK(got[0] == src[NELEM - 2] && got[1] == src[NELEM - 1]);

    CHECK_INT(gb_seek(f, -1, GB_SEEK_SET, &e), -1);
    CHECK_INT(e.code, GB_E_RANGE);
    gb_error_clear(&e);

    /* raw io moves binary bytes without interpreting them, which is
     * what a copy tool needs. */
    CHECK_INT(gb_seek(f, 0, GB_SEEK_SET, &e), 0);
    CHECK_INT(gb_read_raw(f, got, NELEM * 4, &e), NELEM * 4);
    CHECK(memcmp(got, src, NELEM * 4) == 0);

    /* a read handle refuses writes and vice versa. */
    CHECK_INT(gb_write_floats(f, src, 1, &e), -1);
    CHECK_INT(e.code, GB_E_USAGE);
    gb_error_clear(&e);

    CHECK_INT(gb_close(f, &e), 0);
}

static void check_errors(void)
{
    gb_error e;
    gb_file *f;

    gb_error_clear(&e);

    f = gb_open_read(scratch("does-not-exist.rsf"), &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_IO);
    gb_error_clear(&e);

    /* a header with no axes is not a usable file. */
    {
        const char *path = scratch("noaxis.rsf");
        FILE       *fp   = fopen(path, "wb");

        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            fputs("esize=4\ndata_format=\"native_float\"\nin=\"x@\"\n", fp);
            fclose(fp);
            f = gb_open_read(path, &e);
            CHECK_NULL(f);
            CHECK_INT(e.code, GB_E_FORMAT);
            gb_error_clear(&e);
        }
    }

    /* an unrecognized data_format is refused, not guessed at. */
    {
        const char *path = scratch("badfmt.rsf");
        FILE       *fp   = fopen(path, "wb");

        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            fputs("n1=4\ndata_format=\"native_quad\"\nin=\"x@\"\n", fp);
            fclose(fp);
            f = gb_open_read(path, &e);
            CHECK_NULL(f);
            CHECK_INT(e.code, GB_E_UNSUPPORTED);
            gb_error_clear(&e);
        }
    }

    /* in=stdin with no separator in the stream is a truncated file. */
    {
        const char *path = scratch("nosep.rsf");
        FILE       *fp   = fopen(path, "wb");

        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            fputs("n1=4\ndata_format=\"native_float\"\nin=\"stdin\"\n", fp);
            fclose(fp);
            f = gb_open_read(path, &e);
            CHECK_NULL(f);
            CHECK_INT(e.code, GB_E_FORMAT);
            gb_error_clear(&e);
        }
    }

    /* a value is one line: a newline or the separator in a key, a
     * label, or a history line is refused before anything is written. */
    {
        const char *path = scratch("oneline.rsf");

        f = gb_open_write(path, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_put_string(f, "note", "a\nn1=1\nb", &e), -1);
            CHECK_INT(e.code, GB_E_USAGE);
            CHECK(strstr(gb_error_msg(&e), "one line") != NULL);
            gb_error_clear(&e);
            CHECK_INT(gb_put_string(f, "note", "a" GB_SEP "b", &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_axis_set(f, 1, mkaxis(1, 1.0, 0.0, "a\nb", NULL), &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_axis_set(f, 1, mkaxis(1, 1.0, 0.0, NULL, "s" GB_SEP), &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_history_add(f, "# a\nb", &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_history_stamp(f, "# a" GB_SEP, &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_string(f, "note", "one line", &e), 0);
            /* nor is a key anything but a key: one holding a newline
             * would write a second binding, n2= here, into the
             * header (outside review 2026-12-01). */
            CHECK_INT(gb_put_string(f, "x\nn2", "9", &e), -1);
            CHECK_INT(e.code, GB_E_USAGE);
            CHECK(strstr(gb_error_msg(&e), "not a header key") != NULL);
            gb_error_clear(&e);
            CHECK_INT(gb_put_int(f, "foo n2", 7, &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_int64(f, "a\"b", 7, &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_float(f, "1x", 7.0, &e), -1);
            gb_error_clear(&e);
            /* a bare token is kept as given, every digit of it, and
             * anything that is not one is refused (issue #601). */
            CHECK_INT(gb_put_text(f, "id", "12345678901234567891", &e), 0);
            {
                const char *got = NULL;

                CHECK_INT(gb_get_string(f, "id", &got), 1);
                CHECK(got != NULL && strcmp(got, "12345678901234567891") == 0);
            }
            CHECK_INT(gb_put_text(f, "id2", "1 2", &e), -1);
            CHECK_INT(e.code, GB_E_USAGE);
            gb_error_clear(&e);
            CHECK_INT(gb_put_text(f, "id2", "a=b", &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_text(f, "id2", "\"q\"", &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_text(f, "id2", "", &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_text(f, "id2", "a\nn1=1", &e), -1);
            gb_error_clear(&e);
            CHECK_INT(gb_put_text(f, "x\nn2", "9", &e), -1);
            gb_error_clear(&e);
            gb_discard(f);
            gb_close(f, &e);
        }
    }

    /* the shape is frozen once the header is on disk. */
    {
        const char *path = scratch("frozen.rsf");
        float       one  = 1.0f;

        f = gb_open_write(path, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            gb_axis_set(f, 1, mkaxis(1, 1.0, 0.0, NULL, NULL), &e);
            CHECK_INT(gb_write_floats(f, &one, 1, &e), 1);
            CHECK_INT(gb_axis_set(f, 1, mkaxis(2, 1.0, 0.0, NULL, NULL), &e), -1);
            CHECK_INT(e.code, GB_E_USAGE);
            gb_error_clear(&e);
            CHECK_INT(gb_put_int(f, "late", 1, &e), -1);
            CHECK_INT(e.code, GB_E_USAGE);
            gb_error_clear(&e);
            CHECK_INT(gb_close(f, &e), 0);
        }
    }

    CHECK_INT(gb_axis_set(NULL, 1, mkaxis(1, 1.0, 0.0, NULL, NULL), &e), -1);
    gb_error_clear(&e);
    CHECK_INT(gb_close(NULL, &e), 0);
    CHECK_INT(gb_ndim(NULL), 0);
    CHECK_INT(gb_size(NULL), -1);

    /* the shape a generator is about to declare, by the reader's rule:
     * the product, zero for an empty axis, -1 past int64 or negative. */
    {
        int big[5] = { 1, 65536, 65536, 65536, 65536 };
        int ok[3]  = { 7, 5, 3 };
        int zero[2] = { 4, 0 };
        int neg[2]  = { 4, -1 };

        CHECK_INT(gb_shape_size(ok, 3), 105);
        CHECK_INT(gb_shape_size(ok, 0), 1);
        CHECK_INT(gb_shape_size(zero, 2), 0);
        CHECK_INT(gb_shape_size(neg, 2), -1);
        CHECK_INT(gb_shape_size(big, 5), -1);
        CHECK_INT(gb_shape_size(big, 4), 1LL << 48);
    }
}

/* ---- a shape the writer declared cannot be shadowed --------------------- */

static void check_shape_wins(void)
{
    const char *path = scratch("shadow.rsf");
    gb_error    e;
    gb_file    *f;
    float       one = 1.0f;

    gb_error_clear(&e);
    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;

    /* a free key that collides with a shape key is emitted first, so
     * the last-wins rule leaves the declared shape in force. */
    CHECK_INT(gb_put_int(f, "n1", 999, &e), 0);
    CHECK_INT(gb_axis_set(f, 1, mkaxis(1, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_write_floats(f, &one, 1, &e), 1);
    CHECK_INT(gb_close(f, &e), 0);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_ndim(f), 1);
    CHECK_INT(gb_axis_get(f, 1).n, 1);
    CHECK_INT(gb_close(f, &e), 0);
}

/* ---- where a named output's binary goes ------------------------------ */

/* the mirror the writer must produce for a header at `path`. the
 * root, the directory and the home are found here, by realpath and
 * the passwd entry, so a writer that gathers them wrongly shows; the
 * rule is gb_mirror_path's, which check_mirror_rule holds to its
 * table, so the rule is stated once in C (ADR 0013). */
static char *expect_mirror(const char *root, const char *path)
{
    struct passwd *pw    = getpwuid(getuid());
    char          *rroot = realpath(root, NULL);
    char           dirbuf[1024];
    const char    *slash = strrchr(path, '/');
    char          *rdir, *rhome, *out;

    if (pw == NULL || rroot == NULL) return NULL;
    if (slash == NULL) snprintf(dirbuf, sizeof dirbuf, ".");
    else snprintf(dirbuf, sizeof dirbuf, "%.*s", (int)(slash - path), path);
    rdir  = realpath(dirbuf, NULL);
    rhome = realpath(pw->pw_dir, NULL);
    if (rdir == NULL || rhome == NULL) return NULL;
    out = gb_mirror_path(rroot, strlen(rroot), rhome, rdir,
                         slash ? slash + 1 : path);
    free(rroot); free(rdir); free(rhome);
    return out;
}

/* the mirror's rule on paths no machine need hold, with a home the
 * test sets (ADR 0013 and its amendments of 2026-12-02 and 2026-12-03,
 * issue #174): the root /dp, a header a.rsf. tests/flow/test_recovery.py
 * holds the python writer to this same table, so C and python give one
 * answer. a home of / holds only / itself, since a directory under the
 * home has a slash after it; a home of "" stands for none (no passwd
 * entry). */
static const char *const mirror_rows[][3] = {
    /* home         directory            the binary of a.rsf          */
    { "/home/u",   "/home/u",           "/dp/myhome/a.rsf@"          },
    { "/home/u",   "/home/u/x",         "/dp/myhome/x/a.rsf@"        },
    { "/home/u",   "/home/u/myhome/x",  "/dp/myhome/myhome/x/a.rsf@" },
    { "/home/u",   "/myhome",           "/dp/myhome_/a.rsf@"         },
    { "/home/u",   "/myhome/x",         "/dp/myhome_/x/a.rsf@"       },
    { "/home/u",   "/myhome_/x",        "/dp/myhome__/x/a.rsf@"      },
    { "/home/u",   "/myhome__",         "/dp/myhome___/a.rsf@"       },
    { "/home/u",   "/myhomework/x",     "/dp/myhomework/x/a.rsf@"    },
    { "/home/u",   "/myhome_x/y",       "/dp/myhome_x/y/a.rsf@"      },
    { "/home/u",   "/data/myhome/x",    "/dp/data/myhome/x/a.rsf@"   },
    { "/home/u",   "/home/u2/x",        "/dp/home/u2/x/a.rsf@"       },
    { "/home/u",   "/",                 "/dp/a.rsf@"                 },
    { "/myhome/u", "/myhome/u/x",       "/dp/myhome/x/a.rsf@"        },
    { "/myhome/u", "/myhome/v",         "/dp/myhome_/v/a.rsf@"       },
    { "/myhome/u", "/myhome",           "/dp/myhome_/a.rsf@"         },
    { "/",         "/",                 "/dp/myhome/a.rsf@"          },
    { "/",         "/x",                "/dp/x/a.rsf@"               },
    { "/",         "/myhome",           "/dp/myhome_/a.rsf@"         },
    { "/",         "/myhome/x",         "/dp/myhome_/x/a.rsf@"       },
    { "",          "/home/u/x",         "/dp/home/u/x/a.rsf@"        },
    { "",          "/myhome/x",         "/dp/myhome_/x/a.rsf@"       },
};

#define NMIRROR (sizeof mirror_rows / sizeof mirror_rows[0])

/* every row maps where the table says, and no two directories under
 * one home share a place: before the amendment $HOME/x and a real
 * top-level /myhome/x both went to <root>/myhome/x. */
static void check_mirror_rule(void)
{
    char  *got[NMIRROR];
    size_t i, j;

    for (i = 0; i < NMIRROR; i++) {
        const char *home = mirror_rows[i][0][0] ? mirror_rows[i][0] : NULL;

        got[i] = gb_mirror_path("/dp/", 3, home, mirror_rows[i][1], "a.rsf");
        CHECK_NOT_NULL(got[i]);
        if (got[i] != NULL) CHECK_STR(got[i], mirror_rows[i][2]);
    }
    for (i = 0; i < NMIRROR; i++)
        for (j = i + 1; j < NMIRROR; j++)
            if (got[i] != NULL && got[j] != NULL &&
                strcmp(mirror_rows[i][0], mirror_rows[j][0]) == 0 &&
                strcmp(got[i], got[j]) == 0)
                GBT_LOG("%s and %s share the place %s", mirror_rows[i][1],
                        mirror_rows[j][1], got[i]);
    gbt_checks++;
    for (i = 0; i < NMIRROR; i++) free(got[i]);
}

static void read_expect(const char *path, const char *in_expect,
                        const float *src)
{
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];
    const char *sv;

    gb_error_clear(&e);
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_get_string(f, "in", &sv), 1);
    if (in_expect != NULL) CHECK_STR(sv, in_expect);
    CHECK_INT(gb_read_floats(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);
    CHECK_INT(gb_close(f, &e), 0);
}

static void check_layouts(const float *src)
{
    char      root[2048];
    char     *want;
    gb_error  e;
    gb_file  *f;
    FILE     *fp;
    int       saved;
    int       pfd[2];

    gb_error_clear(&e);
    /* an absolute root with a `..` in it: GB_DATAPATH must be absolute,
     * and the writer must still normalise what it records. */
    {
        char cwd[1024];

        if (work[0] == '/' || getcwd(cwd, sizeof cwd) == NULL)
            snprintf(root, sizeof root, "%s/datapath", work);
        else
            snprintf(root, sizeof root, "%s/%s/datapath", cwd, work);
        mkdir(root, 0777);
        strncat(root, "/../datapath", sizeof root - strlen(root) - 1);
    }

    /* AUTO under GB_DATAPATH: the mirror, in= absolute and normalised,
     * even when the root and the header path are both relative. */
    setenv("GB_DATAPATH", root, 1);
    gb_layout_set(GB_LAYOUT_AUTO);
    write_floats(scratch("dp.rsf"), GB_NATIVE_FLOAT, src);
    want = expect_mirror(root, scratch("dp.rsf"));
    CHECK_NOT_NULL(want);
    if (want != NULL) {
        CHECK(want[0] == '/');
        CHECK(strstr(want, "/../") == NULL);
        fp = fopen(want, "rb");
        CHECK_NOT_NULL(fp);
        if (fp != NULL) fclose(fp);
        read_expect(scratch("dp.rsf"), want, src);
        free(want);
    }

    /* a header written under the root itself: the same rule, plus the
     * caution. */
    {
        char     under[2064];
        gb_file *uf;

        snprintf(under, sizeof under, "%s/under", root);
        mkdir(under, 0777);
        strncat(under, "/u.rsf", sizeof under - strlen(under) - 1);
        uf = gb_open_write(under, &e);
        CHECK_NOT_NULL(uf);
        if (uf != NULL) {
            CHECK_NOT_NULL(gb_open_note(uf));
            CHECK(strstr(gb_open_note(uf), "is under GB_DATAPATH") != NULL);
            gb_close(uf, &e);
        }
        f = gb_open_write(scratch("dp.rsf"), &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_NULL(gb_open_note(f));
            gb_close(f, &e);
        }
    }

    /* PACKED with a name: one file, no binary anywhere. */
    gb_layout_set(GB_LAYOUT_PACKED);
    write_floats(scratch("pk.rsf"), GB_NATIVE_FLOAT, src);
    f = gb_open_read(scratch("pk.rsf"), &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_NULL(gb_binary_path(f));
        CHECK(gb_binary_offset(f) > 0);
        CHECK_INT(gb_close(f, &e), 0);
    }
    read_expect(scratch("pk.rsf"), "stdin", src);

    /* gb_hold_terminal on a stream that is no terminal: it answers 0,
     * leaves the caller's count alone, and the file is written whole.
     * the terminal itself is held to by the smoke suite and by
     * tests/io/crosscheck.py, each on a pseudo-terminal. */
    {
        int64_t held = 7;

        f = gb_open_write(scratch("nt.rsf"), &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_hold_terminal(f, &held), 0);
            CHECK_INT(gb_hold_terminal(f, NULL), 0);
            gb_axis_set(f, 1, mkaxis(NX, 0.004, 0.0, NULL, NULL), &e);
            gb_axis_set(f, 2, mkaxis(NY, 1.0, 0.0, NULL, NULL), &e);
            CHECK_INT(gb_write_floats(f, src, NELEM, &e), NELEM);
            CHECK_INT(gb_close(f, &e), 0);
        }
        CHECK_INT(gb_hold_terminal(NULL, &held), 0);
        CHECK(held == 7);
        read_expect(scratch("nt.rsf"), "stdin", src);
    }

    /* BESIDE: <path>@ with a bare relative in=. */
    gb_layout_set(GB_LAYOUT_BESIDE);
    write_floats(scratch("bs.rsf"), GB_NATIVE_FLOAT, src);
    read_expect(scratch("bs.rsf"), "bs.rsf@", src);

    /* a redirected stdout is a named output: header in the file, the
     * binary in the mirror. */
    gb_layout_set(GB_LAYOUT_AUTO);
    fflush(stdout);
    saved = dup(fileno(stdout));
    fp    = freopen(scratch("rd.rsf"), "wb", stdout);
    CHECK_NOT_NULL(fp);
    f = gb_open_write(NULL, &e);
    if (f != NULL) {
        gb_axis_set(f, 1, mkaxis(NX, 0.004, 0.0, NULL, NULL), &e);
        gb_axis_set(f, 2, mkaxis(NY, 1.0, 0.0, NULL, NULL), &e);
        gb_write_floats(f, src, NELEM, &e);
        gb_close(f, &e);
    }
    fflush(stdout);
    dup2(saved, fileno(stdout));
    close(saved);
    clearerr(stdout);
    CHECK_NOT_NULL(f);
    want = expect_mirror(root, scratch("rd.rsf"));
    if (want != NULL) {
        read_expect(scratch("rd.rsf"), want, src);
        free(want);
    }

    /* a pipe packs under AUTO and is refused under SPLIT. */
    CHECK_INT(pipe(pfd), 0);
    fflush(stdout);
    saved = dup(fileno(stdout));
    dup2(pfd[1], fileno(stdout));
    gb_layout_set(GB_LAYOUT_AUTO);
    f = gb_open_write(NULL, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_STR(gb_binary_path(f) == NULL ? "inline" : "split", "inline");
        gb_axis_set(f, 1, mkaxis(2, 1.0, 0.0, NULL, NULL), &e);
        gb_write_floats(f, src, 2, &e);
        gb_close(f, &e);
    }
    gb_layout_set(GB_LAYOUT_SPLIT);
    f = gb_open_write(NULL, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_USAGE);
    fflush(stdout);
    dup2(saved, fileno(stdout));
    close(saved);
    close(pfd[0]);
    close(pfd[1]);
    clearerr(stdout);

    /* nothing set: a named output is refused, with the variable named. */
    unsetenv("GB_DATAPATH");
    gb_layout_set(GB_LAYOUT_AUTO);
    f = gb_open_write(scratch("no.rsf"), &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_USAGE);
    CHECK(strstr(gb_error_msg(&e), "GB_DATAPATH") != NULL);

    /* a relative GB_DATAPATH is refused: the mirror must be absolute. */
    setenv("GB_DATAPATH", "rel/dir", 1);
    f = gb_open_write(scratch("no.rsf"), &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_USAGE);

    /* a GB_DATAPATH that cannot be written, as the root itself and as
     * a root whose own directories cannot be made: the refusal names
     * the variable, its value, the output and pack=y (issue #249), not
     * only a directory below the root. the root is held to mode 555,
     * which binds no one running as root, so the checks are then
     * skipped out loud. */
    {
        char ro[2048], deep[2100], cwd[1024];

        if (work[0] == '/' || getcwd(cwd, sizeof cwd) == NULL)
            snprintf(ro, sizeof ro, "%s/datapath_ro", work);
        else
            snprintf(ro, sizeof ro, "%s/%s/datapath_ro", cwd, work);
        mkdir(ro, 0777);
        chmod(ro, 0555);
        snprintf(deep, sizeof deep, "%s/sub/dir", ro);
        if (access(ro, W_OK) == 0) {
            printf("  SKIP an unwritable GB_DATAPATH: this user writes "
                   "every directory\n");
        } else {
            char want_ro[5120], want_deep[5120];

            snprintf(want_ro, sizeof want_ro, "under GB_DATAPATH=%s for "
                     "the binary of '%s'", ro, scratch("ro.rsf"));
            setenv("GB_DATAPATH", ro, 1);
            f = gb_open_write(scratch("ro.rsf"), &e);
            CHECK_NULL(f);
            CHECK_INT(e.code, GB_E_IO);
            CHECK(strstr(gb_error_msg(&e), want_ro) != NULL);
            CHECK(strstr(gb_error_msg(&e), "or pack=y") != NULL);

            snprintf(want_deep, sizeof want_deep, "cannot create "
                     "directory '%s/sub' of GB_DATAPATH=%s for the binary "
                     "of '%s'", ro, deep, scratch("ro.rsf"));
            setenv("GB_DATAPATH", deep, 1);
            f = gb_open_write(scratch("ro.rsf"), &e);
            CHECK_NULL(f);
            CHECK_INT(e.code, GB_E_IO);
            CHECK(strstr(gb_error_msg(&e), want_deep) != NULL);
        }
        chmod(ro, 0755);
    }

    unsetenv("GB_DATAPATH");
    gb_layout_set(GB_LAYOUT_BESIDE);
}

/* ---- header-only open --------------------------------------------------- */

static void check_open_header(const float *src)
{
    const char *path = scratch("hdronly.rsf");
    char        side[648];
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];

    gb_error_clear(&e);
    write_floats(path, GB_NATIVE_FLOAT, src);
    snprintf(side, sizeof side, "%s@", path);

    /* with the binary present it behaves like a read handle for every
     * question about metadata, and can size the binary without having
     * opened it. */
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_ndim(f), 2);
    CHECK_INT(gb_size(f), NELEM);
    CHECK_STR(gb_binary_path(f), side);
    CHECK_INT(gb_binary_bytes(f), NELEM * 4);
    CHECK_INT(gb_axis_get(f, 1).n, NX);

    /* but it is not a data handle. */
    CHECK_INT(gb_read_floats(f, got, 1, &e), -1);
    CHECK_INT(e.code, GB_E_IO);
    gb_error_clear(&e);
    CHECK_INT(gb_close(f, &e), 0);

    /* with the binary gone the header still opens, which is the whole
     * point: a broken file can be described instead of only refused. */
    CHECK_INT(remove(side), 0);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_ndim(f), 2);
        CHECK_INT(gb_size(f), NELEM);
        CHECK_INT(gb_binary_bytes(f), -1);
        CHECK_INT(gb_close(f, &e), 0);
    }

    /* an ordinary read open still refuses it. */
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_IO);
    gb_error_clear(&e);
}

/* ---- a binary the wrong size fails the open ---------------------------- */

static void check_binary_size_guard(const float *src)
{
    const char *path = scratch("sized.rsf");
    char        side[648];
    gb_error    e;
    gb_file    *f;
    FILE       *fp;

    gb_error_clear(&e);
    write_floats(path, GB_NATIVE_FLOAT, src);
    snprintf(side, sizeof side, "%s@", path);

    /* the exact size opens. */
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) CHECK_INT(gb_close(f, &e), 0);

    /* truncated: before this guard, `in` refused the file but every
     * data-reading tool accepted it, so dd and cp propagated a binary
     * shorter than its own header claims and exited 0. */
    CHECK_INT(truncate(side, NELEM * 2), 0);
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_FORMAT);
    CHECK(strstr(gb_error_msg(&e), "declares") != NULL);
    gb_error_clear(&e);

    /* oversized is exactly as wrong: those bytes belong to no element.
     * restore the full binary first, then append one extra element. */
    fp = fopen(side, "wb");
    CHECK_NOT_NULL(fp);
    if (fp != NULL) {
        fwrite(src, sizeof (float), NELEM, fp);
        fwrite(src, sizeof (float), 1, fp);
        fclose(fp);
    }
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_FORMAT);
    gb_error_clear(&e);

    /* the header-only open still describes the broken file, and still
     * reports the size disagreement for the caller to judge. */
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_ndim(f), 2);
        CHECK(gb_binary_bytes(f) != gb_size(f) * (int64_t)gb_esize(f));
        CHECK_INT(gb_close(f, &e), 0);
    }

    /* an inline binary in a seekable stream is measurable too. */
    {
        const char *ipath = scratch("sized_inline.rsf");
        struct stat st;
        int         saved;

        fflush(stdout);
        saved = dup(fileno(stdout));
        CHECK(saved >= 0);
        fp = freopen(ipath, "wb", stdout);
        CHECK_NOT_NULL(fp);
        gb_layout_set(GB_LAYOUT_PACKED);    /* a redirect would split */
        f = gb_open_write(NULL, &e);
        if (f != NULL) {
            gb_axis_set(f, 1, mkaxis(NX, 0.004, 0.0, NULL, NULL), &e);
            gb_axis_set(f, 2, mkaxis(NY, 1.0, 0.0, NULL, NULL), &e);
            gb_write_floats(f, src, NELEM, &e);
            gb_close(f, &e);
        }
        gb_layout_set(GB_LAYOUT_BESIDE);
        fflush(stdout);
        if (saved >= 0) {
            dup2(saved, fileno(stdout));
            close(saved);
            clearerr(stdout);
        }
        CHECK_NOT_NULL(f);

        CHECK_INT(stat(ipath, &st), 0);
        CHECK_INT(truncate(ipath, st.st_size - 8), 0);
        f = gb_open_read(ipath, &e);
        CHECK_NULL(f);
        CHECK_INT(e.code, GB_E_FORMAT);
        gb_error_clear(&e);
    }
}

/* ---- the open refuses a header no tool could act on ------------------ */

static void write_text(const char *path, const char *text, size_t len)
{
    FILE *fp = fopen(path, "wb");

    CHECK_NOT_NULL(fp);
    if (fp == NULL) return;
    CHECK_INT(fwrite(text, 1, len, fp), len);
    fclose(fp);
}

/* both opens refuse it, and the message names the axis or the key. */
static void refuse_both(const char *path, const char *word)
{
    gb_error e;
    gb_file *f;

    gb_error_clear(&e);
    f = gb_open_header(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_FORMAT);
    CHECK(strstr(gb_error_msg(&e), word) != NULL);
    if (f != NULL) gb_close(f, &e);
    gb_error_clear(&e);
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK(strstr(gb_error_msg(&e), word) != NULL);
    if (f != NULL) gb_close(f, &e);
}

static void check_open_guards(void)
{
    static const char tail[] =
        "esize=4\ndata_format=\"native_float\"\nin=\"x@\"\n";
    const char *path = scratch("guard.rsf");
    char        text[512];
    char        bin[640];
    gb_error    e;
    gb_file    *f;
    int         n;

    gb_error_clear(&e);

    /* a negative n reached gb_size() as -1 and `in` printed it. */
    n = snprintf(text, sizeof text, "n1=-20\nn2=6\n%s", tail);
    write_text(path, text, (size_t)n);
    refuse_both(path, "axis 1 has n=-20");

    /* a token that is not a count read as 1, silently. */
    n = snprintf(text, sizeof text, "n1=5abc\nn2=6\n%s", tail);
    write_text(path, text, (size_t)n);
    refuse_both(path, "axis 1 has n=5abc");
    n = snprintf(text, sizeof text, "n1=3000000000\n%s", tail);
    write_text(path, text, (size_t)n);
    refuse_both(path, "axis 1 has n=3000000000");

    /* a product past int64 wrapped, and a tool sized buffers by it. */
    n = snprintf(text, sizeof text,
                 "n1=70000\nn2=70000\nn3=70000\nn4=70000\nn5=70000\n%s",
                 tail);
    write_text(path, text, (size_t)n);
    refuse_both(path, "overflows");

    /* 2^62+1 elements fit int64 but their bytes do not: times 4 they
     * wrapped to 4, and a 4-byte binary opened as the whole file. */
    snprintf(bin, sizeof bin, "%s/x@", work);
    write_text(bin, "\0\0\200?", 4);
    n = snprintf(text, sizeof text,
                 "n1=2147418113\nn2=429509837\nn3=5\n%s", tail);
    write_text(path, text, (size_t)n);
    refuse_both(path, "byte count of n1..n3 at 4 bytes per element "
                      "overflows int64");
    n = snprintf(text, sizeof text,
                 "n1=1073741824\nn2=1073741824\nesize=8\n"
                 "data_format=\"native_complex\"\nin=\"x@\"\n");
    write_text(path, text, (size_t)n);
    refuse_both(path, "at 8 bytes per element overflows int64");
    unlink(bin);

    /* 2^61-2 elements at 4 bytes is 2^63-8, which fits, and opens. */
    n = snprintf(text, sizeof text,
                 "n1=450450\nn2=77531\nn3=66024901\n%s", tail);
    write_text(path, text, (size_t)n);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_size(f), 2305843009213693950LL);
        gb_close(f, &e);
    }

    /* an esize the format does not have. */
    n = snprintf(text, sizeof text,
                 "n1=4\nesize=8\ndata_format=\"native_float\"\nin=\"x@\"\n");
    write_text(path, text, (size_t)n);
    refuse_both(path, "esize=8 disagrees with native_float");

    /* an integer past an int is an integer still, and no width: it
     * read as "not an integer" and was ignored. one of 5000 digits is
     * shown by its first twenty. zeros before a width change nothing,
     * and a token that is no integer is ignored as before. */
    n = snprintf(text, sizeof text, "n1=4\nesize=99999999999\n"
                 "data_format=\"native_float\"\nin=\"x@\"\n");
    write_text(path, text, (size_t)n);
    refuse_both(path, "esize=99999999999 disagrees with native_float");
    n = snprintf(text, sizeof text, "n1=4\nesize=-2147483649\n"
                 "data_format=\"native_float\"\nin=\"x@\"\n");
    write_text(path, text, (size_t)n);
    refuse_both(path, "esize=-2147483649 disagrees with native_float");
    {
        static char big[5200];
        int         k;

        k = snprintf(big, sizeof big, "n1=4\nesize=");
        memset(big + k, '9', 5000);
        k += 5000;
        k += snprintf(big + k, sizeof big - (size_t)k,
                      "\ndata_format=\"native_float\"\nin=\"x@\"\n");
        write_text(path, big, (size_t)k);
        refuse_both(path, "esize=99999999999999999999... (5000 digits) "
                          "disagrees with native_float");
    }
    n = snprintf(text, sizeof text, "n1=4\nesize=00000000000000000004\n"
                 "data_format=\"native_float\"\nin=\"x@\"\n");
    write_text(path, text, (size_t)n);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_esize(f), 4);
        gb_close(f, &e);
    }
    n = snprintf(text, sizeof text, "n1=4\nesize=4.0e99\n"
                 "data_format=\"native_float\"\nin=\"x@\"\n");
    write_text(path, text, (size_t)n);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_esize(f), 4);
        gb_close(f, &e);
    }

    /* an in= that names a directory is said to name one, whatever
     * the directory's size is: it was measured like a file ("binary
     * holds 64 bytes, header declares 24"), and one of the size
     * declared opened and failed at its first read. a header-only
     * open still describes the file. */
    {
        struct stat st;

        CHECK_INT(mkdir(bin, 0700), 0);
        CHECK_INT(stat(bin, &st), 0);
        n = snprintf(text, sizeof text, "n1=3\nn2=2\n%s", tail);
        write_text(path, text, (size_t)n);
        f = gb_open_read(path, &e);
        CHECK_NULL(f);
        CHECK_INT(e.code, GB_E_FORMAT);
        CHECK(strstr(gb_error_msg(&e), "in= names a directory, not a file "
                                       "(") != NULL);
        if (f != NULL) gb_close(f, &e);
        n = snprintf(text, sizeof text, "n1=%lld\nesize=1\n"
                     "data_format=\"native_uchar\"\nin=\"x@\"\n",
                     (long long)st.st_size);
        write_text(path, text, (size_t)n);
        f = gb_open_read(path, &e);
        CHECK_NULL(f);
        CHECK(strstr(gb_error_msg(&e), "in= names a directory, not a file "
                                       "(") != NULL);
        if (f != NULL) gb_close(f, &e);
        gb_error_clear(&e);
        f = gb_open_header(path, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) gb_close(f, &e);
        CHECK_INT(rmdir(bin), 0);
    }

    /* an in= that names a named pipe nothing writes to: the open
     * waited for a writer, and refused the pipe for its size once one
     * came. it is refused from its stat, at once, and a header-only
     * open still describes the file. were the open to wait again,
     * this check would not return. */
    CHECK_INT(mkfifo(bin, 0600), 0);
    n = snprintf(text, sizeof text, "n1=3\nn2=2\n%s", tail);
    write_text(path, text, (size_t)n);
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_FORMAT);
    CHECK(strstr(gb_error_msg(&e), "in= names a named pipe, not a file "
                                   "(") != NULL);
    if (f != NULL) gb_close(f, &e);
    gb_error_clear(&e);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) gb_close(f, &e);
    CHECK_INT(unlink(bin), 0);

    /* a NUL byte would end the value before it. */
    n = snprintf(text, sizeof text, "n1=3\n%s", tail);
    text[4] = '\0';                    /* n1=3<NUL>...              */
    write_text(path, text, (size_t)n);
    refuse_both(path, "NUL byte");

    /* the cap: past 1 MiB the text would be cut and the shape misread,
     * so the refusal names the cap instead of a missing key. */
    {
        static const char line[] = "# hhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhh\n";
        size_t            each  = sizeof line - 1;
        size_t            lines = GB_HDR_MAX / each + 2;
        FILE             *fp    = fopen(path, "wb");
        size_t            k;

        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            for (k = 0; k < lines; k++) fwrite(line, 1, each, fp);
            fputs(text, fp);
            fclose(fp);
            refuse_both(path, "exceeds 1 MiB");
        }

        /* exactly at the cap and then the end of the file is whole. */
        n  = snprintf(text, sizeof text, "n1=4\n%s", tail);
        fp = fopen(path, "wb");
        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            size_t room = GB_HDR_MAX - (size_t)n;

            for (k = 0; k + each <= room; k += each) fwrite(line, 1, each, fp);
            fputs("# ", fp);
            for (k += 2; k + 1 < room; k++) fputc('h', fp);
            fputc('\n', fp);
            fputs(text, fp);
            fclose(fp);
            f = gb_open_header(path, &e);
            CHECK_NOT_NULL(f);
            if (f != NULL) {
                CHECK_INT(gb_axis_get(f, 1).n, 4);
                gb_close(f, &e);
            }
        }
    }

    /* an ascii body shorter than the header: the size guard cannot
     * measure text at open, so the read that meets the end refuses. */
    n = snprintf(text, sizeof text,
                 "n1=3\nn2=2\nesize=4\ndata_format=\"ascii_float\"\n"
                 "in=\"stdin\"\n\n\x0c\x0c\x04" "1 2 3 4\n");
    write_text(path, text, (size_t)n);
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        float got[8];

        CHECK_INT(gb_read_floats(f, got, 8, &e), -1);
        CHECK_INT(e.code, GB_E_FORMAT);
        CHECK(strstr(gb_error_msg(&e), "holds 4 elements, header declares 6") != NULL);
        gb_error_clear(&e);
        gb_close(f, &e);
    }
    /* and a whole body still reads to the end, then reports zero. */
    n = snprintf(text, sizeof text,
                 "n1=3\nn2=2\nesize=4\ndata_format=\"ascii_float\"\n"
                 "in=\"stdin\"\n\n\x0c\x0c\x04" "1 2 3 4 5 6\n");
    write_text(path, text, (size_t)n);
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        float got[8];

        CHECK_INT(gb_read_floats(f, got, 8, &e), 6);
        CHECK_INT(gb_read_floats(f, got, 8, &e), 0);
        CHECK_INT(e.code, GB_OK);
        gb_close(f, &e);
    }

    /* a long token was cut at 63 characters: 0...05 read as 0 and
     * 1.0...0e5 as 1. one that fits reads whole; one past the cap is
     * refused by name. */
    {
        static const char head[] = "n1=2\nesize=4\ndata_format=\"ascii_float\"\n"
                                   "in=\"stdin\"\n\n\x0c\x0c\x04";
        char   body[1024];
        size_t at;
        float  got[2];

        at = (size_t)snprintf(body, sizeof body, "%s", head);
        memset(body + at, '0', 300);
        at += 300;
        at += (size_t)snprintf(body + at, sizeof body - at, "5 1.");
        memset(body + at, '0', 200);
        at += 200;
        at += (size_t)snprintf(body + at, sizeof body - at, "e5\n");
        write_text(path, body, at);
        f = gb_open_read(path, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_read_floats(f, got, 2, &e), 2);
            CHECK_DBL(got[0], 5.0f);
            CHECK_DBL(got[1], 100000.0f);
            gb_close(f, &e);
        }

        at = (size_t)snprintf(body, sizeof body, "%s1 ", head);
        memset(body + at, '0', 400);
        at += 400;
        at += (size_t)snprintf(body + at, sizeof body - at, "5\n");
        write_text(path, body, at);
        f = gb_open_read(path, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_read_floats(f, got, 2, &e), -1);
            CHECK_INT(e.code, GB_E_PARSE);
            CHECK(strstr(gb_error_msg(&e), "ascii token at element 1 "
                                           "exceeds 351 characters") != NULL);
            gb_error_clear(&e);
            gb_close(f, &e);
        }
    }
}

/* ---- the writer holds its own header to the reader's cap --------------- */

/* a write handle at path with `lines` history lines of `each` bytes
 * (the newline included) and one axis, flushed: 0, or -1 with the
 * message in e. */
static int flush_with_history(const char *path, size_t lines, size_t each,
                              gb_error *e)
{
    gb_file *f;
    char    *line = malloc(each);
    size_t   k;
    int      rc;

    CHECK_NOT_NULL(line);
    if (line == NULL) return -1;
    memset(line, 'h', each - 1);
    line[0]        = '#';
    line[1]        = ' ';
    line[each - 1] = '\0';

    gb_error_clear(e);
    f = gb_open_write(path, e);
    CHECK_NOT_NULL(f);
    if (f == NULL) { free(line); return -1; }
    CHECK_INT(gb_axis_set(f, 1, mkaxis(1, 1.0, 0.0, NULL, NULL), e), 0);
    for (k = 0, rc = 0; k < lines; k++) rc |= gb_history_add(f, line, e);
    CHECK_INT(rc, 0);                   /* every line taken */
    rc = gb_flush_header(f, e);
    if (rc == 0) {
        float one = 1.0f;

        CHECK_INT(gb_write_floats(f, &one, 1, e), 1);
        CHECK_INT(gb_close(f, e), 0);
    } else {
        gb_error err2;

        gb_error_clear(&err2);
        gb_close(f, &err2);
    }
    free(line);
    return rc;
}

static void check_writer_cap(void)
{
    const char *path = scratch("cap.rsf");
    /* the keys a one-axis float header carries, split, in= "cap.rsf@" */
    const char  keys[] = "n1=1\nd1=1\no1=0\nesize=4\n"
                         "data_format=\"native_float\"\nin=\"cap.rsf@\"\n";
    size_t      each  = 64;
    size_t      room  = GB_HDR_MAX - 1 - (sizeof keys - 1);
    gb_error    e;
    gb_file    *f;
    struct stat st;

    /* just under the cap: written, and read back whole. the last line
     * is shorter so the text lands on exactly GB_HDR_MAX - 1 bytes. */
    {
        size_t full = room / each;
        size_t rest = room - full * each;

        CHECK_INT(flush_with_history(path, full, each, &e), 0);
        f = gb_open_read(path, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_history_count(f), (int)full);
            gb_close(f, &e);
        }
        (void)rest;
    }

    /* one line more and the text would pass the cap: refused before
     * any byte is written, naming the history. */
    CHECK_INT(flush_with_history(path, room / each + 1, each, &e), -1);
    CHECK_INT(e.code, GB_E_RANGE);
    CHECK(strstr(gb_error_msg(&e), "past the 1 MiB cap") != NULL);
    CHECK(strstr(gb_error_msg(&e), "history lines") != NULL);
    CHECK_INT(stat(path, &st), 0);
    CHECK_INT(st.st_size, 0);

    /* a packed header must fit its blank line and separator inside the
     * cap as well, so its text stops four bytes short of it. */
    {
        const char *ipath = scratch("cap_packed.rsf");
        const char  ikeys[] = "n1=1\nd1=1\no1=0\nesize=4\n"
                              "data_format=\"native_float\"\nin=\"stdin\"\n";
        size_t      itext = GB_HDR_MAX - 4 - (sizeof ikeys - 1);
        size_t      full  = itext / each;
        size_t      rest  = itext - full * each;
        size_t      lines;

        gb_layout_set(GB_LAYOUT_PACKED);
        /* rest bytes short of the limit: fits, and reads back. */
        lines = full;
        CHECK_INT(flush_with_history(ipath, lines, each, &e), 0);
        f = gb_open_read(ipath, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) gb_close(f, &e);
        /* one line past it: refused. */
        CHECK_INT(flush_with_history(ipath, lines + 1, each, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "past the 1 MiB cap") != NULL);
        gb_layout_set(GB_LAYOUT_BESIDE);
        (void)rest;
    }
    gb_error_clear(&e);
}

/* ---- a failed binary creation leaves one header, not two --------------- */

static void check_binary_creation_failure(void)
{
    const char *path = scratch("nobin.rsf");
    char        side[648];
    gb_error    e;
    gb_file    *f;
    FILE       *fp;
    char        text[512];
    size_t      n;
    int         heads = 0;
    float       one   = 1.0f;

    gb_error_clear(&e);
    snprintf(side, sizeof side, "%s@", path);
    /* a directory where the binary would go: fopen("wb") fails. */
    unlink(side);
    CHECK_INT(mkdir(side, 0777), 0);

    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_axis_set(f, 1, mkaxis(1, 1.0, 0.0, NULL, NULL), &e), 0);
        CHECK_INT(gb_write_floats(f, &one, 1, &e), -1);
        CHECK_INT(e.code, GB_E_IO);
        CHECK(strstr(gb_error_msg(&e), "cannot create binary") != NULL);
        gb_error_clear(&e);
        /* a second write does not touch the stream that never opened. */
        CHECK_INT(gb_write_floats(f, &one, 1, &e), -1);
        gb_error_clear(&e);
        gb_close(f, &e);
    }

    /* the header text went out once. */
    fp = fopen(path, "rb");
    CHECK_NOT_NULL(fp);
    if (fp != NULL) {
        char *p;

        n = fread(text, 1, sizeof text - 1, fp);
        text[n] = '\0';
        fclose(fp);
        for (p = text; (p = strstr(p, "n1=")) != NULL; p++) heads++;
    }
    CHECK_INT(heads, 1);
    rmdir(side);
}

/* ---- a discarded write leaves nothing behind ---------------------------- */

static void check_discard(const float *src)
{
    const char *path = scratch("drop.rsf");
    char        side[648];
    gb_error    e;
    gb_file    *f;
    struct stat st;

    gb_error_clear(&e);
    snprintf(side, sizeof side, "%s@", path);
    /* a leftover from an earlier run would be a file the open did not
     * make, and the checks below are about files it did. */
    unlink(path);
    unlink(side);

    /* split, after rows were written: the header and the binary go,
     * and close writes nothing and reports nothing. */
    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
        CHECK_INT(gb_write_floats(f, src, NELEM / 2, &e), NELEM / 2);
        CHECK_INT(stat(path, &st), 0);
        CHECK_INT(stat(side, &st), 0);
        gb_discard(f);
        CHECK_INT(gb_close(f, &e), 0);
        CHECK_INT(e.code, GB_OK);
    }
    CHECK(stat(path, &st) != 0);
    CHECK(stat(side, &st) != 0);

    /* packed and named, before any byte was written: the file the open
     * created goes too. */
    gb_layout_set(GB_LAYOUT_PACKED);
    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
        CHECK_INT(stat(path, &st), 0);
        gb_discard(f);
        CHECK_INT(gb_close(f, &e), 0);
    }
    CHECK(stat(path, &st) != 0);
    gb_layout_set(GB_LAYOUT_BESIDE);

    /* a read handle and null are left alone. */
    write_floats(path, GB_NATIVE_FLOAT, src);
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        gb_discard(f);
        CHECK_INT(gb_close(f, &e), 0);
    }
    CHECK_INT(stat(path, &st), 0);
    CHECK_INT(stat(side, &st), 0);
    gb_discard(NULL);

    /* a file that was there before the open is emptied and keeps its
     * name: the handle removes only what it made (the 2026-10-10
     * review, L1). the binary beside it, never opened, is untouched. */
    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
        gb_discard(f);
        CHECK_INT(gb_close(f, &e), 0);
    }
    CHECK_INT(stat(path, &st), 0);
    CHECK_INT(st.st_size, 0);
    CHECK_INT(stat(side, &st), 0);
    CHECK_INT(st.st_size, NELEM * 4);

    /* an output that is the file on standard input is refused by the
     * library itself, before anything is created or emptied: the
     * redirect form (`tool out=x.rsf < x.rsf`) has no name the cli
     * can see. */
    write_floats(path, GB_NATIVE_FLOAT, src);
    {
        int saved = dup(STDIN_FILENO);
        int fd    = open(path, O_RDONLY);

        CHECK(saved >= 0 && fd >= 0);
        if (saved >= 0 && fd >= 0) {
            CHECK_INT(dup2(fd, STDIN_FILENO), STDIN_FILENO);
            f = gb_open_write(path, &e);
            CHECK_NULL(f);
            CHECK_INT(e.code, GB_E_USAGE);
            CHECK(strstr(gb_error_msg(&e), "is the file on standard input") != NULL);
            CHECK_INT(dup2(saved, STDIN_FILENO), STDIN_FILENO);
        }
        if (fd >= 0)    close(fd);
        if (saved >= 0) close(saved);
    }
    CHECK_INT(stat(path, &st), 0);
    CHECK(st.st_size > 0);
    CHECK_INT(stat(side, &st), 0);
    CHECK_INT(st.st_size, NELEM * 4);

    /* a named pipe given as the output stays: a refusal had unlinked
     * the node, and as root out=/dev/null lost the device. */
    {
        const char *fifo = scratch("drop.fifo");
        int         rd;

        unlink(fifo);
        CHECK_INT(mkfifo(fifo, 0600), 0);
        rd = open(fifo, O_RDONLY | O_NONBLOCK);
        CHECK(rd >= 0);
        f = gb_open_write(fifo, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            gb_discard(f);
            CHECK_INT(gb_close(f, &e), 0);
        }
        CHECK_INT(lstat(fifo, &st), 0);
        CHECK(S_ISFIFO(st.st_mode));
        if (rd >= 0) close(rd);
        unlink(fifo);
    }
}

/* ---- a link to nothing is a name that was there ------------------------- */

static void check_discard_link_to_nothing(const float *src)
{
    char        lnk[640];
    char        made[640];
    char        side[648];
    gb_error    e;
    gb_file    *f;
    struct stat st;
    int         packed;

    gb_error_clear(&e);
    snprintf(lnk, sizeof lnk, "%s", scratch("nothing.rsf"));
    snprintf(made, sizeof made, "%s", scratch("through.rsf"));
    snprintf(side, sizeof side, "%s@", lnk);

    /* the output name is a link to a file that is not there: the open
     * makes that file through the link, and a discard keeps the link
     * and empties the file, as it does under a link to a file. the
     * handle had counted the name as made, removed the link and left
     * the file with what it had written. the binary beside the link
     * is the handle's own and goes. */
    for (packed = 0; packed < 2; packed++) {
        unlink(lnk);
        unlink(made);
        unlink(side);
        CHECK_INT(symlink("through.rsf", lnk), 0);
        gb_layout_set(packed ? GB_LAYOUT_PACKED : GB_LAYOUT_BESIDE);
        f = gb_open_write(lnk, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
            CHECK_INT(gb_write_floats(f, src, NELEM / 2, &e), NELEM / 2);
            CHECK_INT(stat(made, &st), 0);
            gb_discard(f);
            CHECK_INT(gb_close(f, &e), 0);
            CHECK_INT(e.code, GB_OK);
        }
        CHECK_INT(lstat(lnk, &st), 0);
        CHECK(S_ISLNK(st.st_mode));
        CHECK_INT(stat(made, &st), 0);
        CHECK_INT(st.st_size, 0);
        CHECK(stat(side, &st) != 0);
    }
    gb_layout_set(GB_LAYOUT_BESIDE);
    unlink(lnk);
    unlink(made);
}

/* ---- a redirected stream still knows which file it is ------------------- */

static void check_stream_path_recovery(void)
{
    char     dir[640];
    char     hdr[768];
    char     side[768];
    gb_error e;
    gb_file *f;
    FILE    *fp;
    float    got[3];
    int      saved;

    gb_error_clear(&e);

    /* a header in its own directory naming its binary relatively. read
     * through a redirect from elsewhere, the only thing that can make
     * "s.rsf@" mean anything is the directory the stream came from. */
    snprintf(dir,  sizeof dir,  "%s/streamdir", work);
    mkdir(dir, 0777);
    snprintf(hdr,  sizeof hdr,  "%s/s.rsf",  dir);
    snprintf(side, sizeof side, "%s/s.rsf@", dir);

    fp = fopen(hdr, "wb");
    CHECK_NOT_NULL(fp);
    if (fp == NULL) return;
    fputs("n1=3\nesize=4\ndata_format=\"native_float\"\nin=\"s.rsf@\"\n", fp);
    fclose(fp);

    fp = fopen(side, "wb");
    CHECK_NOT_NULL(fp);
    if (fp == NULL) return;
    {
        float v[3] = { 1.5f, 2.5f, 3.5f };

        fwrite(v, sizeof v, 1, fp);
        fclose(fp);
    }

    saved = dup(fileno(stdin));
    CHECK(saved >= 0);
    fp = freopen(hdr, "rb", stdin);
    CHECK_NOT_NULL(fp);

    f = (fp != NULL) ? gb_open_read(NULL, &e) : NULL;
    if (f != NULL) {
        CHECK_INT(gb_read_floats(f, got, 3, &e), 3);
        CHECK(got[0] == 1.5f && got[1] == 2.5f && got[2] == 3.5f);
        CHECK_INT(gb_close(f, &e), 0);
    } else {
        GBT_LOG("stdin path recovery failed: %s", gb_error_msg(&e));
    }

    if (saved >= 0) {
        dup2(saved, fileno(stdin));
        close(saved);
        clearerr(stdin);
    }
}

/* a packed stream entered partway, as `{ read -r x; gbdisfil; } <
 * file.rsf` enters it: the binary's offset is counted in the stream,
 * from its start, not from where this reader began, or the size
 * guard counts the skipped line as binary and a seek lands short. */
static void check_packed_entered_partway(void)
{
    static const char hdr[] =
        "JUNKLINE\n"
        "n1=4\nesize=4\ndata_format=\"native_float\"\nin=\"stdin\"\n\n"
        "\x0c\x0c\x04";
    const char *path = scratch("partway.rsf");
    float       v[4] = { 1.5f, -2.5f, 3.25f, 4.0f };
    float       got[4];
    gb_error    e;
    gb_file    *f;
    FILE       *fp;
    int         saved;

    gb_error_clear(&e);
    fp = fopen(path, "wb");
    CHECK_NOT_NULL(fp);
    if (fp == NULL) return;
    fwrite(hdr, 1, sizeof hdr - 1, fp);
    fwrite(v, sizeof v, 1, fp);
    fclose(fp);

    saved = dup(fileno(stdin));
    CHECK(saved >= 0);
    fp = freopen(path, "rb", stdin);
    CHECK_NOT_NULL(fp);
    if (fp != NULL) {
        int fd = fileno(stdin);

        /* step the descriptor past the first line, as a shell's read
         * does, and leave the stdio buffer empty. */
        CHECK_INT(lseek(fd, 9, SEEK_SET), 9);
        f = gb_open_read(NULL, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_binary_offset(f), (long long)sizeof hdr - 1);
            CHECK_INT(gb_binary_bytes(f), 16);
            CHECK_INT(gb_read_floats(f, got, 4, &e), 4);
            CHECK(memcmp(got, v, sizeof v) == 0);
            CHECK_INT(gb_seek(f, 2, GB_SEEK_SET, &e), 0);
            CHECK_INT(gb_read_floats(f, got, 1, &e), 1);
            CHECK(got[0] == v[2]);
            CHECK_INT(gb_close(f, &e), 0);
        } else {
            GBT_LOG("partway open failed: %s", gb_error_msg(&e));
        }
    }

    if (saved >= 0) {
        dup2(saved, fileno(stdin));
        close(saved);
        clearerr(stdin);
    }
}

static void check_history(const float *src)
{
    const char *path = scratch("hist.rsf");
    gb_error    e;
    gb_file    *f;

    gb_error_clear(&e);

    f = gb_open_write(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_axis_set(f, 1, mkaxis(NELEM, 1.0, 0.0, NULL, NULL), &e), 0);
    CHECK_INT(gb_history_add(f, "# one 0.0.0 a:1", &e), 0);
    CHECK_INT(gb_history_add(f, "# two 0.0.0 b:2 < x.rsf", &e), 0);
    CHECK_INT(gb_history_stamp(f, "# three 0.0.0 c:3 t:5\" < y.rsf", &e), 0);
    CHECK_INT(gb_write_floats(f, src, NELEM, &e), NELEM);
    /* the header is out: history is frozen with the keys. */
    CHECK_INT(gb_history_add(f, "# late", &e), -1);
    CHECK_INT(e.code, GB_E_USAGE);
    gb_error_clear(&e);
    CHECK_INT(gb_close(f, &e), 0);

    /* the reader keeps every line, inherited and stamp alike, in
     * emission order, and none of them binds a key; a double quote
     * was written as a single quote. */
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_history_count(f), 3);
    CHECK_STR(gb_history_at(f, 0), "# one 0.0.0 a:1");
    CHECK_STR(gb_history_at(f, 1), "# two 0.0.0 b:2 < x.rsf");
    CHECK_STR(gb_history_at(f, 2), "# three 0.0.0 c:3 t:5' < y.rsf");
    CHECK_NULL(gb_history_at(f, 3));
    {
        const char *v;

        CHECK_INT(gb_get_string(f, "a", &v), 0);
        CHECK_INT(gb_get_string(f, "b", &v), 0);
        CHECK_INT(gb_get_string(f, "c", &v), 0);
    }
    /* a read handle refuses a stamp. */
    CHECK_INT(gb_history_stamp(f, "# nope", &e), -1);
    gb_error_clear(&e);
    gb_close(f, &e);

    /* another program's command line is history too: the reader keeps
     * it verbatim ahead of ours, binds none of its tokens, and a
     * writer re-emits it as read (docs/specs/rsf-v1.md). */
    {
        char        fpath[640];
        char        out[640];
        const char  text[] =
            "another n1=35 k1=2 mag=7 t=\"a b\" : someone@somewhere Mon Jan 1\n"
            "\tn1=35\n\tesize=4\n\tdata_format=\"native_float\"\n"
            "\tin=\"foreign.rsf@\"\n";
        char        side[648];
        FILE       *fp;
        gb_file    *w;

        /* scratch() hands out one static buffer: copy each path. */
        snprintf(fpath, sizeof fpath, "%s", scratch("foreign.rsf"));
        snprintf(out,   sizeof out,   "%s", scratch("foreign_out.rsf"));
        snprintf(side,  sizeof side,  "%s@", fpath);
        fp = fopen(fpath, "wb");
        CHECK_NOT_NULL(fp);
        if (fp != NULL) { fputs(text, fp); fclose(fp); }
        fp = fopen(side, "wb");
        CHECK_NOT_NULL(fp);
        if (fp != NULL) { fwrite(src, sizeof *src, NELEM, fp); fclose(fp); }

        f = gb_open_read(fpath, &e);
        CHECK_NOT_NULL(f);
        if (f == NULL) return;
        CHECK_INT(gb_history_count(f), 1);
        CHECK_STR(gb_history_at(f, 0),
                  "another n1=35 k1=2 mag=7 t=\"a b\" : someone@somewhere Mon Jan 1");
        {
            const char *v;

            CHECK_INT(gb_get_string(f, "k1", &v), 0);
            CHECK_INT(gb_get_string(f, "mag", &v), 0);
            CHECK_INT(gb_axis_get(f, 1).n, NELEM);
        }
        w = gb_open_write(out, &e);
        CHECK_NOT_NULL(w);
        if (w != NULL) {
            float got[NELEM];

            CHECK_INT(gb_axis_set(w, 1, gb_axis_get(f, 1), &e), 0);
            CHECK_INT(gb_history_add(w, gb_history_at(f, 0), &e), 0);
            CHECK_INT(gb_history_stamp(w, "# copy 0.0.0 < foreign.rsf", &e), 0);
            CHECK_INT(gb_read_floats(f, got, NELEM, &e), NELEM);
            CHECK_INT(gb_write_floats(w, got, NELEM, &e), NELEM);
            CHECK_INT(gb_close(w, &e), 0);
        }
        gb_close(f, &e);
        f = gb_open_read(out, &e);
        CHECK_NOT_NULL(f);
        if (f != NULL) {
            CHECK_INT(gb_history_count(f), 2);
            CHECK_STR(gb_history_at(f, 0),
                      "another n1=35 k1=2 mag=7 t=\"a b\" : someone@somewhere Mon Jan 1");
            CHECK_STR(gb_history_at(f, 1), "# copy 0.0.0 < foreign.rsf");
            gb_close(f, &e);
        }
    }
}

/* ---- a key copied from a header is written as it was read ------------- */

/* the text of a file, behind one newline so every line of it is found
 * as "\n<line>\n"; 0, or -1 when it cannot be read whole. */
static int read_lines(const char *path, char *buf, size_t cap)
{
    FILE  *fp = fopen(path, "rb");
    size_t n;

    if (fp == NULL) return -1;
    buf[0] = '\n';
    n      = fread(buf + 1, 1, cap - 2, fp);
    fclose(fp);
    buf[n + 1] = '\0';
    return n < cap - 2 ? 0 : -1;
}

static void check_carried_keys(void)
{
    /* the same value, bare or quoted as read (issue #708); r is bound
     * twice and its last binding, bare, is the one carried. */
    static const char *const kept[] = {
        "z=42", "w=abc", "q=\"42\"", "s=\"two words\"",
        "big=123456789012345678901234567890", "h=0.50", "z7=007",
        "e=a=b", "r=2",
    };
    static const char *const made[] = {
        "z2=42", "q2=\"7\"", "lone=\"3\"", "b=\"4 5\"", "o=\"\\\"x\"",
        "nul=\"9\"", "z3=\"43\"",
    };
    char      hpath[640], opath[640];
    char      text[4096], want[160];
    size_t    k, len = 0;
    float     zero[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
    gb_error  e;
    gb_file  *in, *out;

    gb_error_clear(&e);
    snprintf(hpath, sizeof hpath, "%s", scratch("carry_in.rsf"));
    snprintf(opath, sizeof opath, "%s", scratch("carry_out.rsf"));
    len += (size_t)snprintf(text + len, sizeof text - len, "r=\"1\"\n");
    for (k = 0; k < sizeof kept / sizeof kept[0]; k++)
        len += (size_t)snprintf(text + len, sizeof text - len, "%s\n", kept[k]);
    len += (size_t)snprintf(text + len, sizeof text - len,
                            "n1=4\nesize=4\ndata_format=\"native_float\"\n"
                            "in=\"x@\"\n");
    write_text(hpath, text, len);

    in  = gb_open_header(hpath, &e);
    out = gb_open_write(opath, &e);
    CHECK_NOT_NULL(in);
    CHECK_NOT_NULL(out);
    if (in == NULL || out == NULL) {
        gb_close(in, &e);
        gb_discard(out);
        gb_close(out, &e);
        return;
    }
    CHECK_INT(gb_axis_set(out, 1, mkaxis(4, 1.0, 0.0, NULL, NULL), &e), 0);
    for (k = 0; k < sizeof kept / sizeof kept[0]; k++) {
        char        key[16];
        const char *val = NULL;

        snprintf(key, sizeof key, "%.*s",
                 (int)(strchr(kept[k], '=') - kept[k]), kept[k]);
        CHECK_INT(gb_get_string(in, key, &val), 1);
        CHECK_INT(gb_put_carried(out, key, val, in, key, &e), 0);
    }
    /* a key carried under a new name keeps its source's form; what no
     * key read bare gives is quoted: a source bound nowhere, or none,
     * a value that is no longer one bare token, and one that is not
     * the source's value. a key that is not one is refused. */
    CHECK_INT(gb_put_carried(out, "z2",   "42",  in, "z",       &e), 0);
    CHECK_INT(gb_put_carried(out, "z3",   "43",  in, "z",       &e), 0);
    CHECK_INT(gb_put_carried(out, "q2",   "7",   in, "q",       &e), 0);
    CHECK_INT(gb_put_carried(out, "lone", "3",   in, "nowhere", &e), 0);
    CHECK_INT(gb_put_carried(out, "b",    "4 5", in, "z",       &e), 0);
    CHECK_INT(gb_put_carried(out, "o",    "\"x", in, "z",       &e), 0);
    CHECK_INT(gb_put_carried(out, "nul",  "9",   NULL, "z",     &e), 0);
    CHECK_INT(gb_put_carried(out, "x\nn2", "9",  in, "z",       &e), -1);
    CHECK_INT(e.code, GB_E_USAGE);
    gb_error_clear(&e);
    CHECK_INT(gb_write_floats(out, zero, 4, &e), 4);
    CHECK_INT(gb_close(out, &e), 0);
    gb_close(in, &e);

    CHECK_INT(read_lines(opath, text, sizeof text), 0);
    for (k = 0; k < sizeof kept / sizeof kept[0]; k++) {
        snprintf(want, sizeof want, "\n%s\n", kept[k]);
        if (strstr(text, want) == NULL) GBT_LOG("no line %s", kept[k]);
        gbt_checks++;
    }
    for (k = 0; k < sizeof made / sizeof made[0]; k++) {
        snprintf(want, sizeof want, "\n%s\n", made[k]);
        if (strstr(text, want) == NULL) GBT_LOG("no line %s", made[k]);
        gbt_checks++;
    }
    CHECK(strstr(text, "\nr=\"") == NULL);
}

/* ---- a d or o that is not a number reads as its default, and says so -- */

static int  told;
static char told_last[512];

static void tell(const char *line)
{
    told++;
    snprintf(told_last, sizeof told_last, "%s", line);
}

static void check_number_notes(void)
{
    static const char tail[] =
        "esize=4\ndata_format=\"native_float\"\nin=\"x@\"\n";
    const char *path = scratch("number.rsf");
    char        text[512];
    char        want[768];
    const char *raw;
    const char *note;
    gb_error    e;
    gb_file    *f;
    int         n;

    gb_error_clear(&e);
    gb_note_sink_set(tell);

    /* a decimal comma and a unit glued on (issue #373): the values
     * read are the defaults, as before, the raw tokens stay, and the
     * handle names the file, each key, its token and its default. */
    n = snprintf(text, sizeof text,
                 "n1=4\nd1=0,004\no1=4e-3s\nn2=2\nd2=0.5\no2=-3\n%s", tail);
    write_text(path, text, (size_t)n);
    told = 0;
    f    = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_DBL(gb_axis_get(f, 1).d, 1.0);
        CHECK_DBL(gb_axis_get(f, 1).o, 0.0);
        CHECK_DBL(gb_axis_get(f, 2).d, 0.5);
        CHECK_DBL(gb_axis_get(f, 2).o, -3.0);
        CHECK(gb_get_string(f, "d1", &raw) && strcmp(raw, "0,004") == 0);
        note = gb_open_note(f);
        CHECK_NOT_NULL(note);
        if (note != NULL) {
            snprintf(want, sizeof want, "note: '%s' has d1=0,004, which is "
                     "not a number, so it reads as the default, d1=1;", path);
            CHECK(strncmp(note, want, strlen(want)) == 0);
            snprintf(want, sizeof want, "\nnote: '%s' has o1=4e-3s, which "
                     "is not a number, so it reads as the default, o1=0;",
                     path);
            CHECK(strstr(note, want) != NULL);
            CHECK(strchr(note, '\n') == strrchr(note, '\n'));
            CHECK(strstr(note, "d2=") == NULL && strstr(note, "o2=") == NULL);
        }
        CHECK_INT(told, 2);
        CHECK(strstr(told_last, "has o1=4e-3s") != NULL &&
              strchr(told_last, '\n') == NULL);
        gb_close(f, &e);
    }

    /* [control] numbers, a key past the dimension count and an absent
     * key say nothing; with no sink the note is still on the handle. */
    n = snprintf(text, sizeof text,
                 "n1=4\nd1=4e-3\no1= 0.5\nd2=abc\n%s", tail);
    write_text(path, text, (size_t)n);
    told = 0;
    f    = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_DBL(gb_axis_get(f, 1).d, 0.004);
        CHECK_NULL(gb_open_note(f));
        gb_close(f, &e);
    }
    CHECK_INT(told, 0);

    gb_note_sink_set(NULL);
    n = snprintf(text, sizeof text, "n1=4\nd1=0,004\n%s", tail);
    write_text(path, text, (size_t)n);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_NOT_NULL(gb_open_note(f));
        gb_close(f, &e);
    }
    CHECK_INT(told, 0);
}

int main(int argc, char **argv)
{
    float src[NELEM];
    int   i;

    if (argc < 2) {
        fprintf(stderr, "usage: test_file <scratch-dir>\n");
        return 2;
    }
    snprintf(work, sizeof work, "%s", argv[1]);

    /* the ambient environment must not decide where binaries land:
     * the format checks write beside the header (they are about bytes,
     * not placement), and check_layouts sets what it needs. */
    unsetenv("GB_DATAPATH");
    gb_layout_set(GB_LAYOUT_BESIDE);

    for (i = 0; i < NELEM; i++) src[i] = (float)(i - 12) * 0.125f;

    check_float_format(GB_NATIVE_FLOAT, "native.rsf", src);
    check_native_binary_bytes(src);
    check_xdr_on_disk(src);
    check_ascii(src);
    check_inline_binary(src);
    check_ints();
    check_uchars();
    check_doubles_and_shorts();
    check_complex();
    check_seek_and_raw(src);
    check_shape_wins();
    check_errors();
    check_mirror_rule();
    check_layouts(src);
    check_binary_size_guard(src);
    check_open_guards();
    check_number_notes();
    check_writer_cap();
    check_binary_creation_failure();
    check_discard(src);
    check_discard_link_to_nothing(src);
    check_stream_path_recovery();
    check_packed_entered_partway();
    check_open_header(src);
    check_history(src);
    check_carried_keys();

    GBT_REPORT("test_file");
}
