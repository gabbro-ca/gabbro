/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 * Decision:   docs/adr/0006-rsf-output-compatibility.md
 */
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "gb/file.h"
#include "gbtest.h"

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

    /* reading past the payload is a short count, not an error. */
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

/* ---- payload byte identity ------------------------------------------- */

static void check_native_payload_bytes(const float *src)
{
    const char *path = scratch("bytes.rsf");
    char        side[640];
    FILE       *fp;
    float       raw[NELEM];
    size_t      got;

    write_floats(path, GB_NATIVE_FLOAT, src);
    snprintf(side, sizeof side, "%s@", path);

    /* ADR 0006 level one: for a native format the payload is exactly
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

/* ---- inline payload in a single stream -------------------------------- */

static void check_inline_payload(const float *src)
{
    const char *path = scratch("inline.rsf");
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];
    FILE       *fp;
    int         saved;

    gb_error_clear(&e);

    /* gb_open_write(null) writes the header and the payload into one
     * stream, separated by the three-byte marker. redirect stdout so
     * the test can capture it. */
    fflush(stdout);
    saved = dup(fileno(stdout));
    CHECK(saved >= 0);
    fp = freopen(path, "wb", stdout);
    CHECK_NOT_NULL(fp);

    f = gb_open_write(NULL, &e);
    if (f != NULL) {
        gb_axis_set(f, 1, mkaxis(NX, 0.004, 0.0, NULL, NULL), &e);
        gb_axis_set(f, 2, mkaxis(NY, 1.0, 0.0, NULL, NULL), &e);
        gb_write_floats(f, src, NELEM, &e);
        gb_close(f, &e);
    }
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
    CHECK_NULL(gb_payload_path(f));
    CHECK(gb_payload_offset(f) > 0);
    CHECK_INT(gb_size(f), NELEM);

    memset(got, 0, sizeof got);
    CHECK_INT(gb_read_floats(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);

    /* an inline payload is still seekable when the stream is a file. */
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
    CHECK_INT(gb_payload_bytes(f), NELEM * 8);
    CHECK_INT(gb_read_complex(f, got, NELEM, &e), NELEM);
    CHECK(memcmp(got, src, sizeof got) == 0);
    CHECK_INT(gb_close(f, &e), 0);
}

/* ---- xdr is byte-swapped on disk, native in memory --------------------- */

static void check_xdr_on_disk(const float *src)
{
    const char *path = scratch("xdr.rsf");
    char        side[640];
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
    char        side[640];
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

    /* raw io moves payload bytes without interpreting them, which is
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

/* ---- $DATAPATH redirects the sidecar ------------------------------------ */

static void check_datapath(const float *src)
{
    const char *path = scratch("dp.rsf");
    char        dir[640];
    char        back[4096];
    char        real[4096];
    char        side[4112];
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];
    const char *sv;
    FILE       *fp;

    gb_error_clear(&e);
    snprintf(dir, sizeof dir, "%s/dp", work);
    mkdir(dir, 0777);
    setenv("DATAPATH", dir, 1);

    write_floats(path, GB_NATIVE_FLOAT, src);

    /* in= must come out absolute even when $DATAPATH is relative: a
     * relative in= is resolved against the header's directory on read,
     * but a relative $DATAPATH is relative to the writer's working
     * directory, and those are different places. `dir` here is relative
     * whenever the scratch path is, which is what makes this bite.
     *
     * chdir+getcwd rather than realpath, which the first real ci run
     * rejected twice on linux: glibc's fortified realpath aborts the
     * process unless the destination holds PATH_MAX bytes, and its
     * declaration is dropped under a strict -std=c99 in the debug
     * configuration. getcwd is plain posix and answers the same
     * question. */
    if (getcwd(back, sizeof back) == NULL || chdir(dir) != 0) {
        GBT_LOG("cannot resolve %s", dir);
        unsetenv("DATAPATH");
        return;
    }
    if (getcwd(real, sizeof real) == NULL || chdir(back) != 0) {
        GBT_LOG("cannot return from %s", dir);
        unsetenv("DATAPATH");
        return;
    }
    snprintf(side, sizeof side, "%s/dp.rsf@", real);
    CHECK(side[0] == '/');

    fp = fopen(side, "rb");
    CHECK_NOT_NULL(fp);
    if (fp != NULL) fclose(fp);

    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_get_string(f, "in", &sv), 1);
        CHECK_STR(sv, side);
        CHECK_STR(gb_payload_path(f), side);
        CHECK_INT(gb_read_floats(f, got, NELEM, &e), NELEM);
        CHECK(memcmp(got, src, sizeof got) == 0);
        CHECK_INT(gb_close(f, &e), 0);
    }

    unsetenv("DATAPATH");
}

/* ---- header-only open --------------------------------------------------- */

static void check_open_header(const float *src)
{
    const char *path = scratch("hdronly.rsf");
    char        side[640];
    gb_error    e;
    gb_file    *f;
    float       got[NELEM];

    gb_error_clear(&e);
    write_floats(path, GB_NATIVE_FLOAT, src);
    snprintf(side, sizeof side, "%s@", path);

    /* with the payload present it behaves like a read handle for every
     * question about metadata, and can size the payload without having
     * opened it. */
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_ndim(f), 2);
    CHECK_INT(gb_size(f), NELEM);
    CHECK_STR(gb_payload_path(f), side);
    CHECK_INT(gb_payload_bytes(f), NELEM * 4);
    CHECK_INT(gb_axis_get(f, 1).n, NX);

    /* but it is not a data handle. */
    CHECK_INT(gb_read_floats(f, got, 1, &e), -1);
    CHECK_INT(e.code, GB_E_IO);
    gb_error_clear(&e);
    CHECK_INT(gb_close(f, &e), 0);

    /* with the payload gone the header still opens, which is the whole
     * point: a broken file can be described instead of only refused. */
    CHECK_INT(remove(side), 0);
    f = gb_open_header(path, &e);
    CHECK_NOT_NULL(f);
    if (f != NULL) {
        CHECK_INT(gb_ndim(f), 2);
        CHECK_INT(gb_size(f), NELEM);
        CHECK_INT(gb_payload_bytes(f), -1);
        CHECK_INT(gb_close(f, &e), 0);
    }

    /* an ordinary read open still refuses it. */
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_IO);
    gb_error_clear(&e);
}

/* ---- a payload the wrong size fails the open ---------------------------- */

static void check_payload_size_guard(const float *src)
{
    const char *path = scratch("sized.rsf");
    char        side[640];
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
     * data-reading tool accepted it, so dd and cp propagated a payload
     * shorter than its own header claims and exited 0. */
    CHECK_INT(truncate(side, NELEM * 2), 0);
    f = gb_open_read(path, &e);
    CHECK_NULL(f);
    CHECK_INT(e.code, GB_E_FORMAT);
    CHECK(strstr(gb_error_msg(&e), "declares") != NULL);
    gb_error_clear(&e);

    /* oversized is exactly as wrong: those bytes belong to no element.
     * restore the full payload first, then append one extra element. */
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
        CHECK(gb_payload_bytes(f) != gb_size(f) * (int64_t)gb_esize(f));
        CHECK_INT(gb_close(f, &e), 0);
    }

    /* an inline payload in a seekable stream is measurable too. */
    {
        const char *ipath = scratch("sized_inline.rsf");
        struct stat st;
        int         saved;

        fflush(stdout);
        saved = dup(fileno(stdout));
        CHECK(saved >= 0);
        fp = freopen(ipath, "wb", stdout);
        CHECK_NOT_NULL(fp);
        f = gb_open_write(NULL, &e);
        if (f != NULL) {
            gb_axis_set(f, 1, mkaxis(NX, 0.004, 0.0, NULL, NULL), &e);
            gb_axis_set(f, 2, mkaxis(NY, 1.0, 0.0, NULL, NULL), &e);
            gb_write_floats(f, src, NELEM, &e);
            gb_close(f, &e);
        }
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

    /* a header in its own directory naming its sidecar relatively. read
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
    CHECK_INT(gb_history_stamp(f, "# three 0.0.0 c:3 < y.rsf", &e), 0);
    CHECK_INT(gb_write_floats(f, src, NELEM, &e), NELEM);
    /* the header is out: history is frozen with the keys. */
    CHECK_INT(gb_history_add(f, "# late", &e), -1);
    CHECK_INT(e.code, GB_E_USAGE);
    gb_error_clear(&e);
    CHECK_INT(gb_close(f, &e), 0);

    /* the reader keeps every line, inherited and stamp alike, in
     * emission order, and none of them binds a key. */
    f = gb_open_read(path, &e);
    CHECK_NOT_NULL(f);
    if (f == NULL) return;
    CHECK_INT(gb_history_count(f), 3);
    CHECK_STR(gb_history_at(f, 0), "# one 0.0.0 a:1");
    CHECK_STR(gb_history_at(f, 1), "# two 0.0.0 b:2 < x.rsf");
    CHECK_STR(gb_history_at(f, 2), "# three 0.0.0 c:3 < y.rsf");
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

    /* the ambient environment must not decide where payloads land:
     * every case below sets $DATAPATH deliberately or not at all. */
    unsetenv("DATAPATH");

    for (i = 0; i < NELEM; i++) src[i] = (float)(i - 12) * 0.125f;

    check_float_format(GB_NATIVE_FLOAT, "native.rsf", src);
    check_native_payload_bytes(src);
    check_xdr_on_disk(src);
    check_ascii(src);
    check_inline_payload(src);
    check_ints();
    check_uchars();
    check_complex();
    check_seek_and_raw(src);
    check_shape_wins();
    check_errors();
    check_datapath(src);
    check_payload_size_guard(src);
    check_stream_path_recovery();
    check_open_header(src);
    check_history(src);

    GBT_REPORT("test_file");
}
