/* the attr tool: Report statistics over the values in a file.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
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
#include <string.h>

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 4096

typedef struct {
    int64_t n;              /* elements seen                         */
    int64_t nonzero;
    double  sum;            /* of the scalar value or the amplitude  */
    double  sumsq;
    double  mean;           /* running mean, after welford (1962)    */
    double  m2;             /* squared deviations from that mean     */
    double  vmin, vmax;     /* scalar data                           */
    int64_t imin, imax;
    int     complex;
    double  re_min, re_max; /* complex: extremes by real part        */
    double  im_min, im_max; /* and by imaginary part                 */
    double  re_at_min_re, im_at_min_re;
    double  re_at_max_re, im_at_max_re;
    double  re_at_min_im, im_at_min_im;
    double  re_at_max_im, im_at_max_im;
    int64_t i_re_min, i_re_max, i_im_min, i_im_max;
} stats;

static void stats_init(stats *s, int is_complex)
{
    memset(s, 0, sizeof *s);
    s->complex = is_complex;
}

/* welford's (1962) update of the running mean and of the sum of
 * squared deviations from it, before n counts the value. a sum of
 * squares less n times the squared mean cancels to nothing when the
 * mean is large against the spread; this does not. */
static void feed_moments(stats *s, double v)
{
    double dx = v - s->mean;

    s->mean += dx / (double)(s->n + 1);
    s->m2   += dx * (v - s->mean);
}

static void feed_scalar(stats *s, double v)
{
    if (s->n == 0 || v < s->vmin) { s->vmin = v; s->imin = s->n; }
    if (s->n == 0 || v > s->vmax) { s->vmax = v; s->imax = s->n; }
    s->sum   += v;
    s->sumsq += v * v;
    feed_moments(s, v);
    if (v != 0.0) s->nonzero++;
    s->n++;
}

static void feed_complex(stats *s, double re, double im)
{
    double amp = sqrt(re * re + im * im);

    if (s->n == 0 || re < s->re_min) {
        s->re_min = re; s->re_at_min_re = re; s->im_at_min_re = im;
        s->i_re_min = s->n;
    }
    if (s->n == 0 || re > s->re_max) {
        s->re_max = re; s->re_at_max_re = re; s->im_at_max_re = im;
        s->i_re_max = s->n;
    }
    if (s->n == 0 || im < s->im_min) {
        s->im_min = im; s->re_at_min_im = re; s->im_at_min_im = im;
        s->i_im_min = s->n;
    }
    if (s->n == 0 || im > s->im_max) {
        s->im_max = im; s->re_at_max_im = re; s->im_at_max_im = im;
        s->i_im_max = s->n;
    }
    s->sum   += amp;
    s->sumsq += amp * amp;
    feed_moments(s, amp);
    if (re != 0.0 || im != 0.0) s->nonzero++;
    s->n++;
}

static double st_rms (const stats *s) { return sqrt(s->sumsq / (double)s->n); }
static double st_mean(const stats *s) { return s->sum / (double)s->n; }
static double st_norm(const stats *s) { return sqrt(s->sumsq); }

/* the sample variance, dividing by n-1, which is what the reference
 * tool reports and what anyone comparing the two will expect. */
static double st_var(const stats *s)
{
    if (s->n < 2) return 0.0;
    return s->m2 / (double)(s->n - 1);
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

static int collect(gb_file *f, stats *s, gb_error *err)
{
    gb_format fmt  = gb_format_get(f);
    int64_t   left = gb_size(f);
    ssize_t   more;

    stats_init(s, fmt == GB_NATIVE_COMPLEX);

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream and a long one are both
     * found here, and neither is reported as if it were whole. */
    while (left > 0) {
        size_t  want = left > CHUNK ? CHUNK : (size_t)left;
        ssize_t got;
        ssize_t i;

        if (fmt == GB_NATIVE_COMPLEX) {
            gb_complex buf[CHUNK];

            got = gb_read_complex(f, buf, want, err);
            if (got < 0) return -1;
            for (i = 0; i < got; i++)
                feed_complex(s, (double)buf[i].re, (double)buf[i].im);
        } else if (fmt == GB_NATIVE_INT) {
            int32_t buf[CHUNK];

            got = gb_read_ints(f, buf, want, err);
            if (got < 0) return -1;
            for (i = 0; i < got; i++) feed_scalar(s, (double)buf[i]);
        } else if (fmt == GB_NATIVE_SHORT) {
            int16_t buf[CHUNK];

            got = gb_read_shorts(f, buf, want, err);
            if (got < 0) return -1;
            for (i = 0; i < got; i++) feed_scalar(s, (double)buf[i]);
        } else if (fmt == GB_NATIVE_UCHAR) {
            uint8_t buf[CHUNK];

            got = gb_read_uchars(f, buf, want, err);
            if (got < 0) return -1;
            for (i = 0; i < got; i++) feed_scalar(s, (double)buf[i]);
        } else if (fmt == GB_NATIVE_DOUBLE) {
            double buf[CHUNK];

            got = gb_read_doubles(f, buf, want, err);
            if (got < 0) return -1;
            for (i = 0; i < got; i++) feed_scalar(s, buf[i]);
        } else {
            float buf[CHUNK];

            got = gb_read_floats(f, buf, want, err);
            if (got < 0) return -1;
            for (i = 0; i < got; i++) feed_scalar(s, (double)buf[i]);
        }
        if ((size_t)got < want)
            return gb_error_set(err, GB_E_FORMAT, "the input ended early");
        left -= got;
    }
    more = read_one(f, fmt, err);
    if (more < 0) return -1;
    if (more > 0)
        return gb_error_set(err, GB_E_FORMAT,
                            "the input holds more than the header declares");
    return 0;
}

static void print_at(gb_file *f, int64_t pos)
{
    int idx[GB_MAX_DIM];
    int nd = gb_ndim(f);
    int i;

    gb_unravel(f, pos, idx, nd);
    fputs(" at", stdout);
    for (i = 0; i < nd; i++) printf(" %d", idx[i]);
}

/* every number this tool prints goes through the header formatter,
 * positional, never an exponent (ADR 0006 as amended 2026-09-03).
 * --json carries the full double; the text summary, being for a
 * human, stops at the nine digits a float32 needs, which is what
 * the data holds. ruled 2026-09-03 and easy to reverse: swap num()
 * for num_full() in report_text and report_one. */
static const char *num_full(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static const char *num(char *buf, double v)
{
    if (gb_fmt_float(buf, GB_NUM_MAX, (float)v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static void report_text(gb_file *f, const stats *s)
{
    char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

    printf("%9s = %s\n", "rms",      num(b1, st_rms(s)));
    printf("%9s = %s\n", "mean",     num(b1, st_mean(s)));
    printf("%9s = %s\n", "2-norm",   num(b1, st_norm(s)));
    printf("%9s = %s\n", "variance", num(b1, st_var(s)));
    printf("%9s = %s\n", "std dev",  num(b1, sqrt(st_var(s))));

    if (s->complex) {
        printf("%9s = (%s,%s)", "max real", num(b1, s->re_at_max_re), num(b2, s->im_at_max_re));
        print_at(f, s->i_re_max); fputc('\n', stdout);
        printf("%9s = (%s,%s)", "max imag", num(b1, s->re_at_max_im), num(b2, s->im_at_max_im));
        print_at(f, s->i_im_max); fputc('\n', stdout);
        printf("%9s = (%s,%s)", "min real", num(b1, s->re_at_min_re), num(b2, s->im_at_min_re));
        print_at(f, s->i_re_min); fputc('\n', stdout);
        printf("%9s = (%s,%s)", "min imag", num(b1, s->re_at_min_im), num(b2, s->im_at_min_im));
        print_at(f, s->i_im_min); fputc('\n', stdout);
    } else {
        printf("%9s = %s", "max", num(b1, s->vmax));
        print_at(f, s->imax); fputc('\n', stdout);
        printf("%9s = %s", "min", num(b1, s->vmin));
        print_at(f, s->imin); fputc('\n', stdout);
    }

    printf("%9s = %lld\n", "nonzero", (long long)s->nonzero);
    printf("%9s = %lld\n", "total",   (long long)s->n);
}

/* a number for the json report: a non-finite one as the strings
 * "nan", "inf" and "-inf", since json has no such numbers; bare nan
 * and inf made the whole report unparseable (issue #599), and null
 * would lose which it was. */
static const char *json_num(char *buf, double v)
{
    if (isnan(v)) return "\"nan\"";
    if (isinf(v)) return v > 0.0 ? "\"inf\"" : "\"-inf\"";
    return num_full(buf, v);
}

static void report_json(const stats *s)
{
    char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

    printf("{\"schema\":\"" GB_SCHEMA("attr") "\"");
    printf(",\"rms\":%s",      json_num(b1, st_rms(s)));
    printf(",\"mean\":%s",     json_num(b1, st_mean(s)));
    printf(",\"norm\":%s",     json_num(b1, st_norm(s)));
    printf(",\"variance\":%s", json_num(b1, st_var(s)));
    printf(",\"stddev\":%s",   json_num(b1, sqrt(st_var(s))));
    if (s->complex) {
        printf(",\"max_real\":[%s,%s]", json_num(b1, s->re_at_max_re), json_num(b2, s->im_at_max_re));
        printf(",\"max_imag\":[%s,%s]", json_num(b1, s->re_at_max_im), json_num(b2, s->im_at_max_im));
        printf(",\"min_real\":[%s,%s]", json_num(b1, s->re_at_min_re), json_num(b2, s->im_at_min_re));
        printf(",\"min_imag\":[%s,%s]", json_num(b1, s->re_at_min_im), json_num(b2, s->im_at_min_im));
    } else {
        printf(",\"max\":%s,\"min\":%s", json_num(b1, s->vmax), json_num(b2, s->vmin));
    }
    printf(",\"nonzero\":%lld,\"total\":%lld}\n",
           (long long)s->nonzero, (long long)s->n);
}

static int report_one(const gb_file *f, const stats *s, const char *want)
{
    char b1[GB_NUM_MAX];

    if (strcmp(want, "rms")      == 0) printf("%s\n", num(b1, st_rms(s)));
    else if (strcmp(want, "mean")     == 0) printf("%s\n", num(b1, st_mean(s)));
    else if (strcmp(want, "norm")     == 0) printf("%s\n", num(b1, st_norm(s)));
    else if (strcmp(want, "variance") == 0) printf("%s\n", num(b1, st_var(s)));
    else if (strcmp(want, "stddev")   == 0) printf("%s\n", num(b1, sqrt(st_var(s))));
    else if (strcmp(want, "nonzero")  == 0) printf("%lld\n", (long long)s->nonzero);
    else if (strcmp(want, "total")    == 0) printf("%lld\n", (long long)s->n);
    else if (strcmp(want, "max") == 0)
        printf("%s\n", num(b1, s->complex ? s->re_at_max_re : s->vmax));
    else if (strcmp(want, "min") == 0)
        printf("%s\n", num(b1, s->complex ? s->re_at_min_re : s->vmin));
    else {
        fprintf(stderr, "attr: no statistic named '%s'\n", want);
        return 1;
    }
    (void)f;
    return 0;
}

int gb_tool_attr(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *f;
    stats       s;
    const char *want;
    const char *out;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("attr"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("attr", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("attr"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("attr %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("attr"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (gbcli_report_output(&a, 1, &out, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("attr", &e);
    }
    f = gb_open_read(gbcli_input(&a, 0), &e);
    if (f == NULL) {
        gbcli_free(&a);
        return gbcli_fail("attr", &e);
    }
    if (collect(f, &s, &e) != 0) {
        gb_close(f, &e);
        gbcli_free(&a);
        return gbcli_fail("attr", &e);
    }
    if (s.n == 0) {
        fprintf(stderr, "attr: file holds no elements\n");
        gb_close(f, &e);
        gbcli_free(&a);
        return 1;
    }
    if (gbcli_report_begin(out, &e) != 0) {
        gb_close(f, &e);
        gbcli_free(&a);
        return gbcli_fail("attr", &e);
    }

    want = gbcli_str(&a, "want", NULL);
    if (want != NULL)                    rc = report_one(f, &s, want);
    else if (gbcli_bool(&a, "json", 0))  report_json(&s);
    else                                 report_text(f, &s);

    gb_close(f, &e);
    gbcli_free(&a);
    return rc;
}
