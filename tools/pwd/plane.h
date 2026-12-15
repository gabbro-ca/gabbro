/* the plane-wave read of a trace, shared by the pwd, dip and pwsmooth tools.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  the three-point all-pass shift and the plane-wave
 *             destructor of Fomel (2002), Geophysics 67(6):1946-1960,
 *             written from the paper's equations.
 */
/* issue #474. Plain C99 and libm.
 *
 * conventions:
 *   - Z delays a trace by one sample, Z^k x(i) = x(i-k); a plane wave
 *     of slope s samples per trace has x_{j+1} = Z^s x_j
 *   - a slope is split into a whole n and a fraction f, s = n + f; Z^n
 *     is a whole-sample shift and Z^f is B_f(Z) / B_f(1/Z), with
 *         B_f(Z) = b_-1 Z^-1 + b_0 + b_1 Z,
 *         b_-1 = (1-f)(2-f)/12, b_0 = (2-f)(2+f)/6, b_1 = (1+f)(2+f)/12,
 *     the three-point ratio that matches Z^f through the fourth power
 *     of frequency; B_f(1) = 1, the ratio is all-pass, exact at every
 *     whole f and through quartics, its phase error beginning with the
 *     fifth power of frequency
 *   - a sample index off the trace is read on the quadratic through the
 *     three samples at that end, so a ramp or a quadratic reads exactly
 *   - pwd and dip destroy with the implicit form, both traces filtered;
 *     pwsmooth moves a trace with the explicit form, a tridiagonal
 *     solve. All three split a slope at the nearest whole sample, so
 *     |f| <= 1/2: the ratio's most accurate range, where the solve is
 *     well conditioned, and one read for the three tools. The form
 *     changes where a slope crosses a half sample, a seam off p = 0 and
 *     off every whole slope */
#ifndef GB_PWD_PLANE_H
#define GB_PWD_PLANE_H

#include <math.h>
#include <stddef.h>
#include <stdint.h>

/* the weights b_-1, b_0, b_1 of B_f in b, and their derivatives in f
 * in db when db is not NULL. */
static inline void pw_coef(double f, double b[3], double db[3])
{
    b[0] = (1.0 - f) * (2.0 - f) / 12.0;
    b[1] = (2.0 - f) * (2.0 + f) / 6.0;
    b[2] = (1.0 + f) * (2.0 + f) / 12.0;
    if (db != NULL) {
        db[0] = (2.0 * f - 3.0) / 12.0;
        db[1] = -f / 3.0;
        db[2] = (2.0 * f + 3.0) / 12.0;
    }
}

/* sample m of the trace of n1 (at least 3) that starts at sample at of
 * a buffer held as float (xf) or double (xd), the other NULL; off
 * either end, the quadratic through the three samples at that end. */
static inline double pw_tap(const float *xf, const double *xd, int64_t at,
                            int n1, int64_t m)
{
    int64_t e;
    double  u, a, b, c;

    if (m >= 0 && m < n1)
        return xd != NULL ? xd[at + m] : (double)xf[at + m];
    if (m < 0) {
        e = at;
        u = (double)m;
        a = xd != NULL ? xd[e]     : (double)xf[e];
        b = xd != NULL ? xd[e + 1] : (double)xf[e + 1];
        c = xd != NULL ? xd[e + 2] : (double)xf[e + 2];
    } else {
        e = at + n1 - 1;
        u = (double)((int64_t)n1 - 1 - m);
        a = xd != NULL ? xd[e]     : (double)xf[e];
        b = xd != NULL ? xd[e - 1] : (double)xf[e - 1];
        c = xd != NULL ? xd[e - 2] : (double)xf[e - 2];
    }
    return 0.5 * (u - 1.0) * (u - 2.0) * a - u * (u - 2.0) * b
         + 0.5 * u * (u - 1.0) * c;
}

/* N(f) = sqrt(2 (b_-1^2 + b_0^2 + b_1^2)) = sqrt(1 - f^2/12 + f^4/12),
 * and dN/df in dn when dn is not NULL: the implicit residual divided
 * by N(f) passes white noise with one power at every slope. */
static inline double pw_norm(double f, double *dn)
{
    double f2 = f * f;
    double nn = sqrt(1.0 - f2 / 12.0 + f2 * f2 / 12.0);

    if (dn != NULL) *dn = (f2 * f / 3.0 - f / 6.0) / (2.0 * nn);
    return nn;
}

/* the destructor's residual at sample i of the pair whose left trace
 * starts at sample left and right trace at right, of a buffer held as
 * float (xf) or double (xd), for the slope s in samples per trace:
 *     r = [B_f(1/Z) right - B_f(Z) Z^n left] / N(f),
 * n the whole sample nearest s and f = s - n, |f| <= 1/2: the sum over
 * k = -1, 0, 1 of b_k (right(i+k) - left(i-n-k)), divided by N(f). the
 * residual is continuous in s but where s crosses a half sample, where
 * n changes: the two forms there agree on a plane wave of that slope
 * and differ on what the shift does not explain, so off a plane wave
 * the residual jumps at a half slope (issue #474, the review). dr
 * takes dr/ds when it is not NULL. */
static inline double pw_resid(const float *xf, const double *xd,
                              int64_t left, int64_t right, int n1, int i,
                              double s, double *dr)
{
    double  fl = floor(s + 0.5);
    double  f  = s - fl;
    int64_t n  = (int64_t)fl;
    double  b[3], db[3] = {0.0, 0.0, 0.0}, d[3], rho, nn, dn = 0.0;
    int     k;

    pw_coef(f, b, dr != NULL ? db : NULL);
    for (k = -1; k <= 1; k++)
        d[k + 1] = pw_tap(xf, xd, right, n1, (int64_t)i + k)
                 - pw_tap(xf, xd, left, n1, (int64_t)i - n - k);
    rho = b[0] * d[0] + b[1] * d[1] + b[2] * d[2];
    nn  = pw_norm(f, dr != NULL ? &dn : NULL);
    if (dr != NULL)
        *dr = (db[0] * d[0] + db[1] * d[1] + db[2] * d[2] - rho * dn / nn)
            / nn;
    return rho / nn;
}

/* whether every tap of pw_resid at sample i for the slope s lies on
 * the trace of n1, none read on the end quadratics, whose weights, and
 * so the noise the residual passes, grow with the slope: the right
 * trace's i-1 to i+1 and the left one's i-n-1 to i-n+1. */
static inline int pw_taps_on(int n1, int i, double s)
{
    int64_t n = (int64_t)floor(s + 0.5);

    return i >= 1 && i <= n1 - 2 && (int64_t)i - n - 1 >= 0 &&
           (int64_t)i - n + 1 <= (int64_t)n1 - 1;
}

/* move a trace x of n1 (at least 3) along the slopes sig, one a
 * sample: y(i) reads x at i - sig(i), by the explicit form of the same
 * shift, the tridiagonal system
 *     sum over k of b_k(f_i) y(i+k) = sum over k of b_k(f_i) x(i-n_i-k),
 * n_i the whole sample nearest sig(i) and f_i = sig(i) - n_i, so
 * |f_i| <= 1/2 and every row is diagonally dominant (b_0 >= 5/8, b_-1 +
 * b_1 <= 3/8). The first and last rows, which would reach past y, read
 * x with the three-point Lagrange weights at -f_i instead, exact
 * through quadratics as the rows between are through quartics; then
 * the Thomas
 * algorithm. lo, di, up and rh are work of n1 each. */
static inline void pw_move(const double *x, const double *sig, double *y,
                           int n1, double *lo, double *di, double *up,
                           double *rh)
{
    int i;

    for (i = 0; i < n1; i++) {
        double  nf = floor(sig[i] + 0.5);
        double  f  = sig[i] - nf;
        int64_t c  = (int64_t)i - (int64_t)nf;
        double  xm = pw_tap(NULL, x, 0, n1, c - 1);
        double  x0 = pw_tap(NULL, x, 0, n1, c);
        double  xp = pw_tap(NULL, x, 0, n1, c + 1);
        double  b[3];

        if (i == 0 || i == n1 - 1) {
            /* x at c - f: lagrange weights at u = -f on c-1, c, c+1 */
            lo[i] = 0.0;
            di[i] = 1.0;
            up[i] = 0.0;
            rh[i] = 0.5 * f * (f + 1.0) * xm + (1.0 - f) * (1.0 + f) * x0
                  + 0.5 * f * (f - 1.0) * xp;
            continue;
        }
        pw_coef(f, b, NULL);
        lo[i] = b[0];
        di[i] = b[1];
        up[i] = b[2];
        rh[i] = b[0] * xp + b[1] * x0 + b[2] * xm;
    }
    up[0] /= di[0];
    rh[0] /= di[0];
    for (i = 1; i < n1; i++) {
        double p = di[i] - lo[i] * up[i - 1];

        up[i] /= p;
        rh[i]  = (rh[i] - lo[i] * rh[i - 1]) / p;
    }
    y[n1 - 1] = rh[n1 - 1];
    for (i = n1 - 2; i >= 0; i--) y[i] = rh[i] - up[i] * y[i + 1];
}

#endif
