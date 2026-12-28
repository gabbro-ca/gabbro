/* the in tool: Report the shape, format, and size of a file.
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
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

/* the default report is laid out to line up with the reference tool's,
 * column for column, because the Phase 1 exit criterion in PLAN.md
 * sect. 8 is agreement with it across the whole corpus, and a literal
 * diff is a stronger check than a prose claim. the layout was measured
 * from program output, not read from source; see
 * scripts/probe_m8r_tools.py.
 *
 * the axis fields start at these absolute columns. an absent d or o is
 * reported as ? rather than as its default, because "not stated" and
 * "stated to be 1" are different facts about a file. */
#define COL_D     19
#define COL_O     34
#define COL_LABEL 48

/* pad from the current column out to `to`. a field that has already
 * overrun its column still gets one space, so that an unusually long
 * value degrades the alignment instead of running two fields together. */
static int pad_to(int at, int to)
{
    if (at >= to) {
        fputc(' ', stdout);
        return at + 1;
    }
    while (at < to) {
        fputc(' ', stdout);
        at++;
    }
    return at;
}

/* an axis value as the header holds it, every digit, laid out
 * positionally (ADR 0006 as amended 2026-09-03): 0.0000001, never
 * 1e-07, and 512345.67 rather than the 512346 a six-digit %g would
 * show. the reference tool prints "?" for an infinity, and so do we;
 * the phase 1 parity is on values, not bytes (scripts/parity_in.py).
 * --json reports the stored token instead, exact. */
static void axis_num(char *buf, size_t cap, const char *tok)
{
    double v;

    if (tok == NULL) {
        snprintf(buf, cap, "?");
    } else if (gb_parse_double(tok, &v)) {
        if (isinf(v))                            snprintf(buf, cap, "?");
        else if (gb_fmt_double(buf, cap, v) < 0) snprintf(buf, cap, "%s", tok);
    } else {
        snprintf(buf, cap, "%s", tok);
    }
}

static const char *type_name(gb_format fmt)
{
    switch (fmt) {
    case GB_NATIVE_FLOAT:
    case GB_ASCII_FLOAT:
    case GB_XDR_FLOAT:      return "float";
    case GB_NATIVE_COMPLEX: return "complex";
    case GB_NATIVE_INT:     return "int";
    case GB_NATIVE_UCHAR:   return "uchar";
    case GB_NATIVE_DOUBLE:  return "double";
    case GB_NATIVE_SHORT:   return "short";
    case GB_FORMAT_UNKNOWN: break;
    }
    return "unknown";
}

static const char *form_name(gb_format fmt)
{
    switch (fmt) {
    case GB_ASCII_FLOAT: return "ascii";
    case GB_XDR_FLOAT:   return "xdr";
    default:             return "native";
    }
}

/* the raw header token, so that a value is echoed exactly as the file
 * states it rather than reformatted through a double. */
static const char *axis_token(const gb_file *f, const char *stem, int i)
{
    char        key[16];
    const char *v;

    snprintf(key, sizeof key, "%s%d", stem, i);
    return gb_get_string(f, key, &v) ? v : NULL;
}

static void report_text(gb_file *f, const char *name)
{
    int         nd = gb_ndim(f);
    int         i;
    const char *in_val;
    gb_format   fmt = gb_format_get(f);
    int64_t     nelem = gb_size(f);

    printf("%s:\n", name);

    if (gb_get_string(f, "in", &in_val))
        printf("    in=\"%s\"\n", in_val);

    /* an ascii binary has no fixed element width, and the reference
     * tool reports that as esize=0 rather than as the header's claim. */
    printf("    esize=%zu type=%s form=%s \n",
           (fmt == GB_ASCII_FLOAT) ? (size_t)0 : gb_esize(f),
           type_name(fmt), form_name(fmt));

    for (i = 1; i <= nd; i++) {
        const char *l = axis_token(f, "label", i);
        const char *u = axis_token(f, "unit", i);
        char        d[GB_NUM_MAX];
        char        o[GB_NUM_MAX];
        int         at;

        axis_num(d, sizeof d, axis_token(f, "d", i));
        axis_num(o, sizeof o, axis_token(f, "o", i));

        at  = printf("    n%d=%d", i, gb_axis_get(f, i).n);
        at  = pad_to(at, COL_D);
        at += printf("d%d=%s", i, d);
        at  = pad_to(at, COL_O);
        at += printf("o%d=%s", i, o);
        at  = pad_to(at, COL_LABEL);

        if (l != NULL) printf("label%d=\"%s\" ", i, l);
        if (u != NULL) printf("unit%d=\"%s\" ", i, u);
        fputc('\n', stdout);
    }

    /* the free keys after the axes, one per line, each as its last
     * binding, the one a reader takes: a number bare, anything else
     * quoted, as put writes them (issue #283). */
    for (i = 0; i < gb_key_count(f); i++) {
        const char *key = gb_key_at(f, i);
        const char *val;
        double      v;

        if (gb_is_own_key(key) || !gb_get_string(f, key, &val)) continue;
        if (gb_parse_double(val, &v)) printf("    %s=%s\n", key, val);
        else                          printf("    %s=\"%s\"\n", key, val);
    }

    if (fmt == GB_ASCII_FLOAT || nelem > INT64_MAX / (int64_t)gb_esize(f)) {
        printf("\t%lld elements\n", (long long)nelem);
    } else {
        printf("\t%lld elements %lld bytes\n",
               (long long)nelem, (long long)nelem * (long long)gb_esize(f));
    }
}

/* the length of the well-formed utf-8 sequence starting at s (2 to 4
 * bytes, no overlong form, no surrogate, at most U+10FFFF), or 0 when
 * the byte does not start one. */
static int utf8_len(const unsigned char *s)
{
    int n, i;

    if      (s[0] >= 0xc2 && s[0] <= 0xdf) n = 2;
    else if (s[0] >= 0xe0 && s[0] <= 0xef) n = 3;
    else if (s[0] >= 0xf0 && s[0] <= 0xf4) n = 4;
    else return 0;
    for (i = 1; i < n; i++)
        if ((s[i] & 0xc0) != 0x80) return 0;
    if (n == 3 && s[0] == 0xe0 && s[1] < 0xa0) return 0;    /* overlong  */
    if (n == 3 && s[0] == 0xed && s[1] >= 0xa0) return 0;   /* surrogate */
    if (n == 4 && s[0] == 0xf0 && s[1] < 0x90) return 0;    /* overlong  */
    if (n == 4 && s[0] == 0xf4 && s[1] >= 0x90) return 0;   /* > 10FFFF  */
    return n;
}

/* a header value is bytes; json is utf-8. a well-formed sequence
 * passes through, and any other byte above 0x7f (a latin-1 label)
 * goes out as \u00xx, which names the byte and parses everywhere. */
static void json_str(const char *s)
{
    const unsigned char *p = (const unsigned char *)s;

    fputc('"', stdout);
    for (; *p != '\0'; p++) {
        switch (*p) {
        case '"':  fputs("\\\"", stdout); break;
        case '\\': fputs("\\\\", stdout); break;
        case '\n': fputs("\\n",  stdout); break;
        case '\t': fputs("\\t",  stdout); break;
        default:
            if (*p < 0x20) {
                printf("\\u%04x", (unsigned)*p);
            } else if (*p >= 0x80) {
                int n = utf8_len(p);

                if (n == 0) {
                    printf("\\u%04x", (unsigned)*p);
                } else {
                    fwrite(p, 1, (size_t)n, stdout);
                    p += n - 1;
                }
            } else {
                fputc(*p, stdout);
            }
        }
    }
    fputc('"', stdout);
}

/* json has no inf, no nan, and no tolerance for a bare token like abc.
 * a header value is arbitrary text, so emitting it raw produces output
 * a strict parser rejects. anything that is not a json number is
 * emitted as a string instead: always valid, and lossless, which
 * `null` would not be. found by the property suite, which generates
 * the non-finite axis values ADR 0006 says the writer may produce. */
static int is_json_number(const char *s)
{
    const char *p = s;

    if (*p == '-') p++;
    if (*p == '0') {
        p++;
    } else if (*p >= '1' && *p <= '9') {
        while (*p >= '0' && *p <= '9') p++;
    } else {
        return 0;
    }
    if (*p == '.') {
        p++;
        if (!(*p >= '0' && *p <= '9')) return 0;
        while (*p >= '0' && *p <= '9') p++;
    }
    if (*p == 'e' || *p == 'E') {
        p++;
        if (*p == '+' || *p == '-') p++;
        if (!(*p >= '0' && *p <= '9')) return 0;
        while (*p >= '0' && *p <= '9') p++;
    }
    return *p == '\0';
}

/* a json integer -0 is not a signed zero to most parsers: json.loads
 * reads it as the int 0 and the sign is gone, while -0.0 reads back
 * signed. the header token tells the two apart and ADR 0006 says we
 * report what was stored, so the fractional form goes out instead.
 * this is the same negative zero the python writer lost in int(-0.0),
 * one layer further out, and the cross-check cannot see it because
 * |0 - (-0.0)| is 0 under any tolerance. */
static int is_neg_zero_int(const char *s)
{
    const char *p = s;

    if (*p != '-') return 0;
    for (p++; *p == '0'; p++) ;
    return *p == '\0' && p != s + 1;
}

static void json_num(const char *tok)
{
    if      (!is_json_number(tok)) json_str(tok);
    else if (is_neg_zero_int(tok)) fputs("-0.0", stdout);
    else                           fputs(tok, stdout);
}

static void report_json(gb_file *f, const char *name)
{
    int         nd = gb_ndim(f);
    int         i, first;
    const char *in_val;
    gb_format   fmt   = gb_format_get(f);
    int64_t     nelem = gb_size(f);

    fputs("{\"schema\":\"" GB_SCHEMA("in") "\",\"file\":", stdout);
    json_str(name);
    fputs(",\"in\":", stdout);
    if (gb_get_string(f, "in", &in_val)) json_str(in_val);
    else                                 fputs("null", stdout);

    printf(",\"data_format\":\"%s\",\"type\":\"%s\",\"form\":\"%s\"",
           gb_format_name(fmt), type_name(fmt), form_name(fmt));
    printf(",\"esize\":%zu", (fmt == GB_ASCII_FLOAT) ? (size_t)0 : gb_esize(f));
    printf(",\"ndim\":%d,\"elements\":%lld", nd, (long long)nelem);
    if (fmt != GB_ASCII_FLOAT && nelem <= INT64_MAX / (int64_t)gb_esize(f))
        printf(",\"bytes\":%lld",
               (long long)nelem * (long long)gb_esize(f));

    fputs(",\"axes\":[", stdout);
    for (i = 1; i <= nd; i++) {
        gb_axis     ax = gb_axis_get(f, i);
        const char *d  = axis_token(f, "d", i);
        const char *o  = axis_token(f, "o", i);

        if (i > 1) fputc(',', stdout);
        printf("{\"n\":%d", ax.n);
        if (d != NULL) { fputs(",\"d\":", stdout); json_num(d); }
        if (o != NULL) { fputs(",\"o\":", stdout); json_num(o); }
        if (ax.label != NULL) { fputs(",\"label\":", stdout); json_str(ax.label); }
        if (ax.unit  != NULL) { fputs(",\"unit\":",  stdout); json_str(ax.unit);  }
        fputc('}', stdout);
    }

    /* the free keys and the history, under the names the store's
     * report gives them (the python package's io/info.py), so one reader
     * serves both (issue #283). a key is reported as its last
     * binding, the one a reader takes. */
    fputs("],\"keys\":{", stdout);
    for (i = 0, first = 1; i < gb_key_count(f); i++) {
        const char *key = gb_key_at(f, i);
        const char *val;

        if (gb_is_own_key(key) || !gb_get_string(f, key, &val)) continue;
        if (!first) fputc(',', stdout);
        first = 0;
        json_str(key);
        fputc(':', stdout);
        json_str(val);
    }
    fputs("},\"history\":[", stdout);
    for (i = 0; i < gb_history_count(f); i++) {
        if (i > 0) fputc(',', stdout);
        json_str(gb_history_at(f, i));
    }
    fputs("]}\n", stdout);
}

/* a file whose binary has gone missing is still worth describing: the
 * header says where it expected to find one, which is most of what a
 * person needs in order to work out what happened. so the report goes
 * out first and the complaint follows on stderr, and the exit status
 * still says the file is not usable. */
static int check_binary(gb_file *f, const char *name)
{
    const char *pay  = gb_binary_path(f);
    const char *kind = NULL;
    struct stat st;
    int64_t     have;
    int64_t     want;

    /* the two streams are buffered independently, so without this the
     * complaint can surface above the report it is complaining about. */
    fflush(stdout);

    have = gb_binary_bytes(f);
    if (have < 0) {
        /* a packed binary on a pipe cannot be measured; one in a file
         * can, and is held to the header like a binary beside it. */
        if (pay == NULL) return 0;
        fprintf(stderr, "in: %s: cannot read binary '%s'\n", name, pay);
        return 1;
    }

    /* a name that holds no file is said to be what it is, in the
     * words every reader uses (binary_misfit in src/libgb/file.c): a
     * directory whatever its size and the format, a device or a
     * named pipe where it would be refused for its size. */
    if (pay != NULL && stat(pay, &st) == 0) {
        const int sized = gb_format_get(f) != GB_ASCII_FLOAT &&
                          gb_size(f) != 0;

        if (S_ISDIR(st.st_mode))
            kind = "a directory";
        else if (sized && (S_ISCHR(st.st_mode) || S_ISBLK(st.st_mode)))
            kind = "a device";
        else if (sized && S_ISFIFO(st.st_mode))
            kind = "a named pipe";
    }
    if (kind != NULL) {
        fprintf(stderr, "in: %s: in= names %s, not a file (%s)\n", name,
                kind, pay);
        return 1;
    }

    /* an ascii header's bytes are not held to int64 at open, so the
     * product is taken only for a binary that has a width. */
    if (gb_format_get(f) == GB_ASCII_FLOAT) return 0;
    want = gb_size(f) * (int64_t)gb_esize(f);
    if (have != want) {
        fprintf(stderr,
                "in: %s: %s holds %lld bytes, header declares %lld\n",
                name, pay != NULL ? pay : "the packed binary",
                (long long)have, (long long)want);
        return 1;
    }
    return 0;
}

/* the report goes to the file output= names from the first input
 * that opens, so a call whose inputs all fail leaves no file. */
static int begin(const char **out)
{
    gb_error e;

    gb_error_clear(&e);
    if (gbcli_report_begin(*out, &e) != 0) return gbcli_fail("in", &e);
    *out = NULL;
    return 0;
}

/* the rest of a pipe on stdin is read to its end before the exit: the
 * report needs only the header, and a writer still sending the binary
 * was killed by SIGPIPE when this exited, which a shell's pipefail
 * turned into the pipeline's status (issue #583). a file or a terminal
 * on stdin is left alone. */
static void drain_pipe(void)
{
    struct stat st;
    char        buf[65536];

    if (fstat(STDIN_FILENO, &st) != 0) return;
    if (!S_ISFIFO(st.st_mode) && !S_ISSOCK(st.st_mode)) return;
    for (;;) {
        ssize_t r = read(STDIN_FILENO, buf, sizeof buf);

        if (r > 0) continue;
        if (r < 0 && errno == EINTR) continue;
        break;
    }
}

static int report(const char *path, int as_json, const char **out)
{
    gb_error    e;
    gb_file    *f;
    const char *name = (path != NULL) ? path : "in";
    int         rc;

    gb_error_clear(&e);

    /* the header alone is what the report needs; opening the binary
     * would turn a describable broken file into no output at all. */
    f = gb_open_header(path, &e);
    if (f == NULL) return gbcli_fail("in", &e);
    if (begin(out) != 0) {
        gb_close(f, &e);
        return 1;
    }

    if (as_json) report_json(f, name);
    else         report_text(f, name);

    rc = check_binary(f, name);
    if (path == NULL) drain_pipe();
    gb_close(f, &e);
    return rc;
}

/* a zarr chunkstore: a directory with the v3 metadata document at
 * its root (docs/specs/chunkstore-v1.md). */
static int is_zarr_store(const char *path)
{
    struct stat st;
    char        probe[4096];

    if (stat(path, &st) != 0 || !S_ISDIR(st.st_mode)) return 0;
    snprintf(probe, sizeof probe, "%s/zarr.json", path);
    return access(probe, R_OK) == 0;
}

int gb_tool_in(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    const char *out;
    int         rc = 0;
    int         as_json;
    int         n;
    int         i;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("in"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("in", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("in"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("in %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("in"), a.help);
        gbcli_free(&a);
        return a.help ? 0 : 1;
    }

    if (gbcli_report_output(&a, 0, &out, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("in", &e);
    }
    as_json = gbcli_bool(&a, "json", 0);
    n       = gbcli_ninput(&a);
    for (i = 0; i < n; i++) {
        const char *in = gbcli_input(&a, i);

        /* a chunkstore is a directory, and the same question gets
         * the same shape of answer: the python side renders it
         * (io.info) as a child, so a mixed list keeps going. */
        if (in != NULL && is_zarr_store(in)) {
            char *v[3];
            int   m = 0;

            if (as_json) v[m++] = (char *)"--json";
            v[m++] = (char *)in;
            /* the child writes the same stream; flush so a mixed
             * listing comes out in argument order. */
            if (begin(&out) != 0) { rc = 1; continue; }
            fflush(stdout);
            if (gbcli_run_python("io.info", m, v) != 0) rc = 1;
            continue;
        }
        if (report(in, as_json, &out) != 0) rc = 1;
    }

    gbcli_free(&a);
    return rc;
}
