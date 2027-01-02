/* the ttfield tool: First-arrival travel-time fields from each station through a 3D velocity cube with topography.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, November 2026.
 * Updated January 2027.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc tt_lib.py
 *             and make_tt.py, a maintainer's program; fast marching after
 *             Sethian (1996), Proceedings of the National Academy of
 *             Sciences 93(4):1591-1595, doi:10.1073/pnas.93.4.1591, with
 *             the second-order stencil of Sethian (1999), Level Set
 *             Methods and Fast Marching Methods, Cambridge University
 *             Press, as scikit-fmm (BSD-3) computes it, observed as a
 *             black box.
 */
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"
#include "ttfield_core.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "ttfield: %s\n", msg);
    return 1;
}

/* what a table's depth or elevation is counted from, the key
 * vertical_from beside vertical (docs/specs/earthquake-location-v1.md
 * sect. 2, issue #713, ruled 2026-12-28): from is NULL where the table
 * says nothing, and datum the level's height above sea level where from
 * is "datum". */
typedef struct {
    const char *from;
    double      datum;
} vref;

#define VREF_DOC "the section \"Where a depth or an elevation is counted from\" of " \
                 "docs/specs/earthquake-location-v1.md"

static const char *vref_words(const vref *r, char *buf, size_t cap)
{
    char num[GB_NUM_MAX];

    if (strcmp(r->from, "ground") == 0)    return "from the ground surface";
    if (strcmp(r->from, "sealevel") == 0)  return "from sea level";
    if (strcmp(r->from, "ellipsoid") == 0) return "from the ellipsoid";
    if (gb_fmt_double(num, sizeof num, r->datum) < 0) snprintf(num, sizeof num, "?");
    snprintf(buf, cap, "from a datum %s m above sea level", num);
    return buf;
}

/* the reference what (stations= or the cube) says into r; 1 refused,
 * its line written */
static int vref_read(const gb_file *f, const char *what, vref *r)
{
    const char *v = NULL;

    r->from  = NULL;
    r->datum = 0.0;
    if (!gb_get_string(f, "vertical_from", &v) || v[0] == '\0') return 0;
    if (strcmp(v, "ground") != 0 && strcmp(v, "sealevel") != 0 && strcmp(v, "ellipsoid") != 0 &&
        strcmp(v, "datum") != 0) {
        fprintf(stderr, "ttfield: %s says vertical_from=\"%s\", which is none of \"ground\" (the ground surface at "
                "each point), \"sealevel\" (mean sea level), \"ellipsoid\" (the ellipsoid of the horizontal "
                "datum) and \"datum\" (a level vertical_datum metres above sea level) (" VREF_DOC ")\n", what, v);
        return 1;
    }
    r->from = v;
    if (strcmp(v, "datum") == 0 && (!gb_get_float(f, "vertical_datum", &r->datum) || !isfinite(r->datum))) {
        fprintf(stderr, "ttfield: %s says vertical_from=\"datum\" and gives no finite vertical_datum, the datum's "
                "height in metres above sea level (" VREF_DOC ")\n", what);
        return 1;
    }
    return 0;
}

/* whether two references that both say something differ */
static int vref_differ(const vref *a, const vref *b)
{
    return strcmp(a->from, b->from) != 0 || (strcmp(a->from, "datum") == 0 && a->datum != b->datum);
}

/* coordinate k of stations= held as float (f) or as double (d), the
 * other NULL: a float widens exactly. */
static double sta_at(const float *f, const double *d, int k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* the near field of one station, docs/specs/earthquake-location-v1.md
 * sect. 3 item 3: the box's grid and arrays */
typedef struct {
    tf_grid        g;
    tf_work        w;
    double        *spd, *slo, *ton;
    unsigned char *gnd;
} tf_fine;

typedef struct {
    double fine, r0, r0f, frac;
    int    boxh, boxup, boxdown, order;
} tf_par;

static int work_alloc(tf_work *w, int64_t n)
{
    w->cap  = n;
    w->phi  = malloc((size_t)n * sizeof *w->phi);
    w->t    = malloc((size_t)n * sizeof *w->t);
    w->flag = malloc((size_t)n);
    w->hpos = malloc((size_t)n * sizeof *w->hpos);
    w->heap = malloc((size_t)n * sizeof *w->heap);
    return (w->phi && w->t && w->flag && w->hpos && w->heap) ? 0 : -1;
}

static void work_free(tf_work *w)
{
    free(w->phi); free(w->t); free(w->flag); free(w->hpos); free(w->heap);
}

static int fine_alloc(tf_fine *f, const tf_par *p)
{
    int64_t n;

    memset(f, 0, sizeof *f);
    f->g.n1 = p->boxup + p->boxdown + 1;
    f->g.n2 = 2 * p->boxh + 1;
    f->g.n3 = 2 * p->boxh + 1;
    n = tf_size(&f->g);
    f->g.cz = malloc((size_t)f->g.n1 * sizeof(double));
    f->g.cx = malloc((size_t)f->g.n2 * sizeof(double));
    f->g.cy = malloc((size_t)f->g.n3 * sizeof(double));
    f->spd  = malloc((size_t)n * sizeof *f->spd);
    f->slo  = malloc((size_t)n * sizeof *f->slo);
    f->ton  = malloc((size_t)n * sizeof *f->ton);
    f->gnd  = malloc((size_t)n);
    if (!f->g.cz || !f->g.cx || !f->g.cy || !f->spd || !f->slo || !f->ton || !f->gnd) return -1;
    return work_alloc(&f->w, n);
}

static void fine_free(tf_fine *f)
{
    free(f->g.cz); free(f->g.cx); free(f->g.cy);
    free(f->spd); free(f->slo); free(f->ton); free(f->gnd);
    work_free(&f->w);
}

/* the ground indicator interpolated as the slowness is */
static double interp_u8(const tf_grid *g, const unsigned char *v, double x, double y, double z)
{
    double fx = tf_clip((x - g->o2) / g->d2, 0.0, g->n2 - 1.000001);
    double fy = tf_clip((y - g->o3) / g->d3, 0.0, g->n3 - 1.000001);
    double fz = tf_clip((z - g->o1) / g->d1, 0.0, g->n1 - 1.000001);
    int    ix = (int)floor(fx), iy = (int)floor(fy), iz = (int)floor(fz);
    double ax = fx - ix, ay = fy - iy, az = fz - iz;
    double wz[2], wy[2], wx[2], out = 0.0;
    int    a, b, c;

    wz[0] = 1 - az; wz[1] = az;
    wy[0] = 1 - ay; wy[1] = ay;
    wx[0] = 1 - ax; wx[1] = ax;
    for (a = 0; a < 2; a++)
        for (b = 0; b < 2; b++)
            for (c = 0; c < 2; c++) {
                int64_t k = (int64_t)(iz + a) + (int64_t)g->n1 * ((int64_t)(ix + c) + (int64_t)g->n2 * (iy + b));

                out = out + wz[a] * wy[b] * wx[c] * (double)v[k];
            }
    return out;
}

/* the time of coarse node (k, i, j) of the layer next above the box's
 * top, sect. 3 item 4: the box's time read at the node, or at the top
 * face under it, plus its height above that face at its slowness */
static double above_time(const tf_grid *g, const tf_fine *f, const double *slo, double fz0, int k, int i, int j)
{
    const int64_t m  = (int64_t)k + (int64_t)g->n1 * ((int64_t)i + (int64_t)g->n2 * j);
    const double  ze = -g->cz[k];
    const double  t  = tf_interp(&f->g, f->ton, g->cx[i], g->cy[j], g->cz[k]);

    return ze > fz0 ? t + (ze - fz0) * slo[m] : t;
}

/* one station's field on the coarse grid into w->t, NaN off the ground:
 * sect. 3 items 2 to 4. 0, or the code of what refused it. */
static int station_field(const tf_grid *g, tf_work *w, tf_fine *f, const double *spd1,
                         const double *slo, const unsigned char *gnd, const tf_par *p,
                         double sx, double sy, double sz)
{
    const int64_t n = tf_size(g);
    double        tc;
    int64_t       q;
    int           k, i, j, rc;

    if (p->fine <= 0.0) {
        /* one level: the start radius r0 node spacings, or the station's
         * height above the ground of its column plus a spacing */
        int    ix = (int)tf_clip(rint((sx - g->o2) / g->d2), 0, g->n2 - 1);
        int    iy = (int)tf_clip(rint((sy - g->o3) / g->d3), 0, g->n3 - 1);
        int    top = -1;
        double r0;

        for (k = 0; k < g->n1; k++)
            if (gnd[(int64_t)k + (int64_t)g->n1 * ((int64_t)ix + (int64_t)g->n2 * iy)]) { top = k; break; }
        if (top < 0) return 1;
        r0 = p->r0 * g->dshell;
        if ((g->cz[top] - sz) + g->d1 > r0) r0 = (g->cz[top] - sz) + g->d1;
        rc = tf_field_one(g, w, spd1, slo, gnd, sx, sy, sz, r0, p->order, &tc);
        return rc == 0 ? 0 : rc + 1;
    } else {
        /* two levels: the near field on a fine box, then the coarse march
         * from one of its isochrons */
        const double hf = p->fine, half = p->boxh * hf, up = p->boxup * hf;
        const double a0 = -half, dlt = (a0 + hf) - a0;
        const double ztop_e = -sz + up;
        tf_grid     *fg = &f->g;
        int64_t      nf = tf_size(fg);
        int          mx = fg->n2 / 2, my = fg->n3 / 2, top = -1, any = 0, ku;
        int          lo[3], hi[3];
        double       r0, tmin = DBL_MAX, tmax = -DBL_MAX, fz0, fzl, tfc;

        for (i = 0; i < fg->n2; i++) fg->cx[i] = sx + (a0 + i * dlt);
        for (j = 0; j < fg->n3; j++) fg->cy[j] = sy + (a0 + j * dlt);
        for (k = 0; k < fg->n1; k++) fg->cz[k] = -(ztop_e - (0.0 + k * hf));
        fg->o1 = fg->cz[0]; fg->o2 = fg->cx[0]; fg->o3 = fg->cy[0];
        fg->d1 = fg->d2 = fg->d3 = fg->cx[1] - fg->cx[0];
        fg->h1 = fg->h2 = fg->h3 = hf;
        fg->dshell = hf;
        /* the box's nodes are finite and apart before any is read: a node
         * past the largest double, or a spacing that rounds to 0 at the
         * station's coordinates, made an index of nan, a cast without a
         * value (C11 6.3.1.4). the nodes run monotone along each axis, so
         * the ends hold for the rest */
        if (!isfinite(fg->cx[0]) || !isfinite(fg->cx[fg->n2 - 1]) || !isfinite(fg->cy[0]) ||
            !isfinite(fg->cy[fg->n3 - 1]) || !isfinite(fg->cz[0]) || !isfinite(fg->cz[fg->n1 - 1]))
            return 8;
        if (!(fg->d1 > 0)) return 7;
        for (j = 0; j < fg->n3; j++)
            for (i = 0; i < fg->n2; i++)
                for (k = 0; k < fg->n1; k++) {
                    int64_t m = (int64_t)k + (int64_t)fg->n1 * ((int64_t)i + (int64_t)fg->n2 * j);
                    double  s = tf_interp(g, slo, fg->cx[i], fg->cy[j], fg->cz[k]);

                    f->gnd[m] = interp_u8(g, gnd, fg->cx[i], fg->cy[j], fg->cz[k]) >= 0.5;
                    f->ton[m] = 1.0 / s;
                }
        for (k = 0; k < fg->n1; k++)
            if (f->gnd[(int64_t)k + (int64_t)fg->n1 * ((int64_t)mx + (int64_t)fg->n2 * my)]) { top = k; break; }
        if (top < 0) return 4;
        r0 = p->r0f * hf;
        if ((fg->cz[top] - sz) + hf > r0) r0 = (fg->cz[top] - sz) + hf;
        if (tf_slowness_filled(fg, f->ton, f->gnd, f->slo) != 0) return 9;
        for (q = 0; q < nf; q++) f->spd[q] = f->gnd[q] ? f->ton[q] : 1.0;
        rc = tf_field_one(fg, &f->w, f->spd, f->slo, f->gnd, sx, sy, sz, r0, p->order, &tfc);
        if (rc != 0) return rc + 1;
        /* the earliest time on the box's sides and bottom */
        for (j = 0; j < fg->n3; j++)
            for (i = 0; i < fg->n2; i++)
                for (k = 0; k < fg->n1; k++) {
                    int64_t m = (int64_t)k + (int64_t)fg->n1 * ((int64_t)i + (int64_t)fg->n2 * j);
                    double  t = f->w.t[m];

                    if (isnan(t)) continue;
                    if (t > tmax) tmax = t;
                    if (!(j == 0 || j == fg->n3 - 1 || i == 0 || i == fg->n2 - 1 || k == fg->n1 - 1)) continue;
                    if (t < tmin) tmin = t;
                }
        if (!(tmin < DBL_MAX)) return 5;
        tc = p->frac * tmin;
        for (q = 0; q < nf; q++) f->ton[q] = isnan(f->w.t[q]) ? tmax : f->w.t[q];
        /* the coarse nodes inside the box, less a fine spacing */
        fz0 = ztop_e - 0.0;
        fzl = ztop_e - (0.0 + (fg->n1 - 1) * hf);
        /* ground above the box: the level comes no later than the
         * earliest time of the layer next above the box's top, taken at
         * its ground nodes that lie over ground inside the box, so that
         * no node inside the level has ground above it without a time */
        ku = g->n1 - 1;
        while (ku >= 0 && -g->cz[ku] < fz0 - hf) ku--;
        if (ku + 1 >= g->n1 || !(-g->cz[ku + 1] > fzl + hf)) ku = -1;
        for (j = 0; ku >= 0 && j < g->n3; j++) {
            if (!(fabs(g->cy[j] - sy) < half - hf)) continue;
            for (i = 0; i < g->n2; i++) {
                int64_t m = (int64_t)ku + (int64_t)g->n1 * ((int64_t)i + (int64_t)g->n2 * j);
                double  ta;

                if (!(fabs(g->cx[i] - sx) < half - hf) || !gnd[m] || !gnd[m + 1]) continue;
                ta = above_time(g, f, slo, fz0, ku, i, j);
                if (ta < tc) tc = ta;
            }
        }
        for (q = 0; q < n; q++) w->phi[q] = 1.0;
        lo[0] = g->n1; hi[0] = 0; lo[1] = g->n2; hi[1] = 0; lo[2] = g->n3; hi[2] = 0;
        for (j = 0; j < g->n3; j++) {
            if (!(fabs(g->cy[j] - sy) < half - hf)) continue;
            for (i = 0; i < g->n2; i++) {
                if (!(fabs(g->cx[i] - sx) < half - hf)) continue;
                for (k = 0; k < g->n1; k++) {
                    double  ze = -g->cz[k];
                    int64_t m  = (int64_t)k + (int64_t)g->n1 * ((int64_t)i + (int64_t)g->n2 * j);
                    double  ti;

                    if (!gnd[m] || !(k == ku ? gnd[m + 1] : ze < fz0 - hf && ze > fzl + hf)) continue;
                    ti = k == ku ? above_time(g, f, slo, fz0, k, i, j) : tf_interp(fg, f->ton, g->cx[i], g->cy[j], g->cz[k]);
                    w->phi[m] = ti - tc;
                    if (w->phi[m] < 0) any = 1;
                    if (k < lo[0]) lo[0] = k;
                    if (k + 1 > hi[0]) hi[0] = k + 1;
                    if (i < lo[1]) lo[1] = i;
                    if (i + 1 > hi[1]) hi[1] = i + 1;
                    if (j < lo[2]) lo[2] = j;
                    if (j + 1 > hi[2]) hi[2] = j + 1;
                }
            }
        }
        if (!any) return 6;
        tf_march(g, w, spd1, gnd, lo, hi, p->order);
        for (q = 0; q < n; q++) {
            if (!gnd[q]) { w->t[q] = NAN; continue; }
            if (w->phi[q] < 0) { w->t[q] = w->phi[q] + tc; continue; }
            w->t[q] = w->flag[q] == TF_FROZEN ? w->t[q] + tc : NAN;
        }
        return 0;
    }
}

static const char *why_refused(int rc)
{
    switch (rc) {
    case 1:  return "its column has no ground";
    case 2:  return "no ground node lies within the start radius";
    case 3:  return "no ground node lies on the start shell";
    case 4:  return "the near-field box has no ground below the station";
    case 5:  return "no node of the near-field box's sides or bottom was reached";
    case 6:  return "no coarse node lies inside the near-field isochron: widen the box";
    case 7:  return "its near-field box's spacing, fine= metres, rounds to 0 at its coordinates, where a double's "
                    "step is wider: give a larger fine=, or the cube and stations= in a local frame (fine= in the manual)";
    case 8:  return "its near-field box reaches past the largest double, about 1.8e308 m: the box is boxh= fine= "
                    "spacings to each side, boxup= above and boxdown= below; give a smaller fine= or box, or the "
                    "cube and stations= in a local frame (fine= in the manual)";
    case 9:  return "out of memory";
    default: return "the march failed";
    }
}

int gb_tool_ttfield(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in = NULL, *sf = NULL, *out = NULL;
    float         *sta = NULL, *res = NULL;
    double        *dsta = NULL, *dres = NULL;      /* stations= and the fields, double */
    double        *spd1 = NULL, *slo = NULL;
    unsigned char *gnd = NULL;
    tf_work       *ws = NULL;
    tf_fine       *fs = NULL;
    int           *code = NULL;
    tf_grid        g;
    tf_par         p;
    gb_axis        ax[3];
    vref           vsta = { NULL, 0.0 }, vcube = { NULL, 0.0 }, vsaid = { NULL, 0.0 };
    const char    *spath;
    double         air, t0, box = 0.0;
    int64_t        n, q, nfill_all = 0, nout, budget, shared, per, nb1 = 0, nb2 = 0;
    long           nfall_all = 0;
    int            nsta, step, m1, m2, m3, s, k, nthr = 1, nthr_max = 1, rc = 0, ndone = 0, tty, dbl = 0;

    memset(&g, 0, sizeof g);
    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("ttfield"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("ttfield", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("ttfield"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("ttfield %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("ttfield"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    spath     = gbcli_str  (&a, "stations", NULL);
    air       = gbcli_float(&a, "air", 0.0);
    p.order   = gbcli_int  (&a, "order", 2);
    p.r0      = gbcli_float(&a, "r0", 10.0);
    p.fine    = gbcli_float(&a, "fine", 0.0);
    p.boxh    = gbcli_int  (&a, "boxh", 50);
    p.boxup   = gbcli_int  (&a, "boxup", 10);
    p.boxdown = gbcli_int  (&a, "boxdown", 60);
    p.r0f     = gbcli_float(&a, "r0f", 3.0);
    p.frac    = gbcli_float(&a, "frac", 0.8);
    step      = gbcli_int  (&a, "step", 1);
    if (spath == NULL) { rc = fail_msg("stations= must be given, the station coordinates"); goto done; }
    if (p.order != 1 && p.order != 2) { rc = fail_msg("order= is 1 or 2"); goto done; }
    if (!isfinite(air) || !isfinite(p.r0) || !isfinite(p.fine) || !isfinite(p.r0f) || !isfinite(p.frac)) {
        rc = fail_msg("air=, r0=, fine=, r0f= and frac= must be finite");
        goto done;
    }
    if (!(p.r0 > 0) || p.fine < 0 || step < 1) {
        rc = fail_msg("need r0 positive, fine not negative and step at least 1");
        goto done;
    }
    if (p.fine > 0 && (p.boxh < 2 || p.boxup < 1 || p.boxdown < 2 || !(p.r0f > 0) || !(p.frac > 0 && p.frac <= 1))) {
        rc = fail_msg("with fine=, need boxh at least 2, boxup at least 1, boxdown at least 2, r0f positive and 0 < frac <= 1");
        goto done;
    }
    /* the box's axis lengths in int64: in int, 2 boxh + 1 and boxup + boxdown + 1 overflowed past about 1e9 */
    if (p.fine > 0) {
        nb1 = (int64_t)p.boxup + p.boxdown + 1;
        nb2 = 2 * (int64_t)p.boxh + 1;
        if (nb1 > INT_MAX || nb2 > INT_MAX) {
            fprintf(stderr, "ttfield: boxh=%d, boxup=%d and boxdown=%d make a near-field box of %lld nodes across and "
                    "%lld down: the box is boxh= fine= spacings to each side, boxup= above and boxdown= below, each "
                    "axis must hold at most 2147483647 nodes, and the whole box must fit mem= (fine= in the manual)\n",
                    p.boxh, p.boxup, p.boxdown, (long long)nb2, (long long)nb1);
            rc = 1;
            goto done;
        }
        /* the box's nodes, as the cube's, are held to the marcher's int32 heap indexes; nb2 * nb2 fits int64,
         * and nb1 nb2 nb2 > INT32_MAX exactly when nb2 nb2 > INT32_MAX / nb1 */
        if (nb2 * nb2 > INT32_MAX / nb1) {
            fprintf(stderr, "ttfield: boxh=%d, boxup=%d and boxdown=%d make a near-field box of %lld by %lld by %lld "
                    "nodes, more than the marcher's heap indexes (2^31): the box is boxh= fine= spacings to each side, "
                    "boxup= above and boxdown= below; give a smaller box (fine= in the manual)\n",
                    p.boxh, p.boxup, p.boxdown, (long long)nb2, (long long)nb2, (long long)nb1);
            rc = 1;
            goto done;
        }
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("ttfield", &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("ttfield", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    for (k = 0; k < 3; k++) ax[k] = gb_axis_get(in, k + 1);
    n = gb_size(in);
    if (gb_ndim(in) > 3 || n != (int64_t)ax[0].n * ax[1].n * ax[2].n) {
        rc = fail_msg("the velocity is one cube: depth on axis 1, x on axis 2, y on axis 3");
        goto done;
    }
    if (ax[0].n < 3 || ax[1].n < 3 || ax[2].n < 3) {
        rc = fail_msg("the cube needs at least three nodes on each axis");
        goto done;
    }
    if (n > INT32_MAX) { rc = fail_msg("the cube holds more nodes than the marcher's heap indexes (2^31)"); goto done; }
    for (k = 0; k < 3; k++)
        if (!(ax[k].d > 0) || !isfinite(ax[k].o)) {
            fprintf(stderr, "ttfield: axis %d needs a positive d%d and a finite o%d (depth increases down)\n", k + 1, k + 1, k + 1);
            rc = 1;
            goto done;
        }
    /* an interval of inf passes the test above, and a node's index
     * (x - o) / d was then inf / inf, a cast of nan (C11 6.3.1.4) */
    for (k = 0; k < 3; k++)
        if (!isfinite(ax[k].d)) {
            char b[GB_NUM_MAX];

            if (gb_fmt_double(b, sizeof b, ax[k].d) < 0) snprintf(b, sizeof b, "?");
            fprintf(stderr, "ttfield: axis %d has d%d=%s: the cube's spacings are the metres between its nodes, "
                    "each positive and finite (the manual's description says what the cube holds)\n", k + 1, k + 1, b);
            rc = 1;
            goto done;
        }

    sf = gb_open_read(spath, &e);
    if (sf == NULL) { rc = gbcli_fail("ttfield", &e); goto done; }
    if (gb_real_kind(sf) == GB_REAL_NONE) {
        rc = gb_refuse_type("ttfield", sf, NULL,
                            "stations= is not float or double data");
        goto done;
    }
    /* the fields are double when the cube or stations= is */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE || gb_real_kind(sf) == GB_REAL_DOUBLE;
    if (gb_axis_get(sf, 1).n != 3 || gb_size(sf) < 3 || gb_size(sf) % 3 != 0 || gb_size(sf) / 3 > INT_MAX) {
        rc = fail_msg("stations= must be n1=3 (x, y, depth) by n2=stations");
        goto done;
    }
    /* the third column is depth, positive down, where datavec recs=
     * reads elevation, positive up: the key vertical= says which one a
     * table holds. the other quantity is refused, and a table that
     * says nothing is read as before and said (issue #371, ruled
     * 2026-12-05). */
    {
        const char *vert = NULL;

        if (!gb_get_string(sf, "vertical", &vert) || vert[0] == '\0') {
            fprintf(stderr, "ttfield: stations= does not say whether its third column is elevation or depth "
                    "(no vertical= in its header) and is taken for depth, positive down\n");
        } else if (strcmp(vert, "elevation") == 0) {
            rc = fail_msg("stations= holds elevation, positive up (vertical=\"elevation\" in its header), and "
                          "ttfield reads depth, positive down; give the stations' depths under "
                          "vertical=\"depth\"");
            goto done;
        } else if (strcmp(vert, "depth") != 0) {
            fprintf(stderr, "ttfield: stations= says vertical=\"%s\", which is neither \"elevation\" nor "
                    "\"depth\"\n", vert);
            rc = 1;
            goto done;
        }
    }
    /* what the stations' depths and the cube's depth axis are counted
     * from: two that say different things are refused, naming both, and
     * the one said rides on the fields for hypoloc and ddreloc (issue
     * #713, ruled 2026-12-28) */
    if (vref_read(sf, "stations=", &vsta) || vref_read(in, "the cube", &vcube)) { rc = 1; goto done; }
    if (vsta.from != NULL && vcube.from != NULL && vref_differ(&vsta, &vcube)) {
        char b1[GB_NUM_MAX + 64], b2[GB_NUM_MAX + 64], num[GB_NUM_MAX] = "";

        if (strcmp(vcube.from, "datum") == 0 && gb_fmt_double(num, sizeof num, vcube.datum) < 0)
            snprintf(num, sizeof num, "?");
        fprintf(stderr, "ttfield: stations= counts its depths %s (vertical_from=\"%s\") and the cube its depth "
                "axis %s (vertical_from=\"%s\"), so the stations would be placed in the cube off by the "
                "difference; shift the depths of stations= to the cube's reference and set its key with gb put "
                "vertical_from=%s%s%s (" VREF_DOC ")\n",
                vref_words(&vsta, b1, sizeof b1), vsta.from, vref_words(&vcube, b2, sizeof b2), vcube.from,
                vcube.from, num[0] != '\0' ? " vertical_datum=" : "", num);
        rc = 1;
        goto done;
    }
    vsaid = vsta.from != NULL ? vsta : vcube;
    nsta = (int)(gb_size(sf) / 3);
    if (gb_real_kind(sf) == GB_REAL_DOUBLE) dsta = malloc((size_t)nsta * 3 * sizeof *dsta);
    else                                    sta  = malloc((size_t)nsta * 3 * sizeof *sta);
    if (sta == NULL && dsta == NULL) { rc = fail_msg("out of memory"); goto done; }
    if ((dsta != NULL ? gb_read_reals(sf, dsta, (size_t)nsta * 3, &e)
                      : gb_read_floats(sf, sta, (size_t)nsta * 3, &e)) < 3 * (ssize_t)nsta) {
        rc = fail_msg("stations= ended early");
        goto done;
    }
    for (s = 0; s < 3 * nsta; s++)
        if (!isfinite(sta_at(sta, dsta, s))) {
            fprintf(stderr, "ttfield: stations= holds a coordinate that is nan or inf at station %d\n", s / 3);
            rc = 1;
            goto done;
        }

    /* the grid: node coordinates as o + d i, the interpolant on the same */
    g.n1 = ax[0].n; g.n2 = ax[1].n; g.n3 = ax[2].n;
    g.o1 = ax[0].o; g.o2 = ax[1].o; g.o3 = ax[2].o;
    g.d1 = g.h1 = ax[0].d; g.d2 = g.h2 = ax[1].d; g.d3 = g.h3 = ax[2].d;
    g.dshell = g.d1 > g.d2 ? (g.d1 > g.d3 ? g.d1 : g.d3) : (g.d2 > g.d3 ? g.d2 : g.d3);
    g.cz = malloc((size_t)g.n1 * sizeof(double));
    g.cx = malloc((size_t)g.n2 * sizeof(double));
    g.cy = malloc((size_t)g.n3 * sizeof(double));
    if (!g.cz || !g.cx || !g.cy) { rc = fail_msg("out of memory"); goto done; }
    for (k = 0; k < g.n1; k++) g.cz[k] = g.o1 + g.d1 * k;
    for (k = 0; k < g.n2; k++) g.cx[k] = g.o2 + g.d2 * k;
    for (k = 0; k < g.n3; k++) g.cy[k] = g.o3 + g.d3 * k;

    /* memory: the shared arrays and the output, then one set of marcher
     * arrays per thread, as many threads as the budget holds */
    m1 = (g.n1 + step - 1) / step; m2 = (g.n2 + step - 1) / step; m3 = (g.n3 + step - 1) / step;
    nout   = (int64_t)m1 * m2 * m3;
    budget = gbcli_mem_budget(&a, "ttfield");
    if (budget < 0) { rc = 1; goto done; }
    shared = n * (int64_t)(4 + 8 + 8 + 1) + nout * nsta * (dbl ? 8 : 4);
    per    = n * (int64_t)(8 + 8 + 1 + 4 + 4);
    /* the near-field box's bytes, and the budget they are held to, in double */
    if (p.fine > 0) box = (double)nb1 * (double)nb2 * (double)nb2 * (double)(8 * 5 + 1 + 1 + 8);
#ifdef _OPENMP
    nthr_max = omp_get_max_threads();
#endif
    if (nthr_max > nsta) nthr_max = nsta;
    if ((double)budget < (double)(shared + per) + box) {
        const double need = (double)(shared + per) + box;

        /* the box named where it is what passes the budget, or half of what is needed */
        if (box > 0.0 && ((double)(shared + per) <= (double)budget || box >= 0.5 * need))
            fprintf(stderr, "ttfield: the cube and its near-field box need about %.1f GB, the box %.1f GB of it, more "
                    "than the %.1f GB budget; raise mem=, or give a smaller box (boxh=, boxup=, boxdown=) or a coarser "
                    "cube (fine= in the manual)\n", need / 1e9, box / 1e9, (double)budget / 1e9);
        else
            fprintf(stderr, "ttfield: the cube needs about %.1f GB, more than the %.1f GB budget; raise mem= or use a coarser cube\n",
                    need / 1e9, (double)budget / 1e9);
        rc = 1;
        goto done;
    }
    /* within the budget the box's bytes are an int64; held below its largest */
    per = box < (double)(INT64_MAX - per) ? per + (int64_t)box : INT64_MAX;
    /* the quotient is held to the threads there are before it is an
     * int: cast first, a budget past 2^31 threads wrapped (issue #218) */
    nthr = nthr_max;
    if (nthr > (budget - shared) / per) nthr = (int)((budget - shared) / per);
    if (nthr < 1) nthr = 1;

    /* the cube is read into spd1, a float sample widened as the speed
     * always took it */
    spd1 = malloc((size_t)n * sizeof *spd1);
    slo  = malloc((size_t)n * sizeof *slo);
    gnd  = malloc((size_t)n);
    if (dbl) dres = malloc((size_t)nout * (size_t)nsta * sizeof *dres);
    else     res  = malloc((size_t)nout * (size_t)nsta * sizeof *res);
    code = calloc((size_t)nsta, sizeof *code);
    ws   = calloc((size_t)nthr, sizeof *ws);
    fs   = calloc((size_t)nthr, sizeof *fs);
    if (!spd1 || !slo || !gnd || (!res && !dres) || !code || !ws || !fs) { rc = fail_msg("out of memory"); goto done; }
    if (gb_read_reals(in, spd1, (size_t)n, &e) < (ssize_t)n) {
        rc = gb_error_ok(&e) ? fail_msg("the input ended early") : gbcli_fail("ttfield", &e);
        goto done;
    }
    {
        int64_t ng = 0;

        for (q = 0; q < n; q++) {
            gnd[q]  = isfinite(spd1[q]) && spd1[q] > air;
            spd1[q] = gnd[q] ? spd1[q] : 1.0;
            ng     += gnd[q];
        }
        if (ng == 0) { rc = fail_msg("every node is air: no velocity above air="); goto done; }
    }
    if (tf_slowness_filled(&g, spd1, gnd, slo) != 0) { rc = fail_msg("out of memory"); goto done; }
    for (k = 0; k < nthr; k++) {
        if (work_alloc(&ws[k], n) != 0) { rc = fail_msg("out of memory"); goto done; }
        if (p.fine > 0 && fine_alloc(&fs[k], &p) != 0) { rc = fail_msg("out of memory"); goto done; }
    }

    /* the output opens before the work, so a refusal there costs nothing */
    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("ttfield", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("ttfield"), &a, 1, &e) != 0 || gb_copy_meta(in, out, &e) != 0 ||
        (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0)) {
        rc = gbcli_fail("ttfield", &e);
        goto done;
    }
    {
        gb_axis oa;
        int     mm[3] = { m1, m2, m3 };

        for (k = 0; k < 3; k++) {
            oa   = ax[k];
            oa.n = mm[k];
            oa.d = gb_snap(ax[k].d * step);
            if (gb_axis_set(out, k + 1, oa, &e) != 0) { rc = gbcli_fail("ttfield", &e); goto done; }
        }
        oa.n = nsta; oa.d = 1.0; oa.o = 0.0; oa.label = "Station"; oa.unit = NULL;
        if (gb_axis_set(out, 4, oa, &e) != 0 ||
            gb_put_string(out, "ttfield_unit", "s", &e) != 0 ||
            (vsaid.from != NULL && gb_put_string(out, "vertical_from", vsaid.from, &e) != 0) ||
            (vsaid.from != NULL && strcmp(vsaid.from, "datum") == 0 &&
             gb_put_float(out, "vertical_datum", vsaid.datum, &e) != 0)) {
            rc = gbcli_fail("ttfield", &e);
            goto done;
        }
    }
    /* the fields, a station per thread at a time; the bytes of each are
     * the same at any thread count */
    tty = isatty(STDERR_FILENO);
    t0  = (double)time(NULL);
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 1) num_threads(nthr) reduction(+:nfill_all, nfall_all)
#endif
    for (s = 0; s < nsta; s++) {
        int      th = 0, kk, ii, jj;
        tf_work *w;
        size_t   o;

#ifdef _OPENMP
        th = omp_get_thread_num();
#endif
        w = &ws[th];
        code[s] = station_field(&g, w, &fs[th], spd1, slo, gnd, &p,
                                sta_at(sta, dsta, 3 * s), sta_at(sta, dsta, 3 * s + 1), sta_at(sta, dsta, 3 * s + 2));
        nfall_all += w->nfall + fs[th].w.nfall;
        if (code[s] == 0) {
            nfill_all += tf_fill_air(&g, w->t, spd1, gnd);
            o = (size_t)s * (size_t)nout;
            for (jj = 0; jj < g.n3; jj += step)
                for (ii = 0; ii < g.n2; ii += step)
                    for (kk = 0; kk < g.n1; kk += step) {
                        double t = w->t[(int64_t)kk + (int64_t)g.n1 * ((int64_t)ii + (int64_t)g.n2 * jj)];

                        if (dres != NULL) dres[o++] = t;
                        else              res[o++]  = (float)t;
                    }
        }
        if (a.verbose || tty) {
#ifdef _OPENMP
#pragma omp critical
#endif
            {
                ndone++;
                fprintf(stderr, "\rttfield: %d of %d stations, %.0f s", ndone, nsta, (double)time(NULL) - t0);
                if (ndone == nsta) fputc('\n', stderr);
            }
        }
    }
    for (s = 0; s < nsta; s++)
        if (code[s] != 0) {
            fprintf(stderr, "ttfield: station %d refused: %s\n", s, why_refused(code[s]));
            rc = 1;
        }
    if (rc != 0) goto done;

    if ((dres != NULL ? gb_write_reals(out, dres, (size_t)nout * (size_t)nsta, &e)
                      : gb_write_floats(out, res, (size_t)nout * (size_t)nsta, &e)) < 0) {
        rc = gbcli_fail("ttfield", &e);
        goto done;
    }
    fprintf(stderr, "ttfield: %d fields of %d by %d by %d nodes in %.0f s on %d thread%s",
            nsta, g.n1, g.n2, g.n3, (double)time(NULL) - t0, nthr, nthr == 1 ? "" : "s");
    if (nfill_all > 0) fprintf(stderr, "; %lld nodes off the reach of the march given the largest time", (long long)nfill_all);
    if (nfall_all > 0) fprintf(stderr, "; %ld updates fell back to first order", nfall_all);
    fputc('\n', stderr);

done:
    if (ws != NULL) for (k = 0; k < nthr; k++) work_free(&ws[k]);
    if (fs != NULL && p.fine > 0) for (k = 0; k < nthr; k++) fine_free(&fs[k]);
    free(ws); free(fs); free(code);
    free(spd1); free(slo); free(gnd); free(res); free(dres); free(sta); free(dsta);
    free(g.cz); free(g.cx); free(g.cy);
    gb_close(in, &e);
    gb_close(sf, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("ttfield", &e);
    gbcli_free(&a);
    return rc;
}
