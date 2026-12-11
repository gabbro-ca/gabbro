/* the stretch tool: Resample axis 1 onto a stretched coordinate, t^p or log t, and back.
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
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define KEY_RULE  "stretch_rule"
#define KEY_POWER "stretch_power"
#define KEY_N     "stretch_n"
#define KEY_O     "stretch_o1"
#define KEY_D     "stretch_d1"
#define KEY_LABEL "stretch_label1"
#define KEY_UNIT  "stretch_unit1"

enum { RULE_POW, RULE_LOG };

static int parse_rule(const char *s)
{
    if (strcmp(s, "pow") == 0) return RULE_POW;
    if (strcmp(s, "log") == 0) return RULE_LOG;
    return -1;
}

static double map_fwd(int rule, double power, double t)
{
    return rule == RULE_LOG ? log(t) : pow(t, power);
}

static double map_inv(int rule, double power, double s)
{
    return rule == RULE_LOG ? exp(s) : pow(s, 1.0 / power);
}

/* linear interpolation of one trace at fractional index p, clamped. */
static float interp(const float *src, int n, double p)
{
    int    k;
    double f;

    if (p < 0.0)             p = 0.0;
    if (p > (double)(n - 1)) p = (double)(n - 1);
    k = (int)p;
    if (k > n - 2) k = n - 2;
    f = p - (double)k;
    return (float)((1.0 - f) * (double)src[k] + f * (double)src[k + 1]);
}

/* the same on a double trace, for a double input. */
static double interp_d(const double *src, int n, double p)
{
    int    k;
    double f;

    if (p < 0.0)             p = 0.0;
    if (p > (double)(n - 1)) p = (double)(n - 1);
    k = (int)p;
    if (k > n - 2) k = n - 2;
    f = p - (double)k;
    return (1.0 - f) * src[k] + f * src[k + 1];
}

static int fail_msg(const char *msg)
{
    fprintf(stderr, "stretch: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool would index with when it is nan or inf:
 * every range test is false for nan, and (int) of either is
 * undefined. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "stretch: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_stretch(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in   = NULL;
    gb_file    *out  = NULL;
    float      *data = NULL;
    float      *res  = NULL;
    double     *ddat = NULL;    /* a double input's samples */
    double     *dres = NULL;    /* and its output */
    gb_axis     ax1, oax;
    const char *rule_s, *s;
    char        label_buf[160], num_buf[64];
    double      power, dval;
    int         rule, inverse, nin, nout, j, ival, dbl;
    int64_t     total, ntr, tr;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("stretch"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("stretch", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("stretch"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("stretch %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("stretch"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    inverse = gbcli_bool(&a, "inv", 0);
    rule_s  = gbcli_str(&a, "rule", "pow");
    rule    = parse_rule(rule_s);
    if (rule < 0) {
        fprintf(stderr, "stretch: rule=%s is not pow or log\n", rule_s);
        rc = 1;
        goto done;
    }
    power = gbcli_float(&a, "power", 2.0);
    if (need_finite("power", power)) {
        rc = 1;
        goto done;
    }
    if (rule == RULE_LOG && gbcli_has(&a, "power")) {
        rc = fail_msg("power= means nothing under rule=log");
        goto done;
    }
    if (rule == RULE_POW && !(power > 0.0)) {
        rc = fail_msg("power= must be positive");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("stretch", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("stretch", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples to "
                      "interpolate between");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (need_finite("d1", ax1.d) || need_finite("o1", ax1.o)) {
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to stretch");
        goto done;
    }
    ntr = total / nin;

    if (!inverse) {
        double t0 = ax1.o;
        double t1 = ax1.o + (double)(nin - 1) * ax1.d;
        double s0, s1, ds;

        if (rule == RULE_LOG && !(t0 > 0.0)) {
            rc = fail_msg("rule=log needs an axis that starts after t=0");
            goto done;
        }
        if (rule == RULE_POW && !(t0 >= 0.0)) {
            rc = fail_msg("rule=pow needs an axis that starts at or "
                          "after t=0");
            goto done;
        }
        nout = gbcli_int(&a, "n1", nin);
        if (nout < 2) {
            fprintf(stderr, "stretch: n1=%d leaves nothing to sample\n",
                    nout);
            rc = 1;
            goto done;
        }
        s0 = gb_snap(map_fwd(rule, power, t0));
        s1 = map_fwd(rule, power, t1);
        ds = gb_snap((s1 - s0) / (double)(nout - 1));
        if (!isfinite(s0) || !isfinite(s1) || !isfinite(ds)) {
            char b[GB_NUM_MAX];

            fprintf(stderr, "stretch: power=%s maps the axis past the "
                    "largest double; the stretched interval is not "
                    "finite\n", num(b, power));
            rc = 1;
            goto done;
        }

        if (dbl) {
            ddat = malloc((size_t)total * sizeof *ddat);
            dres = malloc((size_t)ntr * (size_t)nout * sizeof *dres);
        } else {
            data = malloc((size_t)total * sizeof *data);
            res  = malloc((size_t)ntr * (size_t)nout * sizeof *res);
        }
        if (dbl ? ddat == NULL || dres == NULL
                : data == NULL || res == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
                  : gb_read_floats(in, data, (size_t)total, &e);
        if (got < 0) { rc = gbcli_fail("stretch", &e); goto done; }
        if (got < (ssize_t)total) {
            rc = fail_msg("the input ended early");
            goto done;
        }

        for (tr = 0; tr < ntr; tr++) {
            const int64_t at = tr * nin;
            const int64_t to = tr * nout;

            for (j = 0; j < nout; j++) {
                double t = map_inv(rule, power, s0 + (double)j * ds);

                if (dbl)
                    dres[to + j] = interp_d(ddat + at, nin,
                                            (t - ax1.o) / ax1.d);
                else
                    res[to + j]  = interp(data + at, nin,
                                          (t - ax1.o) / ax1.d);
            }
        }

        out = gbcli_open_output(&a, 1, &e);
        if (out == NULL) { rc = gbcli_fail("stretch", &e); goto done; }
        if (gbcli_stamp(out, gb_tool_find("stretch"), &a, 1, &e) != 0) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
        if (gb_copy_meta(in, out, &e) != 0) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
        oax   = ax1;
        oax.n = nout;
        oax.o = s0;
        oax.d = ds;
        if (rule == RULE_LOG) {
            snprintf(label_buf, sizeof label_buf, "log(%s)",
                     ax1.label ? ax1.label : "t");
        } else {
            gb_fmt_double(num_buf, sizeof num_buf, power);
            snprintf(label_buf, sizeof label_buf, "%s^%s",
                     ax1.label ? ax1.label : "t", num_buf);
        }
        oax.label = label_buf;
        oax.unit  = NULL;
        if (gb_axis_set(out, 1, oax, &e) != 0 ||
            gb_put_string(out, KEY_RULE, rule_s, &e) != 0 ||
            (rule == RULE_POW &&
             gb_put_float(out, KEY_POWER, power, &e) != 0) ||
            gb_put_int(out, KEY_N, nin, &e) != 0 ||
            gb_put_float(out, KEY_O, ax1.o, &e) != 0 ||
            gb_put_float(out, KEY_D, ax1.d, &e) != 0 ||
            (ax1.label &&
             gb_put_string(out, KEY_LABEL, ax1.label, &e) != 0) ||
            (ax1.unit &&
             gb_put_string(out, KEY_UNIT, ax1.unit, &e) != 0)) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
    } else {
        double t0, td;

        /* the recorded rule wins; explicit parameters may repeat it
         * but must not contradict it. */
        if (gb_get_string(in, KEY_RULE, &s)) {
            int rec = parse_rule(s);

            if (gbcli_has(&a, "rule") && rec != rule) {
                rc = fail_msg("rule= contradicts the stretch_rule the "
                              "forward recorded");
                goto done;
            }
            rule = rec;
        }
        if (gb_get_float(in, KEY_POWER, &dval)) {
            if (gbcli_has(&a, "power") && dval != power) {
                rc = fail_msg("power= contradicts the stretch_power the "
                              "forward recorded");
                goto done;
            }
            if (!(dval > 0.0) || !isfinite(dval)) {
                rc = fail_msg("the recorded stretch_power is not a "
                              "positive finite number");
                goto done;
            }
            power = dval;
        }
        if (gb_get_int(in, KEY_N, &ival)) {
            if (gbcli_has(&a, "n1") && gbcli_int(&a, "n1", 0) != ival) {
                rc = fail_msg("n1= contradicts the stretch_n the "
                              "forward recorded");
                goto done;
            }
            nout = ival;
        } else if (gbcli_has(&a, "n1")) {
            nout = gbcli_int(&a, "n1", 0);
        } else {
            rc = fail_msg("inv=y on a file with no stretch_ keys needs "
                          "n1= to say the count to restore");
            goto done;
        }
        if (nout < 2) {
            rc = fail_msg("the recorded count leaves nothing to sample");
            goto done;
        }

        /* the grid to restore: as typed when recorded, else derived
         * from the mapped ends of the stretched axis and snapped. */
        if (gb_get_float(in, KEY_O, &dval)) {
            t0 = dval;
            if (!gb_get_float(in, KEY_D, &dval)) {
                rc = fail_msg("the header records stretch_o1 without "
                              "stretch_d1");
                goto done;
            }
            td = dval;
        } else {
            double s0 = ax1.o;
            double s1 = ax1.o + (double)(nin - 1) * ax1.d;

            t0 = gb_snap(map_inv(rule, power, s0));
            td = gb_snap((map_inv(rule, power, s1) - t0)
                         / (double)(nout - 1));
        }
        if (!isfinite(t0) || !(td > 0.0) || !isfinite(td)) {
            rc = fail_msg("the grid to restore has no finite origin and "
                          "positive finite interval");
            goto done;
        }

        if (dbl) {
            ddat = malloc((size_t)total * sizeof *ddat);
            dres = malloc((size_t)ntr * (size_t)nout * sizeof *dres);
        } else {
            data = malloc((size_t)total * sizeof *data);
            res  = malloc((size_t)ntr * (size_t)nout * sizeof *res);
        }
        if (dbl ? ddat == NULL || dres == NULL
                : data == NULL || res == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
                  : gb_read_floats(in, data, (size_t)total, &e);
        if (got < 0) { rc = gbcli_fail("stretch", &e); goto done; }
        if (got < (ssize_t)total) {
            rc = fail_msg("the input ended early");
            goto done;
        }

        for (tr = 0; tr < ntr; tr++) {
            const int64_t at = tr * nin;
            const int64_t to = tr * nout;

            for (j = 0; j < nout; j++) {
                double t  = t0 + (double)j * td;
                double sj = map_fwd(rule, power, t);

                if (dbl)
                    dres[to + j] = interp_d(ddat + at, nin,
                                            (sj - ax1.o) / ax1.d);
                else
                    res[to + j]  = interp(data + at, nin,
                                          (sj - ax1.o) / ax1.d);
            }
        }

        out = gbcli_open_output(&a, 1, &e);
        if (out == NULL) { rc = gbcli_fail("stretch", &e); goto done; }
        if (gbcli_stamp(out, gb_tool_find("stretch"), &a, 1, &e) != 0) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
        if (gb_copy_meta_skip(in, out, "stretch_", &e) != 0) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
        /* the copy leaves the format behind: a float input is restored
         * as native_float, as it always was, a double one as double */
        if (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
        oax       = ax1;
        oax.n     = nout;
        oax.o     = t0;
        oax.d     = td;
        oax.label = gb_get_string(in, KEY_LABEL, &s) ? s : NULL;
        oax.unit  = gb_get_string(in, KEY_UNIT,  &s) ? s : NULL;
        if (gb_axis_set(out, 1, oax, &e) != 0) {
            rc = gbcli_fail("stretch", &e);
            goto done;
        }
    }

    if ((dbl ? gb_write_reals(out, dres, (size_t)ntr * (size_t)nout, &e)
             : gb_write_floats(out, res, (size_t)ntr * (size_t)nout, &e)) < 0) {
        rc = gbcli_fail("stretch", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("stretch", &e);
    gbcli_free(&a);
    return rc;
}
