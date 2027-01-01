/* the pickpanel tool: A dispersion curve from a panel: the guided maximum, or a tracked ridge.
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
 * Algorithm:  Park, Miller and Xia (1998), SEG Technical Program
 *             Expanded Abstracts, 1377-1380, doi:10.1190/1.1820161;
 *             after Olafsdottir, Erlingsson and Bessason (2018),
 *             Canadian Geotechnical Journal 55:217-233,
 *             doi:10.1139/cgj-2016-0302;
 *             as used in Girard, Shragge and Olofsson (2023),
 *             Geophysics 88(1):B21-B32, doi:10.1190/geo2021-0732.1
 *             and Girard and others (2024), Geophysical Journal
 *             International 239(1):17-36, doi:10.1093/gji/ggae249.
 * Algorithm:  method=ridge after Girard (2026), Kilauea_ambient
 *             REV1/c4_disp/c4_ridge.py, a maintainer's program; the
 *             path by dynamic programming after Viterbi (1967), IEEE
 *             Transactions on Information Theory 13(2):260-269,
 *             doi:10.1109/TIT.1967.1054010; image-analysis picking as
 *             in Yao, van der Hilst and de Hoop (2006), Geophysical
 *             Journal International 166(2):732-744,
 *             doi:10.1111/j.1365-246X.2006.03028.x, and as reviewed by
 *             Foti and others (2018), Bulletin of Earthquake
 *             Engineering 16:2367-2420, doi:10.1007/s10518-017-0206-7.
 */
#include <limits.h>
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

static int fail_msg(const char *msg)
{
    fprintf(stderr, "pickpanel: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes an index from when it is nan or
 * inf: every range test is false for nan, and the index would
 * saturate to an end the user did not ask for. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "pickpanel: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* (int) of a double past int's range is undefined, and arm64 and
 * x86-64 give different bytes for it; saturate instead, so both
 * give the same. nan lands at INT_MIN. */
static int sat_int(double v)
{
    if (v >= 2147483647.0)    return INT_MAX;
    if (!(v > -2147483648.0)) return INT_MIN;
    return (int)v;
}

/* sample i of the panel, held as float (f) or as double (d), the
 * other NULL: a float widens exactly, so the comparisons are those of
 * the float values. */
static double pv(const float *f, const double *d, int64_t i)
{
    return d != NULL ? d[i] : (double)f[i];
}

/* a pick as it is held: the picks are double, and a float run's are
 * rounded to float where the float path always rounded them, so they
 * are written to the same bytes. */
static double nar(int dbl, double v)
{
    return dbl ? v : (double)(float)v;
}

/* the index of the largest finite panel value at bin k among
 * velocities lo..hi; -1 when the range holds none. a sample that is
 * not finite is passed over: a nan first in the range was the
 * maximum, since no value is greater than a nan, and so was an inf */
static int argmax_v(const float *panel, const double *dpanel, int nk, int k,
                    int lo, int hi, double *val)
{
    int    iv, best = -1;
    double m = 0.0;

    for (iv = lo; iv <= hi; iv++) {
        double p = pv(panel, dpanel, (int64_t)iv * nk + k);

        if (isfinite(p) && (best < 0 || p > m)) { m = p; best = iv; }
    }
    if (best >= 0) *val = m;
    return best;
}

/* refout=: the curve of one panel as (frequency, velocity) pairs, the
 * ref= of pickdisp, ftan and eikonal. a bin outside the curve, zero in
 * the curve, is left out; the frequency of bin k is o1 + k d1, the
 * product rounded before the sum, as two statements keep it (clang
 * fuses a multiply-add within one). returns the count of pairs. */
static int ref_pairs(const double *pick, int nk, double o1, double d1, int dbl,
                     double *pr)
{
    int k, n = 0;

    for (k = 0; k < nk; k++) {
        double f;

        if (pick[k] == 0.0) continue;
        f  = (double)k * d1;
        f += o1;
        pr[2 * n]     = nar(dbl, f);
        pr[2 * n + 1] = pick[k];
        n++;
    }
    return n;
}

/* the floor nfac= asks for, in the panel's units: nfac times the
 * noise floor of a coherence panel, 1/sqrt(m) for the m live traces
 * dispersion counted (docs/specs/surface-wave-v1.md sect. 3, D7).
 * the header gives m as dispersion_live= and the normalization as
 * dispersion_norm= and dispersion_fnorm=. a panel with no count, or
 * one that is not a coherence, has no such floor and is refused; one
 * that does not say how it was normalized is read as norm=y, in one
 * line. returns 0 with *cut set, or 1 with the refusal printed. */
static int noise_floor(const gb_file *in, double nfac, double *cut)
{
    const char *s;
    int         m;

    if (!gb_get_int(in, "dispersion_live", &m) || m < 1)
        return fail_msg("nfac= is in units of the panel's noise floor, 1/sqrt(m) for m "
                        "live traces, and the header has no dispersion_live= of 1 or more "
                        "to give m: " GB_CLI_PREFIX "dispersion writes it, and "
                        GB_CLI_PREFIX "put dispersion_live=<m> sets it");
    if (gb_get_string(in, "dispersion_fnorm", &s) && s[0] == 'y')
        return fail_msg("nfac= has no meaning on a panel made with fnorm=y "
                        "(dispersion_fnorm=y in the header): every row is divided by its "
                        "own maximum, so no single noise floor is left; pick from the panel "
                        "without fnorm=");
    if (!gb_get_string(in, "dispersion_norm", &s))
        fprintf(stderr, "pickpanel: the header does not say how the panel was normalized "
                "(no dispersion_norm=), so nfac= reads it as a coherence, norm=y\n");
    else if (s[0] != 'y')
        return fail_msg("nfac= has no meaning on a panel made with norm=n "
                        "(dispersion_norm=n in the header): its values are in the data's "
                        "units, not a coherence with a noise floor of 1/sqrt(m); use qmin=");
    *cut = nfac / sqrt((double)m);
    return 0;
}

/* walk from k0 in steps of dir, corridor around the previous pick */
static void walk(const float *panel, const double *dpanel, int nk, int nv,
                 double o2, double d2, int k0, int dir, double prev,
                 double corr, double qcut, int blo, int bhi, int dbl,
                 double *pick, double *q)
{
    int k;

    for (k = k0 + dir; k >= 0 && k < nk; k += dir) {
        double vlo = prev * (1.0 - corr), vhi = prev * (1.0 + corr);
        int    lo  = sat_int(ceil ((vlo - o2) / d2 - 1e-9));
        int    hi  = sat_int(floor((vhi - o2) / d2 + 1e-9));
        double val;
        int    iv;

        if (lo < blo) lo = blo;
        if (hi > bhi) hi = bhi;
        if (hi < lo) break;
        iv = argmax_v(panel, dpanel, nk, k, lo, hi, &val);
        if (iv < 0 || val < qcut) break;
        prev    = o2 + iv * d2;
        pick[k] = nar(dbl, prev);
        q[k]    = val;
    }
    (void)nv;
}

/* ---- method=ridge (docs/specs/panel-ridge-v1.md) ------------------ */

typedef struct {
    double lam, dlmax, bfac, bmin, gpen, bias, cfac, prom, hwmax;
    int    ngap, edge;
} rg_par;

static int cmp_d(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;

    return (x > y) - (x < y);
}

/* numpy's median of the row's finite values: the middle value, or the
 * mean of the two middle ones; nan when none is finite. cmp_d is no
 * order with a nan in it, so a nan or inf is not ranked (issue #717). */
static double rg_median(const double *row, int n, double *tmp)
{
    int i, m = 0;

    for (i = 0; i < n; i++) if (isfinite(row[i])) tmp[m++] = row[i];
    if (m == 0) return NAN;
    qsort(tmp, (size_t)m, sizeof *tmp, cmp_d);
    return (m % 2) ? tmp[m / 2] : 0.5 * (tmp[m / 2 - 1] + tmp[m / 2]);
}

/* the nearest finite sample of the row past i in steps of dir, or -1:
 * the neighbour a comparison takes, so that a sample that is not
 * finite is passed over as if it were not there (issue #717). in a
 * row whose samples are all finite it is i + dir */
static int rg_next(const double *row, int nv, int i, int dir)
{
    for (i += dir; i >= 0 && i < nv; i += dir) if (isfinite(row[i])) return i;
    return -1;
}

/* half the velocity span over which the row stays at or above half
 * its value at i */
static double rg_half_width(const double *row, int nv, int i, const double *cax)
{
    double h  = 0.5 * row[i];
    int    lo = i, hi = i, t;

    while ((t = rg_next(row, nv, lo, -1)) >= 0 && row[t] >= h) lo = t;
    while ((t = rg_next(row, nv, hi, +1)) >= 0 && row[t] >= h) hi = t;
    return 0.5 * fabs(cax[lo] - cax[hi]);
}

/* the peak less the higher of its two flanking minima */
static double rg_prominence(const double *row, int nv, int i)
{
    int l = i, h = i, t;

    while ((t = rg_next(row, nv, l, -1)) >= 0 && row[t] <= row[l]) l = t;
    while ((t = rg_next(row, nv, h, +1)) >= 0 && row[t] <= row[h]) h = t;
    return row[i] - (row[l] > row[h] ? row[l] : row[h]);
}

/* the candidate states of one row, ascending: interior local maxima,
 * edge= samples clear of the axis ends and inside lo..hi, at least
 * cfac= times the row median, of prominence at least prom= times
 * their value and half-width at most hwmax= times their velocity. a
 * sample that is not finite is never one, and its neighbours are
 * compared with the finite samples past it */
static int rg_candidates(const double *row, int nv, int lo, int hi, double bg,
                         const double *cax, const rg_par *p, int *cand)
{
    int i, n = 0;

    for (i = 1; i < nv - 1; i++) {
        const int l = rg_next(row, nv, i, -1), h = rg_next(row, nv, i, +1);

        if (!isfinite(row[i]) || l < 0 || h < 0) continue;
        if (!(row[i] >= row[l] && row[i] >= row[h] && row[i] > 0.0)) continue;
        if (i < p->edge || i > nv - 1 - p->edge || i < lo || i > hi) continue;
        if (!(row[i] >= p->cfac * bg)) continue;
        if (!(rg_prominence(row, nv, i) >= p->prom * row[i])) continue;
        if (!(rg_half_width(row, nv, i, cax) <= p->hwmax * cax[i])) continue;
        cand[n++] = i;
    }
    return n;
}

/* the Viterbi from the seed (row k0, candidate slot s0) through the
 * rows k0 + n dir, a link bridging up to ngap= rows; the best-scoring
 * state of any row past the seed, walked back, is written into path.
 * bn is the panel by rows (nk by nv) over each row's maximum; S, has,
 * bk, bs are nk by mc, mc the most candidates of a row. */
static void rg_grow(int nk, int nv, int mc, const int *ncand, const int *cand, const double *bn,
                    const double *lc, const rg_par *p, int k0, int s0, int dir, double *S,
                    unsigned char *has, int *bk, int *bs, int *path)
{
    int    n, k, kend = k0, send = s0;
    double sbest = 0.0;

    memset(has, 0, (size_t)nk * (size_t)mc);
    has[(size_t)k0 * (size_t)mc + (size_t)s0] = 1;
    S[(size_t)k0 * (size_t)mc + (size_t)s0]   = 0.0;
    bk[(size_t)k0 * (size_t)mc + (size_t)s0]  = -1;
    for (n = 1;; n++) {
        int j;

        k = k0 + n * dir;
        if (k < 0 || k >= nk) break;
        for (j = 0; j < ncand[k]; j++) {
            size_t o    = (size_t)k * (size_t)mc + (size_t)j;
            int    cj   = cand[o], g, found = 0;
            double best = -HUGE_VAL;

            for (g = 1; g <= p->ngap + 1 && n - g >= 0; g++) {
                int q, kp = k0 + (n - g) * dir;

                for (q = 0; q < ncand[kp]; q++) {
                    size_t op = (size_t)kp * (size_t)mc + (size_t)q;
                    double dl, v;

                    if (!has[op]) continue;
                    dl = fabs(lc[cj] - lc[cand[op]]);
                    if (dl > p->dlmax * g) continue;
                    v = S[op] - p->lam * dl * dl / g - p->gpen * (g - 1);
                    if (v > best) { best = v; bk[o] = kp; bs[o] = q; found = 1; }
                }
            }
            if (found) {
                S[o]   = best + bn[(size_t)k * (size_t)nv + (size_t)cj] - p->bias;
                has[o] = 1;
                if (S[o] > sbest) { sbest = S[o]; kend = k; send = j; }
            }
        }
    }
    for (;;) {
        size_t o = (size_t)kend * (size_t)mc + (size_t)send;

        path[kend] = cand[o];
        if (bk[o] < 0) break;
        k    = bk[o];
        send = bs[o];
        kend = k;
    }
}

/* one ridge of one panel (docs/specs/panel-ridge-v1.md sect. 3): B by
 * rows, nk by nv; rows excluded have no candidates; k0 >= 0 forces the
 * seed's row. pick, q, hw, gap (nk each) are written where the ridge
 * runs, and okr marks those rows. Returns 1 for a ridge, 0 for none,
 * -1 when memory runs out. */
static int rg_ridge(const double *B, int nk, int nv, const double *cax, const double *lc,
                    int lo, int hi, const rg_par *p, const unsigned char *excl, int k0force,
                    int dbl, double *pick, double *q, double *hw, float *gap,
                    unsigned char *okr)
{
    int           *ncand = NULL, *cand = NULL, *path = NULL, *bk = NULL, *bs = NULL;
    double        *bn = NULL, *thr = NULL, *tmp = NULL, *S = NULL;
    unsigned char *has = NULL;
    int            k, i, mc = 1, k0 = -1, s0 = -1, side, rc = 0;
    double         best = -1.0;

    ncand = calloc((size_t)nk, sizeof *ncand);
    cand  = malloc((size_t)nk * (size_t)nv * sizeof *cand);
    path  = malloc((size_t)nk * sizeof *path);
    bn    = malloc((size_t)nk * (size_t)nv * sizeof *bn);
    thr   = malloc((size_t)nk * sizeof *thr);
    tmp   = malloc((size_t)nv * sizeof *tmp);
    if (ncand == NULL || cand == NULL || path == NULL || bn == NULL || thr == NULL ||
        tmp == NULL) { rc = -1; goto out; }

    /* the candidates (packed nv apart for now), the row-normalised
     * panel and the end threshold */
    for (k = 0; k < nk; k++) {
        const double *row = B + (size_t)k * (size_t)nv;
        double        mx  = 0.0, bg = rg_median(row, nv, tmp);

        for (i = 0; i < nv; i++) if (isfinite(row[i]) && row[i] > mx) mx = row[i];
        if (mx < 1e-30) mx = 1e-30;
        for (i = 0; i < nv; i++) bn[(size_t)k * (size_t)nv + (size_t)i] = row[i] / mx;
        thr[k] = p->bfac * bg > p->bmin ? p->bfac * bg : p->bmin;
        path[k] = -1;
        if (excl != NULL && excl[k]) continue;
        ncand[k] = rg_candidates(row, nv, lo, hi, bg, cax, p, cand + (size_t)k * (size_t)nv);
        if (ncand[k] > mc) mc = ncand[k];
    }
    /* the seed: the strongest candidate (of row k0force when given) */
    for (k = 0; k < nk; k++) {
        if (k0force >= 0 && k != k0force) continue;
        for (i = 0; i < ncand[k]; i++) {
            int iv = cand[(size_t)k * (size_t)nv + (size_t)i];

            if (B[(size_t)k * (size_t)nv + (size_t)iv] > best) {
                best = B[(size_t)k * (size_t)nv + (size_t)iv];
                k0   = k;
                s0   = i;
            }
        }
    }
    if (k0 < 0) goto out;
    /* the candidates repacked mc apart for the path search */
    if (mc < nv) {
        for (k = 1; k < nk; k++)
            memmove(cand + (size_t)k * (size_t)mc, cand + (size_t)k * (size_t)nv,
                    (size_t)ncand[k] * sizeof *cand);
    }
    S   = malloc((size_t)nk * (size_t)mc * sizeof *S);
    has = malloc((size_t)nk * (size_t)mc);
    bk  = malloc((size_t)nk * (size_t)mc * sizeof *bk);
    bs  = malloc((size_t)nk * (size_t)mc * sizeof *bs);
    if (S == NULL || has == NULL || bk == NULL || bs == NULL) { rc = -1; goto out; }
    rg_grow(nk, nv, mc, ncand, cand, bn, lc, p, k0, s0, +1, S, has, bk, bs, path);
    rg_grow(nk, nv, mc, ncand, cand, bn, lc, p, k0, s0, -1, S, has, bk, bs, path);

    /* the ends: outward from the seed, more than ngap= rows in a row off
     * the path or below the threshold end the ridge; shorter runs are
     * bridged */
    for (k = 0; k < nk; k++) okr[k] = 0;
    okr[k0] = 1;
    for (side = 0; side < 2; side++) {
        int dir = side == 0 ? 1 : -1, run = 0, last = k0, a, b;

        for (k = k0 + dir; k >= 0 && k < nk; k += dir) {
            int good = path[k] >= 0 &&
                       B[(size_t)k * (size_t)nv + (size_t)path[k]] >= thr[k];

            if (good) { run = 0; last = k; }
            else if (++run > p->ngap) break;
        }
        a = last < k0 ? last : k0;
        b = last < k0 ? k0 : last;
        for (k = a; k <= b; k++) okr[k] = 1;
    }
    /* the velocities: the path's; a row bridged off the path takes the
     * velocity interpolated in ln c between its neighbouring path rows,
     * and the panel at the nearest finite sample there, nan in a row
     * with none */
    for (k = 0; k < nk; k++) {
        const double *row = B + (size_t)k * (size_t)nv;
        int           iv;
        double        c;

        if (!okr[k]) continue;
        if (path[k] >= 0) {
            iv = path[k];
            c  = cax[iv];
            gap[k] = row[iv] >= thr[k] ? 0.0f : 1.0f;
        } else {
            int    ka = -1, kb = -1, t;
            double best_d = HUGE_VAL;

            for (t = k - 1; t >= 0; t--) if (okr[t] && path[t] >= 0) { ka = t; break; }
            for (t = k + 1; t < nk; t++) if (okr[t] && path[t] >= 0) { kb = t; break; }
            if (ka < 0) c = cax[path[kb]];
            else if (kb < 0) c = cax[path[ka]];
            else c = exp(lc[path[ka]] + (double)(k - ka) / (double)(kb - ka) *
                         (lc[path[kb]] - lc[path[ka]]));
            iv = -1;
            for (t = 0; t < nv; t++) {
                double d = fabs(cax[t] - c);

                if (isfinite(row[t]) && d < best_d) { best_d = d; iv = t; }
            }
            gap[k] = 1.0f;
        }
        pick[k] = nar(dbl, c);
        q[k]    = iv < 0 ? NAN : nar(dbl, row[iv]);
        hw[k]   = iv < 0 ? NAN : nar(dbl, rg_half_width(row, nv, iv, cax));
    }
    rc = 1;
out:
    free(ncand); free(cand); free(path); free(bn); free(thr); free(tmp);
    free(S); free(has); free(bk); free(bs);
    return rc;
}

int gb_tool_pickpanel(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    gb_file    *qf    = NULL;
    gb_file    *rf    = NULL;
    float      *data  = NULL;
    double     *ddat  = NULL;       /* a double input's panels */
    double     *pick  = NULL;
    double     *qual  = NULL;
    double     *pairs = NULL;
    double     *hwv   = NULL, *dscr = NULL;
    float      *gapv  = NULL, *scr = NULL;
    double     *bd    = NULL, *cax = NULL, *lc = NULL;
    unsigned char *okr = NULL;
    gb_file    *side[2] = { NULL, NULL };
    const char *qpath, *rpath = NULL, *spath[2] = { NULL, NULL }, *method;
    gb_axis     ax1, ax2;
    rg_par      rp;
    double      corr, qmin, nfac, nfloor = 0.0, f0, vmin, vmax;
    int         nd, nk, nv, blo, bhi, npan, pn, ax, ridge, which = 1, nnone = 0, q, dbl;
    int64_t     total, nbad = 0, first = -1, i64;
    ssize_t     got;
    int         rc = 0;
    static const char *const rkey[] = {
        "lam", "dlmax", "bfac", "bmin", "ngap", "gpen", "bias", "cfac", "prom", "edge",
        "hwmax", "ridge", "hwout", "gapout"
    };

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pickpanel"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pickpanel", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pickpanel"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pickpanel %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("pickpanel"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    corr   = gbcli_float(&a, "corr", 0.2);
    qmin   = gbcli_float(&a, "qmin", 0.0);
    nfac   = gbcli_float(&a, "nfac", 0.0);
    method = gbcli_str(&a, "method", "guided");
    ridge  = strcmp(method, "ridge") == 0;
    if (!ridge && strcmp(method, "guided") != 0) {
        fprintf(stderr, "pickpanel: method=%s is not guided or ridge\n", method);
        rc = 1;
        goto done;
    }
    /* a parameter of the other method is refused, not ignored */
    if (ridge && (gbcli_has(&a, "corr") || gbcli_has(&a, "qmin"))) {
        rc = fail_msg("corr= and qmin= belong to method=guided; method=ridge ends on bfac= "
                      "and bmin=");
        goto done;
    }
    if (ridge && gbcli_has(&a, "nfac")) {
        rc = fail_msg("nfac= belongs to method=guided");
        goto done;
    }
    for (q = 0; !ridge && q < (int)(sizeof rkey / sizeof rkey[0]); q++) {
        if (gbcli_has(&a, rkey[q])) {
            fprintf(stderr, "pickpanel: %s= belongs to method=ridge\n", rkey[q]);
            rc = 1;
            goto done;
        }
    }
    if (gbcli_output_named(&a, "qout", &qpath, &e) != 0 ||
        gbcli_output_named(&a, "refout", &rpath, &e) != 0 ||
        gbcli_output_named(&a, "hwout", &spath[0], &e) != 0 ||
        gbcli_output_named(&a, "gapout", &spath[1], &e) != 0) {
        rc = gbcli_fail("pickpanel", &e);
        goto done;
    }
    rp.lam   = gbcli_float(&a, "lam", 6.0);
    rp.dlmax = gbcli_float(&a, "dlmax", 0.2);
    rp.bfac  = gbcli_float(&a, "bfac", 3.0);
    rp.bmin  = gbcli_float(&a, "bmin", 0.02);
    rp.gpen  = gbcli_float(&a, "gpen", 0.3);
    rp.bias  = gbcli_float(&a, "bias", 0.5);
    rp.cfac  = gbcli_float(&a, "cfac", 3.0);
    rp.prom  = gbcli_float(&a, "prom", 0.05);
    rp.hwmax = gbcli_float(&a, "hwmax", 0.9);
    rp.ngap  = gbcli_int  (&a, "ngap", 2);
    rp.edge  = gbcli_int  (&a, "edge", 3);
    which    = gbcli_int  (&a, "ridge", 1);
    if (need_finite("lam", rp.lam) || need_finite("dlmax", rp.dlmax) ||
        need_finite("bfac", rp.bfac) || need_finite("bmin", rp.bmin) ||
        need_finite("gpen", rp.gpen) || need_finite("bias", rp.bias) ||
        need_finite("cfac", rp.cfac) || need_finite("prom", rp.prom) ||
        need_finite("hwmax", rp.hwmax)) {
        rc = 1;
        goto done;
    }
    if (!(rp.dlmax > 0.0) || !(rp.hwmax > 0.0) || rp.lam < 0.0 || rp.bfac < 0.0 ||
        rp.bmin < 0.0 || rp.gpen < 0.0 || rp.cfac < 0.0 || rp.prom < 0.0 || rp.ngap < 0 ||
        rp.edge < 0 || rp.ngap > 1000) {
        rc = fail_msg("dlmax= and hwmax= must be positive; lam=, bfac=, bmin=, gpen=, cfac=, "
                      "prom=, edge= and ngap= (at most 1000) not negative");
        goto done;
    }
    if (which != 1 && which != 2) {
        rc = fail_msg("ridge= is 1, the first ridge, or 2, the second");
        goto done;
    }
    if (need_finite("corr", corr) || need_finite("qmin", qmin) ||
        need_finite("nfac", nfac)) {
        rc = 1;
        goto done;
    }
    if (!(corr >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "pickpanel: corr=%s must not be negative\n",
                num(b1, corr));
        rc = 1;
        goto done;
    }
    if (!(qmin >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "pickpanel: qmin=%s must not be negative\n",
                num(b1, qmin));
        rc = 1;
        goto done;
    }
    if (!(nfac >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "pickpanel: nfac=%s must not be negative\n",
                num(b1, nfac));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("pickpanel", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    /* a double panel is held and picked in double, and its curves
     * written as double; a float one is held as float, as it always
     * was */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    nd = gb_ndim(in);
    if (nd < 2 || gb_axis_get(in, 2).n < 2) {
        rc = fail_msg("a panel needs phase velocity on axis 2");
        goto done;
    }
    /* nfac=0, the default, sets no floor and reads nothing of this */
    if (nfac > 0.0 && noise_floor(in, nfac, &nfloor) != 0) {
        rc = 1;
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    nk  = ax1.n;
    nv  = ax2.n;
    if (need_finite("o1", ax1.o) || need_finite("d1", ax1.d) ||
        need_finite("o2", ax2.o) || need_finite("d2", ax2.d)) {
        rc = 1;
        goto done;
    }
    if (!(ax2.d > 0.0) || !(ax2.o + (nv - 1) * ax2.d > 0.0)) {
        rc = fail_msg("the velocity axis must increase and end positive");
        goto done;
    }
    vmin = gbcli_has(&a, "vmin") ? gbcli_float(&a, "vmin", 0.0) : ax2.o;
    vmax = gbcli_has(&a, "vmax") ? gbcli_float(&a, "vmax", 0.0)
                                 : ax2.o + (nv - 1) * ax2.d;
    if (need_finite("vmin", vmin) || need_finite("vmax", vmax)) {
        rc = 1;
        goto done;
    }
    blo  = sat_int(ceil ((vmin - ax2.o) / ax2.d - 1e-9));
    bhi  = sat_int(floor((vmax - ax2.o) / ax2.d + 1e-9));
    if (blo < 0) blo = 0;
    if (bhi > nv - 1) bhi = nv - 1;
    if (bhi < blo) {
        rc = fail_msg("no velocity of the panel lies between vmin= and vmax=");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to pick from");
        goto done;
    }
    if (total / ((int64_t)nk * nv) > INT_MAX) {
        rc = fail_msg("more panels than an int can count");
        goto done;
    }
    npan  = (int)(total / ((int64_t)nk * nv));
    /* pairs hold one curve: each panel's keeps its own count of bins */
    if (rpath != NULL && npan > 1) {
        fprintf(stderr, "pickpanel: refout= writes the curve of one panel, and the input "
                "holds %d panels; window one out first\n", npan);
        rc = 1;
        goto done;
    }
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    pick  = calloc((size_t)nk * (size_t)npan, sizeof *pick);
    qual  = calloc((size_t)nk * (size_t)npan, sizeof *qual);
    if (rpath != NULL) pairs = malloc(2 * (size_t)nk * sizeof *pairs);
    if ((data == NULL && ddat == NULL) || pick == NULL || qual == NULL ||
        (rpath != NULL && pairs == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }
    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("pickpanel", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    /* a sample that is not finite is left out by either method, and
     * counted, the first named in file order */
    for (i64 = 0; i64 < total; i64++)
        if (!isfinite(pv(data, ddat, i64)) && nbad++ == 0) first = i64;
    if (ridge) {
        int iv;

        bd   = malloc((size_t)nk * (size_t)nv * sizeof *bd);
        cax  = malloc((size_t)nv * sizeof *cax);
        lc   = malloc((size_t)nv * sizeof *lc);
        okr  = malloc(2 * (size_t)nk);
        scr  = malloc((size_t)nk * sizeof *scr);
        dscr = malloc(3 * (size_t)nk * sizeof *dscr);
        hwv  = calloc((size_t)nk * (size_t)npan, sizeof *hwv);
        gapv = calloc((size_t)nk * (size_t)npan, sizeof *gapv);
        if (bd == NULL || cax == NULL || lc == NULL || okr == NULL || scr == NULL ||
            dscr == NULL || hwv == NULL || gapv == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        for (iv = 0; iv < nv; iv++) {
            cax[iv] = ax2.o + iv * ax2.d;
            lc[iv]  = cax[iv] > 0.0 ? log(cax[iv]) : 0.0;
        }
        /* ln c needs a positive velocity */
        while (blo <= bhi && !(cax[blo] > 0.0)) blo++;
    }

    for (pn = 0; pn < npan; pn++) {
        const float  *panel  = dbl ? NULL : data + (int64_t)pn * nk * nv;
        const double *dpanel = dbl ? ddat + (int64_t)pn * nk * nv : NULL;
        double       *pk     = pick + (int64_t)pn * nk;
        double       *qq     = qual + (int64_t)pn * nk;
        double        gmax   = 0.0, val;
        int           k, kg = 0, k0, iv;
        double        qcut, prev;

        if (ridge) {
            int k0f = -1, r;

            for (k = 0; k < nk; k++)
                for (iv = 0; iv < nv; iv++)
                    bd[(size_t)k * (size_t)nv + (size_t)iv] = pv(panel, dpanel,
                                                                 (int64_t)iv * nk + k);
            if (gbcli_has(&a, "f0")) {
                f0 = gbcli_float(&a, "f0", 0.0);
                if (need_finite("f0", f0)) {
                    rc = 1;
                    goto done;
                }
                k0f = sat_int(floor((f0 - ax1.o) / ax1.d + 0.5));
                if (k0f < 0) k0f = 0;
                if (k0f > nk - 1) k0f = nk - 1;
            }
            if (which == 1) {
                r = rg_ridge(bd, nk, nv, cax, lc, blo, bhi, &rp, NULL, k0f, dbl, pk, qq,
                             hwv + (int64_t)pn * nk, gapv + (int64_t)pn * nk, okr);
            } else {
                memset(dscr, 0, 3 * (size_t)nk * sizeof *dscr);
                memset(scr, 0, (size_t)nk * sizeof *scr);
                r = rg_ridge(bd, nk, nv, cax, lc, blo, bhi, &rp, NULL, k0f, dbl, dscr,
                             dscr + nk, dscr + 2 * nk, scr, okr);
                if (r > 0)
                    r = rg_ridge(bd, nk, nv, cax, lc, blo, bhi, &rp, okr, -1, dbl, pk, qq,
                                 hwv + (int64_t)pn * nk, gapv + (int64_t)pn * nk, okr + nk);
            }
            if (r < 0) { rc = fail_msg("out of memory"); goto done; }
            if (r == 0) nnone++;
            continue;
        }

        for (k = 0; k < nk; k++) {
            int best = argmax_v(panel, dpanel, nk, k, blo, bhi, &val);

            if (best >= 0 && (k == 0 || val > gmax)) { gmax = val; kg = k; }
        }
        /* the larger of the two floors ends the curve */
        qcut = qmin * gmax;
        if (nfloor > qcut) qcut = nfloor;
        if (gbcli_has(&a, "f0")) {
            f0 = gbcli_float(&a, "f0", 0.0);
            if (need_finite("f0", f0)) {
                rc = 1;
                goto done;
            }
            k0 = sat_int(floor((f0 - ax1.o) / ax1.d + 0.5));
            if (k0 < 0) k0 = 0;
            if (k0 > nk - 1) k0 = nk - 1;
        } else {
            k0 = kg;
        }
        iv = argmax_v(panel, dpanel, nk, k0, blo, bhi, &val);
        if (iv < 0 || val < qcut) continue;
        prev   = ax2.o + iv * ax2.d;
        pk[k0] = nar(dbl, prev);
        qq[k0] = val;
        walk(panel, dpanel, nk, nv, ax2.o, ax2.d, k0, +1, prev, corr, qcut,
             blo, bhi, dbl, pk, qq);
        walk(panel, dpanel, nk, nv, ax2.o, ax2.d, k0, -1, prev, corr, qcut,
             blo, bhi, dbl, pk, qq);
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pickpanel"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pickpanel", &e);
        goto done;
    }
    /* the velocity axis goes; the panel axes beyond it move down one */
    for (ax = 2; ax <= nd; ax++) {
        gb_axis nax;

        if (ax < nd) {
            nax = gb_axis_get(in, ax + 1);
        } else {
            nax.n = 1; nax.d = 1.0; nax.o = 0.0;
            nax.label = NULL; nax.unit = NULL;
        }
        if (gb_axis_set(out, ax, nax, &e) != 0) {
            rc = gbcli_fail("pickpanel", &e);
            goto done;
        }
    }
    if (gb_write_reals(out, pick, (size_t)nk * (size_t)npan, &e) < 0) {
        rc = gbcli_fail("pickpanel", &e);
        goto done;
    }
    if (qpath != NULL) {
        qf = gb_open_write(qpath, &e);
        if (qf == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
        if (gbcli_stamp(qf, gb_tool_find("pickpanel"), &a, 1, &e) != 0 ||
            gb_copy_meta(out, qf, &e) != 0 ||
            gb_write_reals(qf, qual, (size_t)nk * (size_t)npan, &e) < 0) {
            rc = gbcli_fail("pickpanel", &e);
            goto done;
        }
    }
    for (q = 0; q < 2; q++) {
        if (spath[q] == NULL) continue;
        side[q] = gb_open_write(spath[q], &e);
        if (side[q] == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
        /* gapout=, a flag, is float either way */
        if (gbcli_stamp(side[q], gb_tool_find("pickpanel"), &a, 1, &e) != 0 ||
            gb_copy_meta(out, side[q], &e) != 0 ||
            (q == 1 && dbl && gb_format_set(side[q], GB_NATIVE_FLOAT, &e) != 0) ||
            (q == 0 ? gb_write_reals(side[q], hwv, (size_t)nk * (size_t)npan, &e)
                    : gb_write_floats(side[q], gapv, (size_t)nk * (size_t)npan, &e)) < 0) {
            rc = gbcli_fail("pickpanel", &e);
            goto done;
        }
    }
    if (rpath != NULL) {
        int     npr = ref_pairs(pick, nk, ax1.o, ax1.d, dbl, pairs);
        gb_axis pa, pb;

        pa.n = 2;   pa.d = 1.0; pa.o = 0.0; pa.label = NULL; pa.unit = NULL;
        pb.n = npr; pb.d = 1.0; pb.o = 0.0; pb.label = NULL; pb.unit = NULL;
        rf = gb_open_write(rpath, &e);
        if (rf == NULL) { rc = gbcli_fail("pickpanel", &e); goto done; }
        if (gbcli_stamp(rf, gb_tool_find("pickpanel"), &a, 1, &e) != 0 ||
            gb_format_set(rf, gb_format_get(in), &e) != 0 ||
            gb_axis_set(rf, 1, pa, &e) != 0 || gb_axis_set(rf, 2, pb, &e) != 0 ||
            gb_write_reals(rf, pairs, 2 * (size_t)npr, &e) < 0) {
            rc = gbcli_fail("pickpanel", &e);
            goto done;
        }
    }
    if (nbad == 1)
        fprintf(stderr, "pickpanel: 1 panel sample is not finite and was left out "
                "(bin %d, velocity index %d, of panel %d)\n",
                (int)(first % nk), (int)(first / nk % nv), (int)(first / ((int64_t)nk * nv)));
    else if (nbad > 1)
        fprintf(stderr, "pickpanel: %lld panel samples are not finite and were left out "
                "(the first at bin %d, velocity index %d, of panel %d)\n",
                (long long)nbad, (int)(first % nk), (int)(first / nk % nv),
                (int)(first / ((int64_t)nk * nv)));
    if (ridge && nnone > 0)
        fprintf(stderr, "pickpanel: %d of %d panels hold no ridge%s\n", nnone, npan,
                gbcli_has(&a, "f0") ? " (a seed row at f0= without a candidate is none)" : "");

done:
    free(data);
    free(pick);
    free(qual);
    free(pairs);
    free(ddat);
    free(hwv); free(gapv); free(scr); free(dscr); free(bd); free(cax); free(lc); free(okr);
    gb_close(in, &e);
    if (rc != 0) {
        gb_discard(out); gb_discard(qf); gb_discard(side[0]); gb_discard(side[1]);
        gb_discard(rf);
    }
    gb_close(qf, &e);
    gb_close(rf, &e);
    gb_close(side[0], &e);
    gb_close(side[1], &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pickpanel", &e);
    gbcli_free(&a);
    return rc;
}
