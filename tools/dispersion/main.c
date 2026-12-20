/* the dispersion tool: A gather to a frequency by phase-velocity panel, the phase-shift transform.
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
 */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define KEY_LIVE  "dispersion_live"
#define KEY_NORM  "dispersion_norm"
#define KEY_FNORM "dispersion_fnorm"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "dispersion: %s\n", msg);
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
    fprintf(stderr, "dispersion: %s=%s is not finite\n", key, num(b, v));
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

/* sample k of a buffer held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double val(const float *f, const double *d, int64_t k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* an offset as it is held: narrowed to float unless the gather or x=
 * is double, as a float table of offsets always held it. */
static double held(double v, int xdbl)
{
    return xdbl ? v : (double)(float)v;
}


/* "gather g: " before a message about one row of x=, nothing when one
 * row of offsets serves every gather. */
static const char *where(char *buf, size_t len, int64_t r, int64_t xrows)
{
    if (xrows == 1) buf[0] = '\0';
    else            snprintf(buf, len, "gather %lld: ", (long long)r);
    return buf;
}

/* the spectra of one gather's kept traces over the band bins kmin to
 * kmax, divided by their magnitude under norm=y, and per bin the count
 * of traces whose spectrum is nonzero there. halfcomplex packing: bin
 * 0 at hc[0], bin k at (hc[2k-1], hc[2k]), nyquist of an even length
 * alone at hc[n-1]. 0, or -1 when the transform failed. */
static int spectra(const float *f, const double *d, int64_t base, int nin,
                   int nfft, double d1, const int *keep, int nkeep,
                   int kmin, int kmax, int norm, rfft_plan plan,
                   double *hc, double *spec, int *live)
{
    const int nk = kmax - kmin + 1;
    int       i, j, k;

    for (k = 0; k < nk; k++) live[k] = 0;
    for (j = 0; j < nkeep; j++) {
        int64_t tr = base + (int64_t)keep[j] * nin;

        for (i = 0; i < nin;  i++) hc[i] = val(f, d, tr + i);
        for (i = nin; i < nfft; i++) hc[i] = 0.0;
        if (rfft_forward(plan, hc, d1) != 0) return -1;
        for (k = kmin; k <= kmax; k++) {
            double re, im, mag;

            if (k == 0)                 { re = hc[0];        im = 0.0; }
            else if (2 * k == nfft)     { re = hc[nfft - 1]; im = 0.0; }
            else { re = hc[2 * k - 1]; im = hc[2 * k]; }
            mag = sqrt(re * re + im * im);
            if (mag > 0.0) live[k - kmin]++;
            if (norm) {
                if (mag > 0.0) { re /= mag; im /= mag; }
                else           { re = 0.0;  im = 0.0;  }
            }
            spec[((int64_t)j * nk + (k - kmin)) * 2]     = re;
            spec[((int64_t)j * nk + (k - kmin)) * 2 + 1] = im;
        }
    }
    return 0;
}

/* the fewest traces live at any bin of one gather. */
static int fewest(const int *live, int nk, int nkeep)
{
    int m = nkeep, k;

    for (k = 0; k < nk; k++)
        if (live[k] < m) m = live[k];
    return m;
}

/* the transform of one gather: for each velocity undo the moveout and
 * sum. the sum is over the traces live at the bin, so it is divided
 * by their count, never by the traces kept, under either norm=: a dead
 * trace adds nothing (the 2026-09-26 review, 4.3, and its ruling on
 * norm=n; park, miller and xia 1998). a double panel (dpan) is kept
 * and fnorm= divided in double, a float one (panel) in float. */
static void transform(const double *spec, const int *live, const double *ax,
                      int nkeep, int kmin, int kmax, double df, double vmin,
                      double dv, int nv, int fnorm, float *panel,
                      double *dpan)
{
    const int nk = kmax - kmin + 1;
    int       iv, j, k;

    for (iv = 0; iv < nv; iv++) {
        double c = vmin + iv * dv;

        for (k = kmin; k <= kmax; k++) {
            double w  = 2.0 * M_PI * k * df;
            double sr = 0.0, si = 0.0;

            for (j = 0; j < nkeep; j++) {
                double ph = w * ax[j] / c;
                double cs = cos(ph), sn = sin(ph);
                double re = spec[((int64_t)j * nk + (k - kmin)) * 2];
                double im = spec[((int64_t)j * nk + (k - kmin)) * 2 + 1];

                sr += re * cs - im * sn;
                si += re * sn + im * cs;
            }
            {
                const int cnt = live[k - kmin];

                if (dpan != NULL)
                    dpan[(int64_t)iv * nk + (k - kmin)] = cnt > 0
                        ? sqrt(sr * sr + si * si) / (double)cnt
                        : 0.0;
                else
                    panel[(int64_t)iv * nk + (k - kmin)] = cnt > 0
                        ? (float)(sqrt(sr * sr + si * si) / (double)cnt)
                        : 0.0f;
            }
        }
    }
    if (fnorm && dpan != NULL) {
        for (k = 0; k < nk; k++) {
            double m = 0.0;

            for (iv = 0; iv < nv; iv++)
                if (dpan[(int64_t)iv * nk + k] > m)
                    m = dpan[(int64_t)iv * nk + k];
            if (m > 0.0)
                for (iv = 0; iv < nv; iv++) dpan[(int64_t)iv * nk + k] /= m;
        }
    } else if (fnorm) {
        for (k = 0; k < nk; k++) {
            float m = 0.0f;

            for (iv = 0; iv < nv; iv++)
                if (panel[(int64_t)iv * nk + k] > m)
                    m = panel[(int64_t)iv * nk + k];
            if (m > 0.0f)
                for (iv = 0; iv < nv; iv++) panel[(int64_t)iv * nk + k] /= m;
        }
    }
}

/* what every gather of a call shares: the samples, the band, the
 * velocity axis, the traces kept per row of offsets, and a scratch
 * transform, spectrum, count and plan per thread. */
typedef struct {
    const float  *data;
    const double *ddat;
    const int    *keep;
    const int    *nkeep;
    const double *ax;
    double       *hc;
    double       *spec;
    int          *live;
    rfft_plan    *plan;
    int64_t       xrows;
    double        d1, df, vmin, dv;
    int           nin, n2, nfft, kmin, kmax, nv, norm, fnorm;
} job;

/* gathers g0 to g0 + nb - 1, each by one thread from start to end, so
 * the bytes do not depend on the thread count: their panels into a
 * block (panel or dpan), or with both NULL their live counts alone.
 * glive[b] takes gather g0 + b's fewest live traces. 0, or -1 when a
 * transform failed. */
static int run_gathers(const job *jb, int64_t g0, int64_t nb, int nuse,
                       float *panel, double *dpan, int *glive)
{
    const int     nk   = jb->kmax - jb->kmin + 1;
    const int64_t npan = (int64_t)nk * jb->nv;
    int           bad  = 0;
    int64_t       b;

    (void)nuse;
#ifdef _OPENMP
#pragma omp parallel for schedule(static) num_threads(nuse)
#endif
    for (b = 0; b < nb; b++) {
        int64_t g  = g0 + b;
        int64_t r  = jb->xrows == 1 ? 0 : g;
        int     th = 0;
        double *hc, *spec;
        int    *live;

#ifdef _OPENMP
        th = omp_get_thread_num();
#endif
        hc   = jb->hc   + (size_t)th * (size_t)jb->nfft;
        spec = jb->spec + (size_t)th * (size_t)jb->n2 * (size_t)nk * 2;
        live = jb->live + (size_t)th * (size_t)nk;
        if (spectra(jb->data, jb->ddat, g * jb->nin * jb->n2, jb->nin,
                    jb->nfft, jb->d1, jb->keep + r * jb->n2, jb->nkeep[r],
                    jb->kmin, jb->kmax, jb->norm, jb->plan[th], hc, spec,
                    live) != 0) {
            bad = 1;
            continue;
        }
        glive[b] = fewest(live, nk, jb->nkeep[r]);
        if (panel != NULL || dpan != NULL)
            transform(spec, live, jb->ax + r * jb->n2, jb->nkeep[r],
                      jb->kmin, jb->kmax, jb->df, jb->vmin, jb->dv, jb->nv,
                      jb->fnorm, panel != NULL ? panel + b * npan : NULL,
                      dpan != NULL ? dpan + b * npan : NULL);
    }
    return bad ? -1 : 0;
}

int gb_tool_dispersion(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *xf    = NULL;
    gb_file    *out   = NULL;
    float      *data  = NULL;    /* a float volume's samples */
    double     *ddat  = NULL;    /* a double volume's samples */
    float      *xoff  = NULL;    /* x= read as float */
    double     *xs    = NULL;    /* the offsets, a row per gather or one for all */
    double     *ax    = NULL;    /* per row, |x| of the traces kept */
    int        *keep  = NULL;    /* per row, the traces kept, in order */
    int        *nkeep = NULL;    /* per row, how many */
    int        *sided = NULL;    /* per row, whether the offsets carry both signs */
    int        *glive = NULL;    /* per gather, the fewest live traces at a bin */
    float      *panel = NULL;    /* a block of float panels */
    double     *dpan  = NULL;    /* a block of double panels */
    double     *hc    = NULL;
    double     *spec  = NULL;
    int        *live  = NULL;
    rfft_plan  *plan  = NULL;
    job         jb;
    const char *xpath, *xunit = NULL, *sides;
    gb_axis     ax1, ax2, oax;
    char        unit_buf[128], at[48];
    double      vmin, vmax, fmin, fmax, df, dv;
    int         nv, nin, n2, nfft, nf, kmin, kmax, nk, norm, fnorm, live_min;
    int         j, i, dbl, xdbl, nthr, nuse = 0, t;
    int64_t     total, ng, xrows = 1, r, npan, block, nb, done, g;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("dispersion"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("dispersion", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("dispersion"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("dispersion %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("dispersion"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "vmin") || !gbcli_has(&a, "vmax")) {
        rc = fail_msg("vmin= and vmax= must be given");
        goto done;
    }
    if (!gbcli_has(&a, "nv")) {
        rc = fail_msg("nv= must be given, the count of phase velocities");
        goto done;
    }
    vmin  = gbcli_float(&a, "vmin", 0.0);
    vmax  = gbcli_float(&a, "vmax", 0.0);
    nv    = gbcli_int  (&a, "nv",   0);
    fmin  = gbcli_float(&a, "fmin", 0.0);
    xpath = gbcli_str  (&a, "x",    NULL);
    sides = gbcli_str  (&a, "offsets", NULL);
    norm  = gbcli_bool (&a, "norm",  1);
    fnorm = gbcli_bool (&a, "fnorm", 0);
    if (need_finite("vmin", vmin) || need_finite("vmax", vmax) ||
        need_finite("fmin", fmin)) {
        rc = 1;
        goto done;
    }
    if (!(vmin > 0.0) || !(vmax > vmin)) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "dispersion: need 0 < vmin=%s < vmax=%s\n",
                num(b1, vmin), num(b2, vmax));
        rc = 1;
        goto done;
    }
    if (nv < 2) {
        fprintf(stderr, "dispersion: nv=%d must be at least 2\n", nv);
        rc = 1;
        goto done;
    }
    if (!(fmin >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "dispersion: fmin=%s must not be negative\n",
                num(b1, fmin));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("dispersion", &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("dispersion", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (gb_ndim(in) < 2) {
        rc = fail_msg("a gather needs traces on axis 2");
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    nin = ax1.n;
    n2  = ax2.n;
    if (nin < 2 || n2 < 2) {
        rc = fail_msg("a gather needs at least two samples and two traces");
        goto done;
    }
    /* a volume is gathers along axis 3 and up, each transformed alone
     * into a panel of its own (issue #551) */
    total = gb_size(in);
    ng    = total / ((int64_t)nin * n2);
    if (ng < 1) {
        rc = fail_msg("the input holds no gather");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "dispersion: d1=%s must be positive\n",
                num(b1, ax1.d));
        rc = 1;
        goto done;
    }
    /* time runs from the source: a two-sided lag gather, as offgather
     * writes one, starts before zero, and the transform would take
     * its acausal lags for arrivals (the first review of 2026-09-25,
     * 3.10). offsets= picks offsets by sign, not a lag branch. */
    if (ax1.o < 0.0) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "dispersion: axis 1 starts at o1=%s, before zero, "
                "as a two-sided lag gather does; run window min1=0 "
                "first\n", num(b1, ax1.o));
        rc = 1;
        goto done;
    }
    nfft = gbcli_has(&a, "pad") ? gbcli_int(&a, "pad", nin) : nin;
    if (nfft < nin) {
        fprintf(stderr, "dispersion: pad=%d is shorter than n1=%d\n",
                nfft, nin);
        rc = 1;
        goto done;
    }
    df   = 1.0 / ((double)nfft * ax1.d);
    nf   = nfft / 2 + 1;
    fmax = gbcli_has(&a, "fmax") ? gbcli_float(&a, "fmax", 0.0)
                                 : 0.5 / ax1.d;
    if (need_finite("fmax", fmax)) {
        rc = 1;
        goto done;
    }
    if (!(fmax >= fmin)) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "dispersion: fmax=%s is below fmin=%s\n",
                num(b1, fmax), num(b2, fmin));
        rc = 1;
        goto done;
    }
    kmin = sat_int(ceil (fmin / df - 1e-9));
    kmax = sat_int(floor(fmax / df + 1e-9));
    if (kmin < 0) kmin = 0;
    if (kmax > nf - 1) kmax = nf - 1;
    if (kmax < kmin) {
        rc = fail_msg("no frequency bin lies between fmin= and fmax=");
        goto done;
    }
    nk   = kmax - kmin + 1;
    npan = (int64_t)nk * nv;

    /* the volume is held whole; the panels a block at a time, as many
     * gathers as fit in 256 MB and at least one per thread, each
     * thread with its own transform, spectrum, counts and plan */
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    if (nthr < 1) nthr = 1;
    nuse  = ng < nthr ? (int)ng : nthr;
    block = ((int64_t)1 << 28) / (npan * (dbl ? 8 : 4));
    if (block < nuse) block = nuse;
    if (block > ng)   block = ng;
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dpan = malloc((size_t)(block * npan) * sizeof *dpan);
    } else {
        data  = malloc((size_t)total * sizeof *data);
        panel = malloc((size_t)(block * npan) * sizeof *panel);
    }
    hc    = malloc((size_t)nuse * (size_t)nfft * sizeof *hc);
    spec  = malloc((size_t)nuse * (size_t)n2 * (size_t)nk * 2 * sizeof *spec);
    live  = malloc((size_t)nuse * (size_t)nk * sizeof *live);
    glive = malloc((size_t)ng * sizeof *glive);
    plan  = calloc((size_t)nuse, sizeof *plan);
    if ((dbl ? ddat == NULL || dpan == NULL : data == NULL || panel == NULL) ||
        hc == NULL || spec == NULL || live == NULL || glive == NULL ||
        plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (t = 0; t < nuse; t++) {
        plan[t] = make_rfft_plan((size_t)nfft);
        if (plan[t] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }

    /* the offsets: from x=, or from axis 2. x= is a table of offsets,
     * not samples: the output's type follows the gather alone, and
     * the offsets are held as double when the gather or x= is double.
     * x= holds one row of n2 offsets for every gather, or a row per
     * gather (n1 = traces, n2 = gathers: issue #551). */
    if (xpath != NULL) {
        int64_t nx;

        xf = gb_open_read(xpath, &e);
        if (xf == NULL) { rc = gbcli_fail("dispersion", &e); goto done; }
        nx = gb_size(xf);
        if (nx == n2) {
            xrows = 1;
        } else if (ng > 1 && nx == (int64_t)n2 * ng) {
            xrows = ng;
        } else if (ng == 1) {
            fprintf(stderr, "dispersion: x= holds %lld offsets for %d "
                    "traces\n", (long long)nx, n2);
            rc = 1;
            goto done;
        } else {
            fprintf(stderr, "dispersion: x= holds %lld offsets for %lld "
                    "gathers of %d traces; give %d, one row for every "
                    "gather, or %lld, a row per gather\n", (long long)nx,
                    (long long)ng, n2, n2, (long long)n2 * ng);
            rc = 1;
            goto done;
        }
    }
    xdbl  = dbl || (xf != NULL && gb_real_kind(xf) == GB_REAL_DOUBLE);
    xs    = malloc((size_t)(xrows * n2) * sizeof *xs);
    ax    = malloc((size_t)(xrows * n2) * sizeof *ax);
    keep  = malloc((size_t)(xrows * n2) * sizeof *keep);
    nkeep = malloc((size_t)xrows * sizeof *nkeep);
    sided = malloc((size_t)xrows * sizeof *sided);
    if (!xdbl && xf != NULL) xoff = malloc((size_t)(xrows * n2) * sizeof *xoff);
    if (xs == NULL || ax == NULL || keep == NULL || nkeep == NULL ||
        sided == NULL || (!xdbl && xf != NULL && xoff == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if (xf != NULL) {
        size_t nx = (size_t)(xrows * n2);

        if ((xdbl ? gb_read_reals(xf, xs, nx, &e)
                  : gb_read_floats(xf, xoff, nx, &e)) < (ssize_t)nx) {
            rc = fail_msg("x= ended early");
            goto done;
        }
        if (!xdbl)
            for (r = 0; r < (int64_t)nx; r++) xs[r] = (double)xoff[r];
        xunit = gb_axis_get(xf, 1).unit;
    } else {
        for (j = 0; j < n2; j++) xs[j] = held(ax2.o + j * ax2.d, xdbl);
        xunit = ax2.unit;
        /* an axis 2 with no unit is not known to hold offsets: a
         * correlation volume's Receiver axis and a SEG-Y read's Trace
         * axis count traces, d2 = 1. say what is read and go on
         * (issue #372, ruled 2026-12-05). */
        if (xunit == NULL || xunit[0] == '\0') {
            const char *path = gbcli_input(&a, 0);
            int         lab  = ax2.label != NULL && ax2.label[0] != '\0';
            char        b1[GB_NUM_MAX], b2[GB_NUM_MAX];

            fprintf(stderr, "dispersion: axis 2 of %s (%s%s%s, o2=%s, "
                    "d2=%s, no unit2) is read as the offsets; if it does "
                    "not hold them, give one offset per trace with x=\n",
                    path != NULL ? path : "the input",
                    lab ? "label2=\"" : "no label2",
                    lab ? ax2.label : "", lab ? "\"" : "",
                    num(b1, ax2.o), num(b2, ax2.d));
        }
    }
    /* a nan offset leaves its trace out (issue #551: a volume's gathers
     * need not hold as many traces as one another); an infinite one is
     * refused */
    for (r = 0; r < xrows; r++)
        for (j = 0; j < n2; j++)
            if (isinf(xs[r * n2 + j])) {
                fprintf(stderr, "dispersion: %sx= gives trace %d an infinite "
                        "offset; a nan offset leaves a trace out\n",
                        where(at, sizeof at, r, xrows), j);
                rc = 1;
                goto done;
            }
    /* offsets=, side= before the ruling of 2026-09-26 and its alias
     * since: surface-wave-v1.md D1, ruled 2026-09-24. a one-sided
     * gather asks no question. a two-sided one must say what to do,
     * because folding is right for a split-spread shot gather and
     * quietly wrong for a directional noise field, where the branches
     * differ in amplitude and in apparent moveout through the source
     * distribution rather than the structure. */
    for (r = 0; r < xrows; r++) {
        int has_pos = 0, has_neg = 0;

        for (j = 0; j < n2; j++) {
            if (xs[r * n2 + j] > 0.0) has_pos = 1;
            if (xs[r * n2 + j] < 0.0) has_neg = 1;
        }
        sided[r] = has_pos && has_neg;
        if (sided[r] && sides == NULL) {
            fprintf(stderr, "dispersion: %sthe offsets carry both signs, so "
                    "offsets= must be given: fold images both branches by "
                    "|x|, causal keeps the positive offsets, acausal the "
                    "negative\n", where(at, sizeof at, r, xrows));
            rc = 1;
            goto done;
        }
    }
    if (sides != NULL &&
        strcmp(sides, "fold")   != 0 &&
        strcmp(sides, "causal") != 0 &&
        strcmp(sides, "acausal") != 0) {
        fprintf(stderr, "dispersion: offsets=%s is not fold, causal, or "
                "acausal\n", sides);
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("dispersion", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    /* the traces each row keeps, in order: those with an offset, and of
     * a two-sided row under offsets=causal or acausal one branch (D1).
     * offsets enter by magnitude: a wave arrives at |x|/c on either
     * side. */
    for (r = 0; r < xrows; r++) {
        const double *xr     = xs + r * n2;
        int          *kr     = keep + r * n2;
        double       *ar     = ax + r * n2;
        int           branch = sided[r] && sides != NULL &&
                               strcmp(sides, "fold") != 0;
        int           want_pos = branch && strcmp(sides, "causal") == 0;
        int           kept   = 0;

        for (j = 0; j < n2; j++) {
            double xj = xr[j];

            if (isnan(xj)) continue;
            if (branch && (want_pos ? !(xj > 0.0) : !(xj < 0.0))) continue;
            kr[kept] = j;
            ar[kept] = fabs(xj);
            kept++;
        }
        if (kept < 2) {
            if (branch)
                fprintf(stderr, "dispersion: %soffsets=%s leaves %d "
                        "trace%s; the transform needs at least two\n",
                        where(at, sizeof at, r, xrows), sides, kept,
                        kept == 1 ? "" : "s");
            else
                fprintf(stderr, "dispersion: %sx= leaves %d trace%s with an "
                        "offset, a nan leaving its trace out; the transform "
                        "needs at least two\n",
                        where(at, sizeof at, r, xrows), kept,
                        kept == 1 ? "" : "s");
            rc = 1;
            goto done;
        }
        nkeep[r] = kept;
        for (j = 0; j < kept; j++)
            for (i = j + 1; i < kept; i++)
                if (ar[j] == ar[i]) {
                    char b1[GB_NUM_MAX];

                    fprintf(stderr, "dispersion: %straces %d and %d are at "
                            "the same offset %s\n",
                            where(at, sizeof at, r, xrows), kr[j], kr[i],
                            num(b1, ar[j]));
                    rc = 1;
                    goto done;
                }
    }

    dv = (vmax - vmin) / (double)(nv - 1);
    jb.data  = data;
    jb.ddat  = ddat;
    jb.keep  = keep;
    jb.nkeep = nkeep;
    jb.ax    = ax;
    jb.hc    = hc;
    jb.spec  = spec;
    jb.live  = live;
    jb.plan  = plan;
    jb.xrows = xrows;
    jb.d1    = ax1.d;
    jb.df    = df;
    jb.vmin  = vmin;
    jb.dv    = dv;
    jb.nin   = nin;
    jb.n2    = n2;
    jb.nfft  = nfft;
    jb.kmin  = kmin;
    jb.kmax  = kmax;
    jb.nv    = nv;
    jb.norm  = norm;
    jb.fnorm = fnorm;

    /* the first block's panels before the output is opened; the
     * header's live count is the fewest over every gather, so the
     * gathers past the first block are counted now and transformed
     * a block at a time below */
    nb = block;
    if (run_gathers(&jb, 0, nb, nuse, panel, dpan, glive) != 0 ||
        (nb < ng && run_gathers(&jb, nb, ng - nb, nuse, NULL, NULL,
                                glive + nb) != 0)) {
        rc = fail_msg("the transform failed (out of memory)");
        goto done;
    }
    live_min = n2;
    for (g = 0; g < ng; g++)
        if (glive[g] < live_min) live_min = glive[g];

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("dispersion", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("dispersion"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("dispersion", &e);
        goto done;
    }
    oax.n     = nk;
    oax.d     = gb_snap(df);
    oax.o     = gb_snap(kmin * df);
    oax.label = "Frequency";
    if (ax1.unit == NULL || ax1.unit[0] == '\0') oax.unit = NULL;
    else if (strcmp(ax1.unit, "s") == 0)        oax.unit = "Hz";
    else {
        snprintf(unit_buf, sizeof unit_buf, "1/%s", ax1.unit);
        oax.unit = unit_buf;
    }
    /* how the panel was normalized goes with it, so that a reader
     * knows whether it is a coherence (pickpanel nfac=, D7) */
    if (gb_axis_set(out, 1, oax, &e) != 0 ||
        gb_put_int(out, KEY_LIVE, live_min, &e) != 0 ||
        gb_put_string(out, KEY_NORM,  norm  ? "y" : "n", &e) != 0 ||
        gb_put_string(out, KEY_FNORM, fnorm ? "y" : "n", &e) != 0) {
        rc = gbcli_fail("dispersion", &e);
        goto done;
    }
    {
        char    vunit[128];
        gb_axis vax;

        vax.n = nv; vax.d = gb_snap(dv); vax.o = vmin;
        vax.label = "Velocity";
        if (xunit != NULL && xunit[0] != '\0' &&
            ax1.unit != NULL && ax1.unit[0] != '\0') {
            snprintf(vunit, sizeof vunit, "%s/%s", xunit, ax1.unit);
            vax.unit = vunit;
        } else {
            vax.unit = NULL;
        }
        if (gb_axis_set(out, 2, vax, &e) != 0) {
            rc = gbcli_fail("dispersion", &e);
            goto done;
        }
    }
    for (done = 0; done < ng; done += nb) {
        nb = ng - done < block ? ng - done : block;
        if (done > 0 &&
            run_gathers(&jb, done, nb, nuse, panel, dpan, glive + done) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        if ((dbl ? gb_write_reals(out, dpan, (size_t)(nb * npan), &e)
                 : gb_write_floats(out, panel, (size_t)(nb * npan), &e)) < 0) {
            rc = gbcli_fail("dispersion", &e);
            goto done;
        }
    }

done:
    free(data);
    free(ddat);
    free(xoff);
    free(xs);
    free(ax);
    free(keep);
    free(nkeep);
    free(sided);
    free(glive);
    free(panel);
    free(dpan);
    free(hc);
    free(spec);
    free(live);
    if (plan != NULL) {
        for (t = 0; t < nuse; t++)
            if (plan[t] != NULL) destroy_rfft_plan(plan[t]);
        free(plan);
    }
    gb_close(in, &e);
    gb_close(xf, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("dispersion", &e);
    gbcli_free(&a);
    return rc;
}
