/* the fbpick tool: First breaks of a gather: AIC onsets in a window about a guide, refined against a pilot of neighbouring traces.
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

#define PROG "fbpick"

/* no multiply and add may fuse, so arm64 and x86-64 builds give the
 * same bits: clang on arm64 fuses them by default, and gcc does not
 * without an fma target */
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

/* the parameters of one call, times in seconds */
typedef struct {
    double v, t0;               /* the moveout guide t0 + |x| / v */
    double pre, post;           /* the first window about the guide */
    double rpre, rpost;         /* the window of the refinement */
    double cpre, cpost;         /* the correlation's window about the pilot's onset */
    double maxlag, ccmin, snrmin, snrwin, gap;
    int    nmed, gmed, niter;
} params;

/* the windows held to the trace's length, by their keys */
#define NWIN 9
static const char *const wkey[NWIN] = { "pre", "post", "rpre", "rpost", "cpre", "cpost", "maxlag", "snrwin", "gap" };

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

static int cmp_double(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

/* the samples of trace tr (n1 long) from i0 for nw, zero beyond it */
static void window_of(const double *tr, int n1, long i0, int nw, double *w)
{
    int  k;

    for (k = 0; k < nw; k++) {
        long i = i0 + k;
        w[k] = (i >= 0 && i < n1) ? tr[i] : 0.0;
    }
}

/* the AIC onset of a window of n (Maeda 1985): the split k from 2 to
 * n - 3 of least k ln var(x_0..x_{k-1}) + (n - k - 1) ln
 * var(x_k..x_{n-1}), the population variances floored at 1e-30, the
 * earliest of equal values; -1 for a window under 5 samples */
static int aic_onset(const double *w, int n, double *c1, double *c2)
{
    int    k, best = -1;
    double s1, s2, v1, v2, a, amin = 0.0;

    if (n < 5) return -1;
    c1[0] = w[0];
    c2[0] = w[0] * w[0];
    for (k = 1; k < n; k++) {
        c1[k] = c1[k - 1] + w[k];
        c2[k] = c2[k - 1] + w[k] * w[k];
    }
    for (k = 2; k < n - 2; k++) {
        s1 = c1[k - 1];
        s2 = c2[k - 1];
        v1 = s2 / k - (s1 / k) * (s1 / k);
        v2 = (c2[n - 1] - s2) / (n - k) - ((c1[n - 1] - s1) / (n - k)) * ((c1[n - 1] - s1) / (n - k));
        a  = k * log(v1 > 1e-30 ? v1 : 1e-30) + (n - k - 1) * log(v2 > 1e-30 ? v2 : 1e-30);
        if (best < 0 || a < amin) {
            amin = a;
            best = k;
        }
    }
    return best;
}

/* the rms of nw samples of tr from i0, zero beyond the trace */
static double rms_at(const double *tr, int n1, long i0, int nw)
{
    double s = 0.0;
    int    k;

    for (k = 0; k < nw; k++) {
        long i = i0 + k;
        if (i >= 0 && i < n1) s += tr[i] * tr[i];
    }
    return nw > 0 ? sqrt(s / nw) : 0.0;
}

/* a running median of t[0..n) along the traces, each side alone, of
 * size min(size, the side's finite count), the ends held, the element
 * at rank size/2 as an even size takes it; a trace of no finite value
 * takes the linear interpolation of its side's medians by index, held
 * at the ends. out is nan where a side has under 3 finite values */
static void side_median(const double *t, const int *side, int n, int size, double *out, double *buf, int *idx)
{
    int s, i, j, m, sz, h, q;

    for (i = 0; i < n; i++) out[i] = NAN;
    for (s = -1; s <= 1; s += 2) {
        m = 0;
        for (i = 0; i < n; i++)
            if (side[i] == s && isfinite(t[i])) idx[m++] = i;
        if (m < 3) continue;
        sz = size < m ? size : m;
        h  = sz / 2;
        for (i = 0; i < m; i++) {
            for (j = 0; j < sz; j++) {
                q = i - h + j;
                if (q < 0)  q = 0;
                if (q >= m) q = m - 1;
                buf[j] = t[idx[q]];
            }
            qsort(buf, (size_t)sz, sizeof *buf, cmp_double);
            out[idx[i]] = buf[h];
        }
        /* the side's traces of no value, by index between those of one */
        for (i = 0; i < n; i++) {
            int lo = -1, hi = -1;

            if (side[i] != s || isfinite(t[i])) continue;
            for (j = 0; j < m; j++) {
                if (idx[j] < i) lo = idx[j];
                if (idx[j] > i) { hi = idx[j]; break; }
            }
            /* np.interp's form, slope (x - x0) + y0 as one fused
             * multiply-add, exact on every machine: a guide half a
             * sample from two picks rounds to the sample numpy's
             * does */
            if (lo < 0)      out[i] = out[hi];
            else if (hi < 0) out[i] = out[lo];
            else             out[i] = fma((out[hi] - out[lo]) / (double)(hi - lo), (double)(i - lo), out[lo]);
        }
    }
}

/* the picks of one gather: tr holds its nt traces of n1 samples at
 * dt from o1, x their offsets; pick, cc and snr are written for every
 * trace, a trace beyond xmin= to xmax= or with no pick at zero */
static int pick_gather(const double *tr, int n1, double dt, double o1, int nt, const double *x, double xmin,
                       double xmax, const params *p, const double *gfile, double *pick, double *cc, double *snr)
{
    int    *use = NULL, *side = NULL, *idx = NULL;
    double *tc = NULL, *t1 = NULL, *gd = NULL, *pk = NULL, *cv = NULL, *sv = NULL, *w = NULL, *pil = NULL;
    double *c1 = NULL, *c2 = NULL, *buf = NULL;
    int     n = 0, i, j, it, k, nw, nl, nsnr, ngap, half, a0, a1, on, l, lag, rc = -1;
    long    i0;
    size_t  nwin;
    double  s, lim;

    nsnr = (int)(long)rint(p->snrwin / dt);
    ngap = (int)(p->gap / dt);
    nl   = (int)(long)rint(p->maxlag / dt);
    nw   = (int)(long)rint((p->pre + p->post) / dt);
    k    = (int)(long)rint((p->rpre + p->rpost) / dt);
    nwin = (size_t)(nw > k ? nw : k);
    /* a window that starts lim samples or more beyond either end of the
     * trace reads no sample of it, nor do its SNR's windows */
    lim  = (double)nwin + nsnr + ngap + nl + 1;
    use  = malloc((size_t)nt * sizeof *use);
    side = malloc((size_t)nt * sizeof *side);
    idx  = malloc((size_t)nt * sizeof *idx);
    tc   = malloc((size_t)nt * sizeof *tc);
    t1   = malloc((size_t)nt * sizeof *t1);
    gd   = malloc((size_t)nt * sizeof *gd);
    pk   = malloc((size_t)nt * sizeof *pk);
    cv   = malloc((size_t)nt * sizeof *cv);
    sv   = malloc((size_t)nt * sizeof *sv);
    buf  = malloc((size_t)nt * sizeof *buf);
    w    = malloc((size_t)nt * nwin * sizeof *w);
    pil  = malloc(nwin * sizeof *pil);
    c1   = malloc(nwin * sizeof *c1);
    c2   = malloc(nwin * sizeof *c2);
    if (!use || !side || !idx || !tc || !t1 || !gd || !pk || !cv || !sv || !buf || !w || !pil || !c1 || !c2)
        goto out;

    for (i = 0; i < nt; i++) {
        pick[i] = cc[i] = snr[i] = 0.0;
        if (fabs(x[i]) >= xmin && fabs(x[i]) <= xmax) use[n++] = i;
    }
    for (j = 0; j < n; j++) {
        i       = use[j];
        side[j] = x[i] > 0.0 ? 1 : (x[i] < 0.0 ? -1 : 0);
        tc[j]   = gfile != NULL ? gfile[i] : p->t0 + fabs(x[i]) / p->v;
    }

    /* 1. the AIC onset of each trace in its window about the guide */
    for (j = 0; j < n; j++) {
        const double *t = tr + (size_t)use[j] * (size_t)n1;

        /* a guide lim samples or more off the trace, or not finite, is
         * placed while a double, as a start past long has no conversion
         * (C11 6.3.1.4): its windows hold zeros, whose AIC splits at 2,
         * and its SNR is 0, as the samples would give */
        s = rint((tc[j] - p->pre - o1) / dt);
        if (!(s > -lim && s < (double)n1 + lim)) {
            t1[j] = pk[j] = o1 + (s + 2.0) * dt;
            sv[j] = cv[j] = 0.0;
            continue;
        }
        i0 = (long)s;
        window_of(t, n1, i0, nw, w);
        on = aic_onset(w, nw, c1, c2);
        if (on < 0) { t1[j] = sv[j] = NAN; continue; }
        t1[j] = o1 + (double)(i0 + on) * dt;
        sv[j] = rms_at(t, n1, i0 + on, nsnr) / (rms_at(t, n1, i0 - nsnr, nsnr) + 1e-30);
        pk[j] = t1[j];
        cv[j] = 0.0;
    }
    if (p->niter == 0) {
        for (j = 0; j < n; j++)
            if (isfinite(t1[j]) && sv[j] >= p->snrmin) {
                pick[use[j]] = t1[j];
                snr[use[j]]  = sv[j];
            }
        rc = 0;
        goto out;
    }
    for (j = 0; j < n; j++) if (!(sv[j] >= p->snrmin)) t1[j] = NAN;
    side_median(t1, side, n, p->nmed, gd, buf, idx);
    for (j = 0; j < n; j++) if (!isfinite(gd[j])) gd[j] = tc[j];

    /* 2. against a pilot: the neighbours of a side aligned on the
     * guide and stacked, the pilot's onset, and each trace's lag */
    nw   = (int)(long)rint((p->rpre + p->rpost) / dt);
    half = p->nmed / 2;
    for (it = 0; it < p->niter; it++) {
        for (j = 0; j < n; j++) {
            double rms = 0.0;
            double *row = w + (size_t)j * nwin;

            s  = rint((gd[j] - p->rpre - o1) / dt);
            i0 = s > -lim && s < (double)n1 + lim ? (long)s : -(long)nw;
            window_of(tr + (size_t)use[j] * (size_t)n1, n1, i0, nw, row);
            for (k = 0; k < nw; k++) rms += row[k] * row[k];
            rms = sqrt(rms / nw) + 1e-30;
            for (k = 0; k < nw; k++) row[k] /= rms;
        }
        for (j = 0; j < n; j++) {
            int    cnt = 0, b0, b1;
            double best = -2.0, pn, qn, dot;
            const double *row = w + (size_t)j * nwin;

            pk[j] = NAN;
            cv[j] = 0.0;
            for (k = 0; k < nw; k++) pil[k] = 0.0;
            b0 = j - half > 0 ? j - half : 0;
            b1 = j + half + 1 < n ? j + half + 1 : n;
            for (i = b0; i < b1; i++) {
                if (side[i] != side[j]) continue;
                for (k = 0; k < nw; k++) pil[k] += w[(size_t)i * nwin + (size_t)k];
                cnt++;
            }
            for (k = 0; k < nw; k++) pil[k] /= cnt;
            on = aic_onset(pil, nw, c1, c2);
            if (on < 0) continue;
            a0 = on - (int)(p->cpre / dt);
            a1 = on + (int)(p->cpost / dt);
            if (a0 < nl)      a0 = nl;
            if (a1 > nw - nl) a1 = nw - nl;
            if (a1 - a0 < 8) continue;
            pn = 0.0;
            for (k = a0; k < a1; k++) pn += pil[k] * pil[k];
            pn  = sqrt(pn);
            lag = 0;
            for (l = -nl; l <= nl; l++) {
                dot = qn = 0.0;
                for (k = a0; k < a1; k++) {
                    dot += pil[k] * row[k + l];
                    qn  += row[k + l] * row[k + l];
                }
                dot /= pn * sqrt(qn) + 1e-30;
                if (dot > best) { best = dot; lag = l; }
            }
            s     = rint((gd[j] - p->rpre - o1) / dt);
            pk[j] = o1 + (s + (double)(on + lag)) * dt;
            cv[j] = best;
        }
        for (j = 0; j < n; j++) {
            const double *t = tr + (size_t)use[j] * (size_t)n1;
            long ip;

            if (!isfinite(pk[j])) { sv[j] = 0.0; t1[j] = NAN; continue; }
            s     = rint((pk[j] - o1) / dt);
            ip    = s > -lim && s < (double)n1 + lim ? (long)s : -(long)nsnr;
            sv[j] = rms_at(t, n1, ip, nsnr) / (rms_at(t, n1, ip - ngap - nsnr, nsnr) + 1e-30);
            t1[j] = (cv[j] >= p->ccmin && sv[j] >= p->snrmin) ? pk[j] : NAN;
        }
        side_median(t1, side, n, p->gmed, gd, buf, idx);
        for (j = 0; j < n; j++) if (!isfinite(gd[j])) gd[j] = tc[j];
    }
    for (j = 0; j < n; j++)
        if (isfinite(t1[j])) {
            pick[use[j]] = t1[j];
            cc[use[j]]   = cv[j];
            snr[use[j]]  = sv[j];
        }
    rc = 0;

out:
    free(use); free(side); free(idx); free(tc); free(t1); free(gd); free(pk); free(cv); free(sv);
    free(buf); free(w); free(pil); free(c1); free(c2);
    return rc;
}

int gb_tool_fbpick(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *out = NULL;
    gb_axis     ax1, ax2, cax;
    params      p;
    const char *xpath = NULL, *gpath = NULL;
    double     *tr = NULL, *x = NULL, *gfile = NULL, *pick = NULL, *cc = NULL, *snr = NULL, *row = NULL;
    double      xmin, xmax, span;
    int         n1, n2, j;
    int64_t     total, nrest, r;
    ssize_t     got;
    char        b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];
    int         rc = 0;

    const double *wval[NWIN] = { &p.pre, &p.post, &p.rpre, &p.rpost, &p.cpre, &p.cpost, &p.maxlag, &p.snrwin,
                                 &p.gap };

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

    p.v      = gbcli_float(&a, "v", 0.0);
    p.t0     = gbcli_float(&a, "t0", 0.0);
    p.pre    = gbcli_float(&a, "pre", 0.05);
    p.post   = gbcli_float(&a, "post", 0.1);
    p.rpre   = gbcli_float(&a, "rpre", 0.04);
    p.rpost  = gbcli_float(&a, "rpost", 0.06);
    p.cpre   = gbcli_float(&a, "cpre", 0.01);
    p.cpost  = gbcli_float(&a, "cpost", 0.03);
    p.maxlag = gbcli_float(&a, "maxlag", 0.01);
    p.ccmin  = gbcli_float(&a, "ccmin", 0.6);
    p.snrmin = gbcli_float(&a, "snrmin", 2.0);
    p.snrwin = gbcli_float(&a, "snrwin", 0.02);
    p.gap    = gbcli_float(&a, "gap", 0.02);
    p.nmed   = gbcli_int(&a, "nmed", 11);
    p.gmed   = gbcli_int(&a, "gmed", 5);
    p.niter  = gbcli_int(&a, "niter", 2);
    xmin     = gbcli_float(&a, "xmin", 0.0);
    xmax     = gbcli_float(&a, "xmax", HUGE_VAL);
    xpath    = gbcli_str(&a, "x", NULL);
    gpath    = gbcli_str(&a, "guide", NULL);
    if (gpath == NULL && !(p.v > 0.0)) {
        gbcli_free(&a);
        return refuse("the guide is t0 + |x| / v, so v= (the first arrival's apparent velocity) must be given and "
                      "positive, or guide= must name a file of one time per trace");
    }
    if (!(p.pre >= 0.0 && p.post > 0.0 && p.rpre >= 0.0 && p.rpost > 0.0 && p.cpre >= 0.0 && p.cpost > 0.0
          && p.maxlag >= 0.0 && p.snrwin > 0.0 && p.gap >= 0.0)) {
        gbcli_free(&a);
        return refuse("pre=, rpre=, cpre=, maxlag= and gap= are not negative, and post=, rpost=, cpost= and snrwin= "
                      "are positive, all in seconds");
    }
    if (p.nmed < 1 || p.gmed < 1 || p.niter < 0 || xmax < xmin) {
        gbcli_free(&a);
        return refuse("nmed= and gmed= are counts of traces, 1 or more, niter= 0 or more, and xmin= at or below xmax=");
    }
    if (!isfinite(p.t0)) {
        fprintf(stderr, PROG ": t0=%s is not a time: t0= is the intercept of the guide t0 + |x| / v, a finite "
                "number of seconds (the manual's description says how the guide is placed)\n", num(b1, p.t0));
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = gb_ndim(in) >= 2 ? ax2.n : 1;
    span = ax1.d * (double)n1;
    if (n1 < 8 || !(ax1.d > 0.0) || !isfinite(ax1.o) || !isfinite(span)) {
        rc = refuse("a gather needs time on axis 1, eight samples or more at a positive interval, in seconds, o1 "
                    "and the trace's length n1 d1 finite");
        goto done;
    }
    /* each window is held to the trace while it is seconds: the part of
     * one longer reads only zeros, and one past int samples has no
     * conversion (C11 6.3.1.4) */
    for (j = 0; j < NWIN; j++)
        if (!(*wval[j] <= span)) {
            fprintf(stderr, PROG ": %s=%s is longer than the trace, %s s (n1=%d samples of %s s): pre=, post=, "
                    "rpre=, rpost=, cpre=, cpost=, maxlag=, snrwin= and gap= are times in seconds, each from 0 to "
                    "the trace's length (the manual's description says what each one sets)\n", wkey[j],
                    num(b1, *wval[j]), num(b2, span), n1, num(b3, ax1.d));
            rc = 1;
            goto done;
        }
    if ((int)(long)rint((p.pre + p.post) / ax1.d) < 5 || (int)(long)rint((p.rpre + p.rpost) / ax1.d) < 5) {
        rc = refuse("pre= plus post=, and rpre= plus rpost=, must span five samples or more");
        goto done;
    }
    total = gb_size(in);
    nrest = total / ((int64_t)n1 * n2);
    x     = malloc((size_t)n2 * sizeof *x);
    if (x == NULL) { rc = refuse("out of memory"); goto done; }
    if (xpath != NULL) {
        if (gbcli_read_offsets(PROG, xpath, n2, x, NULL, 0) != 0) { rc = 1; goto done; }
    } else {
        for (j = 0; j < n2; j++) x[j] = ax2.o + ax2.d * (double)j;
        gbcli_warn_trace_axis(in, PROG);
    }
    if (gpath != NULL) {
        gfile = malloc((size_t)n2 * sizeof *gfile);
        if (gfile == NULL) { rc = refuse("out of memory"); goto done; }
        if (gbcli_read_offsets(PROG, gpath, n2, gfile, NULL, 0) != 0) { rc = 1; goto done; }
    }

    tr   = malloc((size_t)n1 * (size_t)n2 * sizeof *tr);
    pick = malloc((size_t)n2 * sizeof *pick);
    cc   = malloc((size_t)n2 * sizeof *cc);
    snr  = malloc((size_t)n2 * sizeof *snr);
    row  = malloc((size_t)n2 * 3 * sizeof *row);
    if (!tr || !pick || !cc || !snr || !row) { rc = refuse("out of memory"); goto done; }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find(PROG), &a, 1, &e) != 0 || gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    memset(&cax, 0, sizeof cax);
    cax.n     = 3;
    cax.d     = 1.0;
    cax.label = "Column";
    if (gb_axis_set(out, 1, cax, &e) != 0 || gb_put_string(out, "fbpick_columns", "time,cc,snr", &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    for (r = 0; r < nrest; r++) {
        got = gb_read_reals(in, tr, (size_t)n1 * (size_t)n2, &e);
        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (got < (ssize_t)((size_t)n1 * (size_t)n2)) { rc = refuse("the input ended early"); goto done; }
        if (pick_gather(tr, n1, ax1.d, ax1.o, n2, x, xmin, xmax, &p, gfile, pick, cc, snr) != 0) {
            rc = refuse("out of memory");
            goto done;
        }
        for (j = 0; j < n2; j++) {
            row[3 * j]     = pick[j];
            row[3 * j + 1] = cc[j];
            row[3 * j + 2] = snr[j];
        }
        if (gb_write_reals(out, row, (size_t)n2 * 3, &e) < 0) { rc = gbcli_fail(PROG, &e); goto done; }
    }

done:
    free(tr);
    free(x);
    free(gfile);
    free(pick);
    free(cc);
    free(snr);
    free(row);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
