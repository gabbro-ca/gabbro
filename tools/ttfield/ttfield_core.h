/* first-arrival travel times from a point by fast marching, the air masked, for the ttfield tool.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, November 2026.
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
/* docs/specs/earthquake-location-v1.md sect. 3. Plain C99 and libm, no
 * file calls, so the routines are tested through the tool alone.
 *
 * conventions:
 *   - a grid is depth (axis 1, fastest), x (axis 2), y (axis 3); node
 *     (k, i, j) is element k + n1 (i + n2 j)
 *   - coordinates are double; a node's coordinates are held in arrays,
 *     because the near-field box's are computed the way the source
 *     script's numpy computed them, rounding included
 *   - the stencil visits the axes in the order depth, y, x, the order of
 *     the source script's (z, y, x) arrays, so that its sums round alike */
#ifndef GB_TTFIELD_CORE_H
#define GB_TTFIELD_CORE_H

#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { TF_FAR = 0, TF_NARROW = 1, TF_FROZEN = 2, TF_MASK = 3 };

#define TF_NQ 24        /* midpoint quadrature points of a straight-ray time */

/* a grid: node coordinates, and the origin and spacing the trilinear
 * interpolant indexes with (the coarse grid's own; the near-field box's
 * first node and its x spacing on all three axes, as the source did) */
typedef struct {
    int     n1, n2, n3;
    double *cz, *cx, *cy;        /* [m] node coordinates, depth down */
    double  o1, o2, o3;          /* [m] the interpolant's origin */
    double  d1, d2, d3;          /* [m] the interpolant's spacing */
    double  h1, h2, h3;          /* [m] the marcher's spacing */
    double  dshell;              /* [m] the spacing the start shells use */
} tf_grid;

/* one marcher's arrays, sized to the largest grid it runs on */
typedef struct {
    int64_t        cap;
    double        *phi, *t;
    unsigned char *flag;
    int32_t       *hpos, *heap;
    int64_t        nheap;
    long           nfall;        /* updates that fell back to first order */
} tf_work;

static int64_t tf_size(const tf_grid *g)
{
    return (int64_t)g->n1 * g->n2 * g->n3;
}

/* ---- the trilinear interpolant of the source's Field class ------------ */

static double tf_clip(double v, double lo, double hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

/* the value of v at (x, y, z), z depth: the eight corners weighted in
 * the order depth, y, x, each index clipped to the grid as the source
 * clipped it (to n - 1.000001), so a point outside reads the edge. */
static double tf_interp(const tf_grid *g, const double *v, double x, double y, double z)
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

                out = out + wz[a] * wy[b] * wx[c] * v[k];
            }
    return out;
}

/* ---- slowness with the air filled, tt_lib.slowness_filled ------------- */

static int tf_cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

/* numpy's median of the n values: the mean of the two middle ones
 * when n is even. -1 when out of memory. */
static int tf_median(const double *v, const unsigned char *keep, int64_t n, double *med)
{
    double *s;
    int64_t m = 0, i;

    for (i = 0; i < n; i++) if (keep[i]) m++;
    if (m == 0) { *med = NAN; return 0; }
    s = malloc((size_t)m * sizeof *s);
    if (s == NULL) return -1;
    m = 0;
    for (i = 0; i < n; i++) if (keep[i]) s[m++] = v[i];
    qsort(s, (size_t)m, sizeof *s, tf_cmp_double);
    *med = (m % 2) ? s[m / 2] : (s[m / 2 - 1] + s[m / 2]) / 2.0;
    free(s);
    return 0;
}

/* slowness 1/speed on the ground, and on every air node the slowness of
 * the shallowest ground node of its column; a column with no ground
 * takes the median slowness of the ground. -1 when out of memory. */
static int tf_slowness_filled(const tf_grid *g, const double *spd, const unsigned char *gnd, double *slo)
{
    int64_t n1 = g->n1, ncol = (int64_t)g->n2 * g->n3, c, k;
    int     empty = 0;
    double  med = NAN;

    for (c = 0; c < ncol; c++) {
        const int64_t base = c * n1;
        int64_t       top  = -1;

        for (k = 0; k < n1; k++)
            if (gnd[base + k]) { top = k; break; }
        if (top < 0) { empty = 1; continue; }
        for (k = 0; k < n1; k++) {
            double s = gnd[base + k] ? 1.0 / spd[base + k] : 0.0;

            slo[base + k] = s;
        }
        for (k = 0; k < top; k++) slo[base + k] = slo[base + top];
        for (k = top + 1; k < n1; k++)
            if (!gnd[base + k]) slo[base + k] = slo[base + top];
    }
    if (empty) {
        if (tf_median(slo, gnd, n1 * ncol, &med) != 0) return -1;
        for (c = 0; c < ncol; c++) {
            const int64_t base = c * n1;
            int           has  = 0;

            for (k = 0; k < n1; k++) if (gnd[base + k]) { has = 1; break; }
            if (!has) for (k = 0; k < n1; k++) slo[base + k] = med;
        }
    }
    return 0;
}

/* ---- the heap, keyed on |t| ------------------------------------------ */

static void tf_heap_swap(tf_work *w, int64_t a, int64_t b)
{
    int32_t na = w->heap[a], nb = w->heap[b];

    w->heap[a] = nb; w->hpos[nb] = (int32_t)a;
    w->heap[b] = na; w->hpos[na] = (int32_t)b;
}

static void tf_heap_up(tf_work *w, int64_t p)
{
    while (p > 0) {
        int64_t q = (p - 1) / 2;

        if (!(fabs(w->t[w->heap[p]]) < fabs(w->t[w->heap[q]]))) break;
        tf_heap_swap(w, p, q);
        p = q;
    }
}

static void tf_heap_down(tf_work *w, int64_t p)
{
    for (;;) {
        int64_t l = 2 * p + 1, r = l + 1, m = p;

        if (l < w->nheap && fabs(w->t[w->heap[l]]) < fabs(w->t[w->heap[m]])) m = l;
        if (r < w->nheap && fabs(w->t[w->heap[r]]) < fabs(w->t[w->heap[m]])) m = r;
        if (m == p) break;
        tf_heap_swap(w, p, m);
        p = m;
    }
}

static void tf_heap_push(tf_work *w, int64_t node)
{
    w->heap[w->nheap] = (int32_t)node;
    w->hpos[node]     = (int32_t)w->nheap;
    w->nheap++;
    tf_heap_up(w, w->nheap - 1);
}

static int64_t tf_heap_pop(tf_work *w)
{
    int64_t top = w->heap[0];

    w->nheap--;
    if (w->nheap > 0) {
        w->heap[0] = w->heap[w->nheap];
        w->hpos[w->heap[0]] = 0;
        tf_heap_down(w, 0);
    }
    w->hpos[top] = -1;
    return top;
}

static void tf_heap_set(tf_work *w, int64_t node)
{
    int64_t p = w->hpos[node];

    tf_heap_up(w, p);
    tf_heap_down(w, w->hpos[node]);
}

/* ---- the stencil ----------------------------------------------------- */

/* the three axes in the stencil's order: depth, y, x */
typedef struct {
    int     pos[3], len[3];
    int64_t stride[3];
    double  h[3];
} tf_axes;

static void tf_axes_of(const tf_grid *g, int64_t i, tf_axes *a)
{
    int64_t r = i / g->n1;

    a->pos[0] = (int)(i % g->n1);  a->len[0] = g->n1; a->stride[0] = 1;                       a->h[0] = g->h1;
    a->pos[1] = (int)(r / g->n2);  a->len[1] = g->n3; a->stride[1] = (int64_t)g->n1 * g->n2;  a->h[1] = g->h3;
    a->pos[2] = (int)(r % g->n2);  a->len[2] = g->n2; a->stride[2] = g->n1;                   a->h[2] = g->h2;
}

/* the node j steps along axis dim of node i, or -1 when it is off the
 * grid or masked */
static int64_t tf_nb(const tf_work *w, const tf_axes *a, int64_t i, int dim, int j)
{
    int p = a->pos[dim] + j;

    if (p < 0 || p >= a->len[dim]) return -1;
    i += (int64_t)j * a->stride[dim];
    return w->flag[i] == TF_MASK ? -1 : i;
}

/* the largest root of a T^2 + b T + c = 1/s^2, or -1 when the
 * discriminant is not positive */
static double tf_root(double a, double b, double c, double s)
{
    double det;

    c  -= 1 / (s * s);
    det = b * b - 4 * a * c;
    if (!(det > 0)) return -1.0;
    return (-b + sqrt(det)) / 2.0 / a;
}

/* the time at node i from its frozen neighbours: second order along an
 * axis when a node two steps away is frozen and no later than the one
 * between, else first order; a negative discriminant falls back to first
 * order on every axis, and then to the earliest one-axis time. */
static double tf_update(const tf_grid *g, tf_work *w, const double *spd, int64_t i, int order)
{
    static const double third = 1.0 / 3.0, aa = 9.0 / 4.0;
    tf_axes a;
    double  v1[3], av = 0, bv = 0, cv = 0, r, best;
    int     dim, j;

    tf_axes_of(g, i, &a);
    for (dim = 0; dim < 3; dim++) {
        double value1 = DBL_MAX, value2 = DBL_MAX, idx2 = 1.0 / (a.h[dim] * a.h[dim]);

        for (j = -1; j < 2; j += 2) {
            int64_t n = tf_nb(w, &a, i, dim, j);

            if (n < 0 || w->flag[n] != TF_FROZEN) continue;
            if (fabs(w->t[n]) < fabs(value1)) {
                value1 = w->t[n];
                /* a second-order value found on the other side is kept
                 * when this side has none, as scikit-fmm keeps it
                 * (docs/specs/earthquake-location-v1.md D2) */
                if (order > 1) {
                    int64_t n2 = tf_nb(w, &a, i, dim, 2 * j);

                    if (n2 >= 0 && w->flag[n2] == TF_FROZEN &&
                        ((w->t[n2] <= value1 && value1 >= 0) || (w->t[n2] >= value1 && value1 <= 0))) {
                        value2 = w->t[n2];
                        if (w->phi[n2] * w->phi[n] < 0 || w->phi[n2] * w->phi[i] < 0) value2 *= -1;
                    }
                }
            }
        }
        v1[dim] = value1;
        if (value2 < DBL_MAX) {
            double tp = third * (4 * value1 - value2);

            av += idx2 * aa;
            bv -= idx2 * 2 * aa * tp;
            cv += idx2 * aa * tp * tp;
        } else if (value1 < DBL_MAX) {
            av += idx2;
            bv -= idx2 * 2 * value1;
            cv += idx2 * value1 * value1;
        }
    }
    r = tf_root(av, bv, cv, spd[i]);
    if (r >= 0) return r;
    w->nfall++;
    av = bv = cv = 0;
    for (dim = 0; dim < 3; dim++) {
        double idx2 = 1.0 / (a.h[dim] * a.h[dim]);

        if (v1[dim] >= DBL_MAX) continue;
        av += idx2;
        bv -= idx2 * 2 * v1[dim];
        cv += idx2 * v1[dim] * v1[dim];
    }
    r = tf_root(av, bv, cv, spd[i]);
    if (r >= 0) return r;
    best = DBL_MAX;
    for (dim = 0; dim < 3; dim++)
        if (v1[dim] < DBL_MAX && v1[dim] + a.h[dim] / spd[i] < best) best = v1[dim] + a.h[dim] / spd[i];
    return best;
}

/* ---- the march from the zero level of phi ---------------------------- */

/* times from the zero level of w->phi on the grid, speed spd, the nodes
 * of gnd only; [lo, hi) per axis bounds where phi may be negative or
 * change sign (the start region), so the start scans that box alone.
 * On return w->t holds the unsigned time from the level on both sides of
 * it, the inside marched with the outside in one heap (an inside node can
 * enter an outside node's second-order stencil across a node on the
 * level), and unreached nodes are not TF_FROZEN. */
static void tf_march(const tf_grid *g, tf_work *w, const double *spd, const unsigned char *gnd,
                     const int lo[3], const int hi[3], int order)
{
    const int64_t n = tf_size(g);
    const double  hmax = g->h1 > g->h2 ? (g->h1 > g->h3 ? g->h1 : g->h3) : (g->h2 > g->h3 ? g->h2 : g->h3);
    int64_t       i;
    int           k, ii, jj, dim, j;
    int           blo[3], bhi[3];

    w->nheap = 0;
    w->nfall = 0;
    for (i = 0; i < n; i++) {
        w->flag[i] = gnd[i] ? TF_FAR : TF_MASK;
        w->hpos[i] = -1;
    }
    /* the start box widened by two nodes, the reach of a stencil */
    for (dim = 0; dim < 3; dim++) {
        int len = dim == 0 ? g->n1 : dim == 1 ? g->n2 : g->n3;

        blo[dim] = lo[dim] - 2 < 0 ? 0 : lo[dim] - 2;
        bhi[dim] = hi[dim] + 2 > len ? len : hi[dim] + 2;
    }
#define TF_BOX for (jj = blo[2]; jj < bhi[2]; jj++) for (ii = blo[1]; ii < bhi[1]; ii++) for (k = blo[0]; k < bhi[0]; k++)
#define TF_AT  ((int64_t)k + (int64_t)g->n1 * ((int64_t)ii + (int64_t)g->n2 * jj))
    TF_BOX {
        i = TF_AT;
        if (w->flag[i] != TF_MASK && w->phi[i] == 0) { w->flag[i] = TF_FROZEN; w->t[i] = 0.0; }
    }
    TF_BOX {
        tf_axes a;
        double  ld[3] = { 0, 0, 0 }, dsum = 0, dist;
        int     border = 0;

        i = TF_AT;
        if (w->flag[i] == TF_MASK || w->flag[i] == TF_FROZEN) continue;
        tf_axes_of(g, i, &a);
        for (dim = 0; dim < 3; dim++)
            for (j = -1; j < 2; j += 2) {
                int64_t m = tf_nb(w, &a, i, dim, j);
                double  d;

                if (m < 0 || !(w->phi[i] * w->phi[m] < 0)) continue;
                border = 1;
                d = a.h[dim] * w->phi[i] / (w->phi[i] - w->phi[m]);
                if (ld[dim] == 0 || ld[dim] > d) ld[dim] = d;
            }
        if (!border) continue;
        /* on an axis finer than the coarsest the crossing may lie past
         * the neighbour: the first sign change along it, placed linearly
         * in the cell that brackets it */
        for (dim = 0; dim < 3; dim++) {
            if (!(a.h[dim] < hmax)) continue;
            for (j = -1; j < 2; j += 2) {
                int64_t q = i, m;
                double  d;
                int     s;

                for (s = 1; ; s++) {
                    m = tf_nb(w, &a, i, dim, j * s);
                    if (m < 0 || w->phi[i] * w->phi[m] < 0) break;
                    q = m;
                }
                if (m < 0 || s == 1) continue;
                d = a.h[dim] * (s - 1) + a.h[dim] * w->phi[q] / (w->phi[q] - w->phi[m]);
                if (ld[dim] == 0 || ld[dim] > d) ld[dim] = d;
            }
        }
        for (dim = 0; dim < 3; dim++) if (ld[dim] > 0) dsum += 1 / (ld[dim] * ld[dim]);
        dist       = sqrt(1 / dsum);
        w->t[i]    = dist / spd[i];
        w->flag[i] = TF_FROZEN;
    }
    TF_BOX {
        tf_axes a;
        int     near = 0;

        i = TF_AT;
        if (w->flag[i] != TF_FAR) continue;
        tf_axes_of(g, i, &a);
        for (dim = 0; dim < 3 && !near; dim++)
            for (j = -1; j < 2; j += 2) {
                int64_t m = tf_nb(w, &a, i, dim, j);

                if (m >= 0 && w->flag[m] == TF_FROZEN) { near = 1; break; }
            }
        if (near) {
            double d = tf_update(g, w, spd, i, order);

            if (d != 0) {
                w->t[i]    = d;
                w->flag[i] = TF_NARROW;
                tf_heap_push(w, i);
            }
        }
    }
#undef TF_BOX
#undef TF_AT
    while (w->nheap > 0) {
        tf_axes a;

        i = tf_heap_pop(w);
        w->flag[i] = TF_FROZEN;
        tf_axes_of(g, i, &a);
        for (dim = 0; dim < 3; dim++)
            for (j = -1; j < 2; j += 2) {
                int64_t m = tf_nb(w, &a, i, dim, j);

                if (m < 0 || w->flag[m] != TF_FAR) continue;
                w->flag[m] = TF_NARROW;
                w->t[m]    = tf_update(g, w, spd, m, order);
                tf_heap_push(w, m);
            }
        for (dim = 0; dim < 3; dim++)
            for (j = -1; j < 2; j += 2) {
                int64_t m = tf_nb(w, &a, i, dim, j);
                double  d;

                if (m < 0 || w->flag[m] != TF_NARROW) continue;
                d = tf_update(g, w, spd, m, order);
                if (d != 0) {
                    w->t[m] = d;
                    tf_heap_set(w, m);
                }
            }
        /* a node two steps away may now take the second-order stencil */
        if (order > 1)
            for (dim = 0; dim < 3; dim++)
                for (j = -2; j < 3; j += 4) {
                    int64_t m = tf_nb(w, &a, i, dim, j);

                    if (m < 0 || w->flag[m] != TF_NARROW) continue;
                    w->t[m] = tf_update(g, w, spd, m, order);
                    tf_heap_set(w, m);
                }
    }
}

/* ---- one field from a point, tt_lib.tt_field with init='ray' --------- */

/* the box of nodes within radius rad of (x, y, z): [lo, hi) per axis in
 * the order depth, x, y */
static void tf_box(const tf_grid *g, double x, double y, double z, double rad, int lo[3], int hi[3])
{
    const double *c[3] = { g->cz, g->cx, g->cy };
    const int     len[3] = { g->n1, g->n2, g->n3 };
    const double  p[3] = { z, x, y };
    int           dim, k;

    for (dim = 0; dim < 3; dim++) {
        lo[dim] = len[dim];
        hi[dim] = 0;
        for (k = 0; k < len[dim]; k++)
            if (fabs(c[dim][k] - p[dim]) <= rad) {
                if (k < lo[dim]) lo[dim] = k;
                hi[dim] = k + 1;
            }
        if (lo[dim] >= hi[dim]) { lo[dim] = 0; hi[dim] = 0; }
    }
}

/* the straight-ray time from (sx, sy, sz) to node (k, i, j): its length
 * times the mean slowness of TF_NQ midpoints on it */
static double tf_ray(const tf_grid *g, const double *slo, double sx, double sy, double sz, int k, int i, int j)
{
    double px = g->cx[i], py = g->cy[j], pz = g->cz[k];
    double len = sqrt((px - sx) * (px - sx) + (py - sy) * (py - sy) + (pz - sz) * (pz - sz));
    double acc = 0.0;
    int    q;

    for (q = 0; q < TF_NQ; q++) {
        double u = (q + 0.5) / TF_NQ;

        acc += tf_interp(g, slo, sx + u * (px - sx), sy + u * (py - sy), sz + u * (pz - sz));
    }
    return len * acc / TF_NQ;
}

/* the distance from (sx, sy, sz) to node (k, i, j), summed x, y, z */
static double tf_dist(const tf_grid *g, double sx, double sy, double sz, int k, int i, int j)
{
    double dx = g->cx[i] - sx, dy = g->cy[j] - sy, dz = g->cz[k] - sz;

    return sqrt(dx * dx + dy * dy + dz * dz);
}

/* times from (sx, sy, sz) on g into w->t, NaN off the ground: straight
 * rays to the ground nodes within r0 + 2 d, the start level at the
 * earliest of them on the shell r0 to r0 + d, the march from it, and the
 * nodes inside the level keeping their straight-ray times. slo is the
 * air-filled slowness, spd the speed (1 on the air). 0, or 1 when no
 * ground node lies within r0, 2 when the shell holds none. */
static int tf_field_one(const tf_grid *g, tf_work *w, const double *spd, const double *slo,
                        const unsigned char *gnd, double sx, double sy, double sz, double r0,
                        int order, double *tc_out)
{
    const int64_t n = tf_size(g);
    const double  d = g->dshell;
    int           lo[3], hi[3], mlo[3], mhi[3], k, i, j, any = 0, shell = 0;
    double        tc = DBL_MAX;
    int64_t       p;

    for (p = 0; p < n; p++) w->phi[p] = 1.0;
    tf_box(g, sx, sy, sz, r0 + 2.0 * d + 1e-9 * (r0 + 2.0 * d), lo, hi);
    for (j = lo[2]; j < hi[2]; j++)
        for (i = lo[1]; i < hi[1]; i++)
            for (k = lo[0]; k < hi[0]; k++) {
                double r;

                p = (int64_t)k + (int64_t)g->n1 * ((int64_t)i + (int64_t)g->n2 * j);
                if (!gnd[p]) continue;
                r = tf_dist(g, sx, sy, sz, k, i, j);
                if (r < r0) any = 1;
                if (r < r0 + 2.0 * d) w->t[p] = tf_ray(g, slo, sx, sy, sz, k, i, j);
                if (r >= r0 && r < r0 + d) {
                    shell = 1;
                    if (w->t[p] < tc) tc = w->t[p];
                }
            }
    if (!any)   return 1;
    if (!shell) return 2;
    for (j = lo[2]; j < hi[2]; j++)
        for (i = lo[1]; i < hi[1]; i++)
            for (k = lo[0]; k < hi[0]; k++) {
                p = (int64_t)k + (int64_t)g->n1 * ((int64_t)i + (int64_t)g->n2 * j);
                if (gnd[p] && tf_dist(g, sx, sy, sz, k, i, j) < r0 + 2.0 * d) w->phi[p] = w->t[p] - tc;
            }
    /* the region the start scans: [lo, hi) in the march's (depth, x, y) */
    mlo[0] = lo[0]; mhi[0] = hi[0];
    mlo[1] = lo[1]; mhi[1] = hi[1];
    mlo[2] = lo[2]; mhi[2] = hi[2];
    tf_march(g, w, spd, gnd, mlo, mhi, order);
    for (p = 0; p < n; p++) {
        if (!gnd[p]) { w->t[p] = NAN; continue; }
        if (w->phi[p] < 0) continue;
        w->t[p] = w->flag[p] == TF_FROZEN ? w->t[p] + tc : NAN;
    }
    /* inside the level the straight-ray time itself, as the source
     * script restored it (phi + tc would round) */
    for (j = lo[2]; j < hi[2]; j++)
        for (i = lo[1]; i < hi[1]; i++)
            for (k = lo[0]; k < hi[0]; k++) {
                p = (int64_t)k + (int64_t)g->n1 * ((int64_t)i + (int64_t)g->n2 * j);
                if (gnd[p] && w->phi[p] < 0) w->t[p] = tf_ray(g, slo, sx, sy, sz, k, i, j);
            }
    *tc_out = tc;
    return 0;
}

/* ---- the air filled for interpolation, tt_lib.fill_air --------------- */

/* every air node above a column's shallowest ground node takes that
 * node's time plus its height above it at that node's slowness; any
 * other node without a time (a column with no ground, air below the
 * ground, a node the march did not reach) takes the field's largest
 * time. returns the count of the last kind. */
static int64_t tf_fill_air(const tf_grid *g, double *t, const double *spd, const unsigned char *gnd)
{
    int64_t n1 = g->n1, ncol = (int64_t)g->n2 * g->n3, c, k, p, nfill = 0;
    double  tmax = -DBL_MAX;

    for (p = 0; p < n1 * ncol; p++) if (!isnan(t[p]) && t[p] > tmax) tmax = t[p];
    for (c = 0; c < ncol; c++) {
        const int64_t base = c * n1;
        int64_t       top  = -1;

        for (k = 0; k < n1; k++) if (gnd[base + k]) { top = k; break; }
        if (top < 0) {
            for (k = 0; k < n1; k++) t[base + k] = tmax;
            nfill += n1;
            continue;
        }
        for (k = 0; k < top; k++)
            t[base + k] = t[base + top] + (g->cz[top] - g->cz[k]) * (1.0 / spd[base + top]);
        for (k = 0; k < n1; k++)
            if (isnan(t[base + k])) { t[base + k] = tmax; nfill++; }
    }
    return nfill;
}

#endif /* GB_TTFIELD_CORE_H */
