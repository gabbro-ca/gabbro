/* the pickclean tool: A picked dispersion curve cleaned of the alias, the air wave, flat runs, outliers and jumps.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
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

#define PROG "pickclean"

/* what axis 1 and span= must be, word for word in their refusals and
 * the manual's "Frequency and span" */
#define AXIS_LINE "a curve needs o1, d1 and the last bin, o1 + (n1 - 1) d1, finite and d1 above 0, " \
                  "as pickpanel writes it; \"Frequency and span\" in the manual says what axis 1 holds"
#define SPAN_LINE "must be a positive number, or inf for the whole curve: a band of frequency in the " \
                  "units of axis 1, of the slope's line and the running median, 8 bins when not given; " \
                  "\"Frequency and span\" in the manual says how to choose it"

/* the rules 0 turns off, by their keys */
static const char *const rkey[5] = { "dx", "aperture", "flat", "dev", "jump" };

/* no multiply and add may fuse, so arm64 and x86-64 builds give the
 * same bits: clang on arm64 fuses them by default, and gcc does not
 * without an fma target */
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

/* the rules of one call, in the curve's units: frequency on axis 1,
 * phase velocity as the value */
typedef struct {
    double fmin, fmax;          /* the band kept */
    double dx, alias;           /* the alias limit f <= alias c / (2 dx); dx 0 for none */
    double aper, lfac;          /* the aperture limit c / f <= lfac aper; aper 0 for none */
    double fturn, rise;         /* above fturn, cut from the first slope above rise */
    int    has_turn;
    double flat;                /* |d ln c / d ln f| below this is dropped; 0 for none */
    double span;                /* the band of the slope and the running median */
    double airmin, airmax;      /* the air wave's velocities; airmax 0 for none */
    double airfmin, airfmax;    /* and its frequencies */
    int    normal;              /* the normal-dispersion test */
    double ntol, nlo, nhi;
    double dev;                 /* the running median's limit; 0 for none */
    double jump;                /* the largest step of ln c; 0 for none */
    int    nmin;                /* the picks the comparing rules need */
} rules;

static int cmp_double(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

/* d ln c / d ln f at each pick by the least-squares line through the
 * picks within span/2 of it, nan where fewer than 4 are */
static void local_slope(const double *f, const double *c, size_t n,
                        double span, double *s)
{
    size_t i, j, m;
    double sx, sy, sxx, sxy, x, y, den;

    for (i = 0; i < n; i++) {
        sx = sy = sxx = sxy = 0.0;
        m  = 0;
        for (j = 0; j < n; j++) {
            if (fabs(f[j] - f[i]) > 0.5 * span) continue;
            x    = log(f[j]);
            y    = log(c[j]);
            sx  += x;
            sy  += y;
            sxx += x * x;
            sxy += x * y;
            m++;
        }
        den  = (double)m * sxx - sx * sx;
        s[i] = (m >= 4 && den > 0.0) ? ((double)m * sxy - sx * sy) / den : NAN;
    }
}

/* keep[] of the n picks compacted into f, c; returns the count left */
static size_t compact(double *f, double *c, size_t *at, const int *keep,
                      size_t n)
{
    size_t i, k = 0;

    for (i = 0; i < n; i++)
        if (keep[i]) {
            f[k]  = f[i];
            c[k]  = c[i];
            at[k] = at[i];
            k++;
        }
    return k;
}

/* one curve of nb bins, cleaned in place: zero where no pick is kept.
 * f, c, at, s and keep are work arrays of nb; *w of *wcap grows to the
 * running median's window. returns 0, or -1 out of memory */
static int clean_curve(double *crv, size_t nb, double o1, double d1,
                       const rules *r, double *f, double *c, size_t *at,
                       double *s, double **w, size_t *wcap, int *keep)
{
    size_t n = 0, i, j, k, h, win, wmax, best0, bestn, run0;
    double up, med, fi, wd;

    for (i = 0; i < nb; i++) {
        /* o1 + k d1 as two roundings, the product and then the sum,
         * never one fused multiply-add: a pick at exactly span/2 or
         * nlo= from another is then in or out the same on every
         * machine, and as numpy's o + d * arange puts it */
        fi = d1 * (double)i;
        fi = o1 + fi;
        if (crv[i] > 0.0 && isfinite(crv[i]) && fi >= r->fmin && fi <= r->fmax && fi > 0.0) {
            f[n]  = fi;
            c[n]  = crv[i];
            at[n] = i;
            n++;
        }
    }
    if (n < (size_t)r->nmin) { n = 0; goto write; }

    /* the limits: a flat run, the rise of the alias above fturn, the
     * alias and the aperture, the air wave's band */
    local_slope(f, c, n, r->span, s);
    for (i = 0; i < n; i++) keep[i] = !(fabs(s[i]) < r->flat);
    if (r->has_turn)
        for (i = 0; i < n; i++)
            if (f[i] > r->fturn && s[i] > r->rise) {
                for (j = i; j < n; j++) keep[j] = 0;
                break;
            }
    for (i = 0; i < n; i++) {
        if (r->dx > 0.0 && f[i] > r->alias * c[i] / (2.0 * r->dx)) keep[i] = 0;
        if (r->aper > 0.0 && f[i] < c[i] / (r->lfac * r->aper))   keep[i] = 0;
        if (r->airmax > 0.0 && c[i] >= r->airmin && c[i] <= r->airmax
            && f[i] >= r->airfmin && f[i] <= r->airfmax)            keep[i] = 0;
    }
    n = compact(f, c, at, keep, n);
    if (n < (size_t)r->nmin) { n = 0; goto write; }

    /* normal dispersion: slower than the fastest pick nlo to nhi above */
    if (r->normal) {
        for (i = 0; i < n; i++) {
            up = 0.0;
            for (j = 0; j < n; j++)
                if (f[j] >= f[i] + r->nlo && f[j] <= f[i] + r->nhi && c[j] > up) up = c[j];
            keep[i] = !(up > 0.0 && c[i] < (1.0 - r->ntol) * up);
        }
        n = compact(f, c, at, keep, n);
        if (n < (size_t)r->nmin) { n = 0; goto write; }
    }

    /* outliers off the running median of span, an odd count of picks
     * at the median step, at least 3, the ends held. from 2n - 1 picks
     * on, every pick's window holds both ends, and a longer one only
     * adds a copy of each end, which leaves its median where it was:
     * the count is cut there while it is a double, which past size_t
     * has no integer (C11 6.3.1.4) */
    if (r->dev > 0.0 && n >= 2) {
        for (i = 0; i + 1 < n; i++) s[i] = f[i + 1] - f[i];
        qsort(s, n - 1, sizeof *s, cmp_double);
        med  = (n - 1) % 2 ? s[(n - 1) / 2] : 0.5 * (s[(n - 1) / 2 - 1] + s[(n - 1) / 2]);
        wd   = r->span / (med > 1e-3 ? med : 1e-3);
        wmax = 2 * n - 1;
        win  = wd < (double)wmax ? (size_t)wd | 1u : wmax;
        if (win < 3) win = 3;
        if (win > *wcap) {
            double *g = realloc(*w, win * sizeof *g);
            if (g == NULL) return -1;
            *w    = g;
            *wcap = win;
        }
        h = win / 2;
        for (i = 0; i < n; i++) {
            for (k = 0; k < win; k++) {
                long q = (long)i + (long)k - (long)h;
                (*w)[k] = c[q < 0 ? 0 : (q >= (long)n ? n - 1 : (size_t)q)];
            }
            qsort(*w, win, sizeof **w, cmp_double);
            keep[i] = fabs(c[i] / (*w)[h] - 1.0) <= r->dev;
        }
        n = compact(f, c, at, keep, n);
    }

    /* one mode cannot jump: split where ln c steps by more than jump,
     * keep the longest piece, the first of equals */
    if (r->jump > 0.0 && n >= 2) {
        best0 = 0;
        bestn = 0;
        run0  = 0;
        for (i = 1; i <= n; i++)
            if (i == n || fabs(log(c[i]) - log(c[i - 1])) > r->jump) {
                if (i - run0 > bestn) { best0 = run0; bestn = i - run0; }
                run0 = i;
            }
        for (i = 0; i < bestn; i++) {
            f[i]  = f[best0 + i];
            c[i]  = c[best0 + i];
            at[i] = at[best0 + i];
        }
        n = bestn;
    }

write:
    for (i = 0; i < nb; i++) crv[i] = 0.0;
    for (i = 0; i < n; i++) crv[at[i]] = c[i];
    return 0;
}

static int refuse(const char *msg)
{
    fprintf(stderr, PROG ": %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

int gb_tool_pickclean(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in  = NULL;
    gb_file  *out = NULL;
    gb_axis   ax1;
    rules     r;
    double   *crv = NULL, *f = NULL, *c = NULL, *s = NULL, *w = NULL;
    size_t   *at  = NULL;
    int      *keep = NULL;
    size_t    nb, wcap = 0;
    int64_t   total, ncrv, k;
    ssize_t   got;
    double    last, rule[5];
    char      b[GB_NUM_MAX];
    int       q, rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find(PROG), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail(PROG, &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find(PROG));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf(PROG " %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find(PROG), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    ax1  = gb_axis_get(in, 1);
    last = ax1.d * (double)(ax1.n - 1);
    last = ax1.o + last;
    if (ax1.n >= 1 && !isfinite(ax1.o)) {
        fprintf(stderr, PROG ": axis 1 is not a finite frequency (o1=%s): " AXIS_LINE "\n", num(b, ax1.o));
        rc = 1;
        goto done;
    }
    if (ax1.n >= 1 && !isfinite(ax1.d)) {
        fprintf(stderr, PROG ": axis 1 is not a finite frequency (d1=%s): " AXIS_LINE "\n", num(b, ax1.d));
        rc = 1;
        goto done;
    }
    if (ax1.n >= 1 && !isfinite(last)) {
        fprintf(stderr, PROG ": axis 1 is not a finite frequency (its last bin is %s): " AXIS_LINE "\n",
                num(b, last));
        rc = 1;
        goto done;
    }
    if (ax1.n < 1 || !(ax1.d > 0.0)) {
        rc = refuse("a curve needs frequency on axis 1, increasing (d1 above 0), as pickpanel writes it");
        goto done;
    }
    nb = (size_t)ax1.n;

    r.fmin    = gbcli_float(&a, "fmin", ax1.o);
    r.fmax    = gbcli_float(&a, "fmax", ax1.o + ax1.d * (double)(ax1.n - 1));
    r.dx      = gbcli_float(&a, "dx", 0.0);
    r.alias   = gbcli_float(&a, "alias", 1.0);
    r.aper    = gbcli_float(&a, "aperture", 0.0);
    r.lfac    = gbcli_float(&a, "lfac", 1.0);
    r.has_turn = gbcli_has(&a, "fturn");
    r.fturn   = gbcli_float(&a, "fturn", 0.0);
    r.rise    = gbcli_float(&a, "rise", 0.05);
    r.flat    = gbcli_float(&a, "flat", 0.0);
    r.span    = gbcli_float(&a, "span", 8.0 * ax1.d);
    r.airmin  = gbcli_float(&a, "airmin", 0.0);
    r.airmax  = gbcli_float(&a, "airmax", 0.0);
    r.airfmin = gbcli_float(&a, "airfmin", ax1.o);
    r.airfmax = gbcli_float(&a, "airfmax", ax1.o + ax1.d * (double)(ax1.n - 1));
    r.normal  = gbcli_bool(&a, "normal", 0);
    r.ntol    = gbcli_float(&a, "ntol", 0.03);
    r.nlo     = gbcli_float(&a, "nlo", r.span);
    r.nhi     = gbcli_float(&a, "nhi", 3.0 * r.span);
    r.dev     = gbcli_float(&a, "dev", 0.0);
    r.jump    = gbcli_float(&a, "jump", 0.0);
    r.nmin    = gbcli_int(&a, "nmin", 1);

    /* nan is refused with a negative value: every test of it is false,
     * so it turned a rule off, or every pick of the band away, without
     * a word */
    if (isnan(r.fmin) || isnan(r.fmax)) {
        fprintf(stderr, PROG ": %s=nan is not a frequency: fmin= and fmax= give the band of picks kept, in the "
                "units of axis 1, the whole axis when not given; \"Frequency and span\" in the manual says what "
                "axis 1 holds\n", isnan(r.fmin) ? "fmin" : "fmax");
        rc = 1;
        goto done;
    }
    rule[0] = r.dx;
    rule[1] = r.aper;
    rule[2] = r.flat;
    rule[3] = r.dev;
    rule[4] = r.jump;
    for (q = 0; q < 5; q++)
        if (!(rule[q] >= 0.0)) {
            fprintf(stderr, PROG ": %s=%s: dx=, aperture=, flat=, dev= and jump= take 0 (the rule off) or a "
                    "positive value; the manual's description says what each rule drops\n", rkey[q],
                    num(b, rule[q]));
            rc = 1;
            goto done;
        }
    if (!(r.alias > 0.0) || !(r.lfac > 0.0)) {
        rc = refuse("alias= and lfac= must be positive");
        goto done;
    }
    if (!(r.span > 0.0)) {
        fprintf(stderr, PROG ": span=%s " SPAN_LINE "\n", num(b, r.span));
        rc = 1;
        goto done;
    }
    if (gbcli_has(&a, "airmin") != gbcli_has(&a, "airmax") || r.airmin > r.airmax) {
        rc = refuse("the air wave's band takes both airmin= and airmax=, airmin= the lower");
        goto done;
    }
    if (r.ntol < 0.0 || r.ntol >= 1.0 || r.nlo < 0.0 || r.nhi < r.nlo) {
        rc = refuse("normal=y needs ntol= from 0 up to but not 1, and nlo= from 0 to nhi=");
        goto done;
    }
    if (r.nmin < 1) {
        rc = refuse("nmin= is a count of picks, 1 or more");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || total % ax1.n != 0) {
        rc = refuse("the input holds no whole curve");
        goto done;
    }
    ncrv = total / ax1.n;
    crv  = malloc(nb * sizeof *crv);
    f    = malloc(nb * sizeof *f);
    c    = malloc(nb * sizeof *c);
    s    = malloc(nb * sizeof *s);
    at   = malloc(nb * sizeof *at);
    keep = malloc(nb * sizeof *keep);
    if (!crv || !f || !c || !s || !at || !keep) {
        rc = refuse("out of memory");
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find(PROG), &a, 1, &e) != 0 || gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    for (k = 0; k < ncrv; k++) {
        got = gb_read_reals(in, crv, nb, &e);
        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if ((size_t)got < nb) {
            rc = refuse("the input ended early");
            goto done;
        }
        if (clean_curve(crv, nb, ax1.o, ax1.d, &r, f, c, at, s, &w, &wcap, keep) != 0) {
            rc = refuse("out of memory");
            goto done;
        }
        if (gb_write_reals(out, crv, nb, &e) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }

done:
    free(crv);
    free(f);
    free(c);
    free(s);
    free(w);
    free(at);
    free(keep);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
