/* frequency-time measurement of one correlation trace, shared by the ftan and eikonal tools.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, November 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  after Girard (2026), Kilauea_ambient NEW_CODES ftan_core.h,
 *             a maintainer's program; frequency-time analysis after
 *             Dziewonski, Bloch and Landisman (1969), Bulletin of the
 *             Seismological Society of America 59(1):427-444,
 *             doi:10.1785/BSSA0590010427.
 */
/* docs/specs/ftan-eikonal-v1.md sect. 3. Plain C99 and libm, no file
 * calls, so the routines are tested on their own.
 *
 * conventions:
 *   - a trace holds one side of a correlation from lag 0, interval dt;
 *     the zero-lag spike of a deconvolved correlation is muted first
 *   - the analytic signal of a narrow band about f is E(t) exp(i Phi(t)),
 *     Phi = atan2(imag, real), so a cosine arrival A cos(2 pi f (t - tp) + p0)
 *     has Phi(t) = 2 pi f (t - tp) + p0
 *   - group time tg: the envelope maximum inside the window, refined by a
 *     parabola; phase time tp = tg - (Phi(tg) - 2 pi phi0)/(2 pi f) + N/f
 *     with N the integer that brings tp nearest to tref */
#ifndef GB_FTAN_CORE_H
#define GB_FTAN_CORE_H

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define FTAN_PI 3.14159265358979323846

typedef struct { double r, i; } ftan_cpx;

/* the measurement of one trace in one band */
typedef struct {
    double tg;      /* [s] group time, < 0 when rejected              */
    double tp;      /* [s] phase time, < 0 when rejected              */
    double snr;     /* envelope peak over the rms beyond the window   */
    double energy;  /* envelope energy inside the window              */
    double marg;    /* |tp - tref| f in cycles, 0 to 0.5              */
} ftan_meas;

/* scratch of one thread */
typedef struct {
    int       nfft;
    ftan_cpx *spec;  /* spectrum of the trace         */
    ftan_cpx *band;  /* analytic band signal          */
} ftan_work;

/* in-place radix-2 complex transform; sign -1 forward, +1 inverse,
 * unnormalised */
static inline void ftan_fft(ftan_cpx *x, int n, int sign)
{
    int i, j = 0, k, len;

    for (i = 1; i < n; i++) {
        int bit = n >> 1;

        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) { ftan_cpx t = x[i]; x[i] = x[j]; x[j] = t; }
    }
    for (len = 2; len <= n; len <<= 1) {
        double ang = sign * 2.0 * FTAN_PI / len;
        double wr1 = cos(ang), wi1 = sin(ang);

        for (i = 0; i < n; i += len) {
            double wr = 1.0, wi = 0.0;

            for (k = 0; k < len / 2; k++) {
                ftan_cpx u = x[i + k], v = x[i + k + len / 2];
                double   tr = v.r * wr - v.i * wi, ti = v.r * wi + v.i * wr;
                double   nr;

                x[i + k].r           = u.r + tr;
                x[i + k].i           = u.i + ti;
                x[i + k + len / 2].r = u.r - tr;
                x[i + k + len / 2].i = u.i - ti;
                nr = wr * wr1 - wi * wi1;
                wi = wr * wi1 + wi * wr1;
                wr = nr;
            }
        }
    }
}

/* the sample index v, truncated as a cast truncates, held to lo..hi
 * while it is a double: nan takes lo, and no value past int is
 * converted (C11 6.3.1.4). a lag of a far station, a slow vmin= or a
 * fine d1 is past every sample, and is read as the end it passes */
static inline int ftan_index(double v, int lo, int hi)
{
    if (!(v > (double)lo)) return lo;
    if (!(v < (double)hi)) return hi;
    return (int)v;
}

static inline int ftan_next_pow2(int n)
{
    int p = 1;

    while (p < n) p <<= 1;
    return p;
}

static inline ftan_work *ftan_work_alloc(int nfft)
{
    ftan_work *w = malloc(sizeof *w);

    if (w == NULL) return NULL;
    w->nfft = nfft;
    w->spec = malloc((size_t)nfft * sizeof *w->spec);
    w->band = malloc((size_t)nfft * sizeof *w->band);
    if (w->spec == NULL || w->band == NULL) {
        free(w->spec); free(w->band); free(w);
        return NULL;
    }
    return w;
}

static inline void ftan_work_free(ftan_work *w)
{
    if (w == NULL) return;
    free(w->spec);
    free(w->band);
    free(w);
}

/* the spectrum of a real trace of n samples, zero padded to nfft */
static inline void ftan_spectrum(ftan_work *w, const double *x, int n)
{
    int t;

    for (t = 0; t < w->nfft; t++) {
        w->spec[t].r = (t < n) ? x[t] : 0.0;
        w->spec[t].i = 0.0;
    }
    ftan_fft(w->spec, w->nfft, -1);
}

/* the analytic signal of the gaussian band about fk, fractional
 * half-width bw, from a stored spectrum, into w->band, normalised */
static inline void ftan_band_from(ftan_work *w, const ftan_cpx *spec, double dt,
                                  double fk, double bw)
{
    int    k, n = w->nfft;
    double df = 1.0 / (n * dt), s = bw * fk;

    for (k = 0; k < n; k++) {
        double f, g;

        if (k > n / 2) { w->band[k].r = w->band[k].i = 0.0; continue; }
        f = k * df;
        g = exp(-0.5 * (f - fk) * (f - fk) / (s * s));
        if (k > 0 && k < n / 2) g *= 2.0;
        w->band[k].r = spec[k].r * g;
        w->band[k].i = spec[k].i * g;
    }
    ftan_fft(w->band, n, +1);
    for (k = 0; k < n; k++) { w->band[k].r /= n; w->band[k].i /= n; }
}

/* the envelope energy of a band signal inside samples [tlo, thi] */
static inline double ftan_energy(const ftan_cpx *band, int tlo, int thi)
{
    int    t;
    double e = 0.0;

    for (t = tlo; t <= thi; t++) e += band[t].r * band[t].r + band[t].i * band[t].i;
    return e;
}

/* the group and phase measurement of a band signal of n samples inside
 * samples [tlo, thi]: the envelope maximum, refined by a parabola; the
 * snr against the rms of the real part outside the window widened by
 * 2 s on both sides, or with after set from 2 s after it to the end
 * (at least 10 samples); the phase at the peak by linear interpolation
 * after unwrapping; the phase time on the cycle nearest tref. tg < 0
 * when rejected. */
static inline ftan_meas ftan_measure_win(const ftan_cpx *band, int n, double dt,
                                         int tlo, int thi, double fk, double snrmin,
                                         double phi0, double tref, int after)
{
    ftan_meas m = { -1.0, -1.0, 0.0, 0.0, -1.0 };
    int       t, tb = -1, gap, nn = 0, tn;
    double    eb = -1.0, rms = 0.0, em, ea, den, frac, tg, ph0, ph1, dph, phi;
    double    tp0, cyc, tp;

    if (tlo < 1) tlo = 1;
    if (thi > n - 2) thi = n - 2;
    if (thi <= tlo) return m;
    m.energy = ftan_energy(band, tlo, thi);
    for (t = tlo; t <= thi; t++) {
        double e = hypot(band[t].r, band[t].i);

        if (e > eb) { eb = e; tb = t; }
    }
    if (tb < 0) return m;

    gap = ftan_index(2.0 / dt, 0, n);
    if (!after)
        for (t = 0; t < tlo - gap; t++) { rms += band[t].r * band[t].r; nn++; }
    for (t = thi + gap; t < n; t++)  { rms += band[t].r * band[t].r; nn++; }
    m.snr = (nn >= 10) ? eb / sqrt(rms / nn + 1e-300) : 0.0;
    if (m.snr < snrmin) return m;

    em   = hypot(band[tb - 1].r, band[tb - 1].i);
    ea   = hypot(band[tb + 1].r, band[tb + 1].i);
    den  = em - 2.0 * eb + ea;
    frac = (den < 0.0) ? 0.5 * (em - ea) / den : 0.0;
    if (frac >  0.5) frac =  0.5;
    if (frac < -0.5) frac = -0.5;
    tg = (tb + frac) * dt;

    tn  = tb + ((frac >= 0.0) ? 1 : -1);
    ph0 = atan2(band[tb].i, band[tb].r);
    ph1 = atan2(band[tn].i, band[tn].r);
    dph = ph1 - ph0;
    while (dph >  FTAN_PI) dph -= 2.0 * FTAN_PI;
    while (dph < -FTAN_PI) dph += 2.0 * FTAN_PI;
    phi = ph0 + fabs(frac) * dph;

    tp0 = tg - (phi - 2.0 * FTAN_PI * phi0) / (2.0 * FTAN_PI * fk);
    cyc = floor((tref - tp0) * fk + 0.5);
    tp  = tp0 + cyc / fk;
    m.tg = tg; m.tp = tp; m.marg = fabs((tp - tref) * fk);
    return m;
}

/* the window [r/vmax, r/vmin] from lag 0, a positive phase time required */
static inline ftan_meas ftan_measure(const ftan_cpx *band, int n, double dt, double r,
                                     double fk, double vmin, double vmax, double snrmin,
                                     double phi0, double tref, int after)
{
    ftan_meas m = ftan_measure_win(band, n, dt, ftan_index(r / vmax / dt, 0, n),
                                   ftan_index(r / vmin / dt, 0, n), fk, snrmin, phi0, tref, after);

    if (m.tg >= 0.0 && m.tp <= 0.0) m.tg = m.tp = -1.0;
    return m;
}

/* the zero-lag mute at d samples from zero lag: with sig > 0 (samples)
 * the gaussian notch 1 - exp(-d^2 / 2 sig^2); otherwise zero for
 * d < t0mute and a half-cosine ramp over the next t0mute samples */
static inline double ftan_mute_w(int d, int t0mute, double sig)
{
    if (sig > 0.0) return 1.0 - exp(-0.5 * (d / sig) * (d / sig));
    if (t0mute <= 0) return 1.0;
    if (d < t0mute) return 0.0;
    if (d < 2 * t0mute) return 0.5 * (1.0 - cos(FTAN_PI * (d - t0mute + 0.5) / t0mute));
    return 1.0;
}

/* sample t of a trace held as float (xf) or as double (xd, xf then
 * NULL); a float widens exactly, so both take the same arithmetic */
static inline double ftan_at(const float *xf, const double *xd, int t)
{
    return xd ? xd[t] : (double)xf[t];
}

/* the three working traces of a two-sided correlation (xf or xd, as
 * ftan_at reads it) of nt samples with zero lag at it0: xp the
 * positive lags, xn the negative lags reversed, xs their average, the
 * even fold, each nt - it0 long */
static inline void ftan_sides(const float *xf, const double *xd, int nt, int it0, int t0mute,
                              double sig, double *xp, double *xn, double *xs)
{
    int t, npos = nt - it0;

    for (t = 0; t < npos; t++) {
        double w = ftan_mute_w(t, t0mute, sig);

        xp[t] = ftan_at(xf, xd, it0 + t) * w;
        xn[t] = ((it0 - t >= 0) ? ftan_at(xf, xd, it0 - t) : 0.0) * w;
        xs[t] = 0.5 * (xp[t] + xn[t]);
    }
}

/* the whole two-sided trace of nt samples, muted about zero lag as
 * ftan_sides mutes each side, for the source-aware modes of eikonal */
static inline void ftan_full(const float *xf, const double *xd, int nt, int it0, int t0mute,
                             double sig, double *xo)
{
    int t;

    for (t = 0; t < nt; t++) xo[t] = ftan_at(xf, xd, t) * ftan_mute_w(abs(t - it0), t0mute, sig);
}

/* the receivers of one virtual source: spectra of both sides, band
 * signals, window energies, unit-energy weights and the side in use */
typedef struct {
    int       nrec, npos, nfft;
    int       full;         /* 1: the whole two-sided trace in sp and bp, npos its length  */
    ftan_cpx *sp, *sn;      /* [nrec][nfft] spectra: positive side, reversed negative side */
    ftan_cpx *bp, *bn;      /* [nrec][npos] band signals of the current band              */
    double   *ep, *en;      /* [nrec] window energies, positive and negative              */
    double   *wp, *wn, *ws; /* [nrec] 1/sqrt(total band energy): pos, neg, fold          */
    int      *use;          /* [nrec] side in use: 0 fold, 1 pos, 2 neg; -1 no trace      */
} ftan_src;

static inline void ftan_src_free(ftan_src *s)
{
    if (s == NULL) return;
    free(s->sp); free(s->sn); free(s->bp); free(s->bn);
    free(s->ep); free(s->en); free(s->wp); free(s->wn); free(s->ws); free(s->use);
    free(s);
}

static inline ftan_src *ftan_src_alloc(int nrec, int npos, int nfft)
{
    ftan_src *s = calloc(1, sizeof *s);
    size_t    nr = (size_t)nrec;

    if (s == NULL) return NULL;
    s->nrec = nrec; s->npos = npos; s->nfft = nfft; s->full = 0;
    s->sp  = malloc(nr * (size_t)nfft * sizeof *s->sp);
    s->sn  = malloc(nr * (size_t)nfft * sizeof *s->sn);
    s->bp  = malloc(nr * (size_t)npos * sizeof *s->bp);
    s->bn  = malloc(nr * (size_t)npos * sizeof *s->bn);
    s->ep  = malloc(nr * sizeof *s->ep);
    s->en  = malloc(nr * sizeof *s->en);
    s->wp  = malloc(nr * sizeof *s->wp);
    s->wn  = malloc(nr * sizeof *s->wn);
    s->ws  = malloc(nr * sizeof *s->ws);
    s->use = malloc(nr * sizeof *s->use);
    if (!s->sp || !s->sn || !s->bp || !s->bn || !s->ep || !s->en || !s->wp ||
        !s->wn || !s->ws || !s->use) {
        ftan_src_free(s);
        return NULL;
    }
    return s;
}

/* the spectra of both sides of receiver rcv of source m from its trace
 * of nt samples, float xf or double xd (the other NULL); xp, xn, xs
 * scratch of npos. A trace of zeros (a dead station, a pair the volume
 * does not hold) or with a sample that is not finite is no trace, as
 * the source itself is: it is not measured and enters no stack.
 * Returns 0, 1 for a trace of zeros, 2 for one that is not finite. In
 * full mode the one spectrum of the muted two-sided trace goes to sp,
 * and xp must hold nt samples. */
static inline int ftan_src_spectrum_x(ftan_src *s, ftan_work *w, const float *xf,
                                      const double *xd, int nt, int it0, int t0mute,
                                      double sig, int rcv, int m, double *xp, double *xn,
                                      double *xs)
{
    size_t off = (size_t)rcv * (size_t)s->nfft;
    int    t, any = 0;

    s->use[rcv] = -1;
    if (rcv == m) return 0;
    for (t = 0; t < nt; t++) {
        double v = ftan_at(xf, xd, t);

        if (!isfinite(v)) return 2;
        if (v != 0.0) any = 1;
    }
    if (!any) return 1;
    s->use[rcv] = 0;
    if (s->full) {
        ftan_full(xf, xd, nt, it0, t0mute, sig, xp);
        ftan_spectrum(w, xp, nt);
        memcpy(s->sp + off, w->spec, (size_t)s->nfft * sizeof *w->spec);
        return 0;
    }
    ftan_sides(xf, xd, nt, it0, t0mute, sig, xp, xn, xs);
    ftan_spectrum(w, xp, s->npos);
    memcpy(s->sp + off, w->spec, (size_t)s->nfft * sizeof *w->spec);
    ftan_spectrum(w, xn, s->npos);
    memcpy(s->sn + off, w->spec, (size_t)s->nfft * sizeof *w->spec);
    return 0;
}

/* ftan_src_spectrum_x of a float trace x */
static inline int ftan_src_spectrum(ftan_src *s, ftan_work *w, const float *x, int nt,
                                    int it0, int t0mute, double sig, int rcv, int m,
                                    double *xp, double *xn, double *xs)
{
    return ftan_src_spectrum_x(s, w, x, NULL, nt, it0, t0mute, sig, rcv, m, xp, xn, xs);
}

/* receiver rcv's band signals, window energies, weights and side for one
 * band; r its distance to the source; side 0 auto, 1 fold, 2 pos, 3 neg.
 * In full mode the band of the whole trace goes to bp, its energy to ep
 * and its weight to wp, and the side is always the one trace. */
static inline void ftan_src_band(ftan_src *s, ftan_work *w, int rcv, double dt,
                                 double fk, double bw, double r, double vmin,
                                 double vmax, int side, double amin)
{
    int       t, n = s->npos, tlo, thi, u = 0;
    ftan_cpx *bp, *bn;
    double    tp = 0.0, tn = 0.0, ts = 0.0, a;

    if (s->use[rcv] < 0) {
        s->ep[rcv] = s->en[rcv] = 0.0;
        return;
    }
    bp  = s->bp + (size_t)rcv * (size_t)n;
    bn  = s->bn + (size_t)rcv * (size_t)n;
    if (s->full) {
        ftan_band_from(w, s->sp + (size_t)rcv * (size_t)s->nfft, dt, fk, bw);
        memcpy(bp, w->band, (size_t)n * sizeof *bp);
        for (t = 0; t < n; t++) tp += bp[t].r * bp[t].r + bp[t].i * bp[t].i;
        s->wp[rcv]  = 1.0 / sqrt(tp + 1e-300);
        s->ep[rcv]  = tp;
        s->en[rcv]  = 0.0;
        s->use[rcv] = 1;
        return;
    }
    tlo = ftan_index(r / vmax / dt, 0, n);
    thi = ftan_index(r / vmin / dt, 0, n);
    if (thi >= n) thi = n - 1;
    ftan_band_from(w, s->sp + (size_t)rcv * (size_t)s->nfft, dt, fk, bw);
    memcpy(bp, w->band, (size_t)n * sizeof *bp);
    s->ep[rcv] = (thi > tlo) ? ftan_energy(bp, tlo, thi) : 0.0;
    ftan_band_from(w, s->sn + (size_t)rcv * (size_t)s->nfft, dt, fk, bw);
    memcpy(bn, w->band, (size_t)n * sizeof *bn);
    s->en[rcv] = (thi > tlo) ? ftan_energy(bn, tlo, thi) : 0.0;
    for (t = 0; t < n; t++) {
        double sr = 0.5 * (bp[t].r + bn[t].r), si = 0.5 * (bp[t].i + bn[t].i);

        tp += bp[t].r * bp[t].r + bp[t].i * bp[t].i;
        tn += bn[t].r * bn[t].r + bn[t].i * bn[t].i;
        ts += sr * sr + si * si;
    }
    s->wp[rcv] = 1.0 / sqrt(tp + 1e-300);
    s->wn[rcv] = 1.0 / sqrt(tn + 1e-300);
    s->ws[rcv] = 1.0 / sqrt(ts + 1e-300);
    a = (s->ep[rcv] - s->en[rcv]) / (s->ep[rcv] + s->en[rcv] + 1e-300);
    if      (side == 2) u = 1;
    else if (side == 3) u = 2;
    else if (side == 0 && fabs(a) >= amin) u = (a > 0) ? 1 : 2;
    s->use[rcv] = u;
}

/* the receiver-side stack of receiver i into stk (npos): i and its
 * neighbours nb (nnb of them) within R of i and at least rmin_nb from the
 * source, each advanced by the model moveout tm[j] - tm[i] as whole
 * samples and a carrier rotation, weighted to unit band energy, on the
 * side of i. Returns the traces stacked. */
static inline int ftan_src_stack(const ftan_src *s, int i, const int *nb, int nnb,
                                 const double *rr, const double *sx, const double *sy,
                                 double R, double rmin_nb, const double *tm, double fk,
                                 double dt, ftan_cpx *stk)
{
    int n = s->npos, t, q, cnt = 0, side = s->use[i];

    for (t = 0; t < n; t++) stk[t].r = stk[t].i = 0.0;
    if (side < 0) return 0;
    for (q = -1; q < nnb; q++) {
        int             j = (q < 0) ? i : nb[q], ns;
        double          del, ph, cr, si, wgt;
        const ftan_cpx *bp, *bn;

        if (s->use[j] < 0 || rr[j] < rmin_nb) continue;
        if (q >= 0 && hypot(sx[j] - sx[i], sy[j] - sy[i]) > R) continue;
        del = tm[j] - tm[i];
        ns  = ftan_index(floor(del / dt + 0.5), -n, n);
        ph  = 2.0 * FTAN_PI * fk * (del - ns * dt);
        cr  = cos(ph);
        si  = sin(ph);
        bp  = s->bp + (size_t)j * (size_t)n;
        bn  = s->bn + (size_t)j * (size_t)n;
        wgt = (side == 1) ? s->wp[j] : (side == 2) ? s->wn[j] : s->ws[j];
        for (t = 0; t < n; t++) {
            int    u = t + ns;
            double vr, vi;

            if (u < 0 || u >= n) continue;
            if      (side == 1) { vr = bp[u].r; vi = bp[u].i; }
            else if (side == 2) { vr = bn[u].r; vi = bn[u].i; }
            else { vr = 0.5 * (bp[u].r + bn[u].r); vi = 0.5 * (bp[u].i + bn[u].i); }
            stk[t].r += wgt * (vr * cr - vi * si);
            stk[t].i += wgt * (vr * si + vi * cr);
        }
        cnt++;
    }
    return cnt;
}

/* the neighbours within R of every station, itself excluded: counts in
 * nnb, lists in nb; returns 0, or -1 when memory ran out */
static inline int ftan_neighbours(const double *sx, const double *sy, int nrec, double R,
                                  int **nnb_out, int ***nb_out)
{
    int   a, b, cnt;
    int  *nnb = malloc((size_t)nrec * sizeof *nnb);
    int **nb  = calloc((size_t)nrec, sizeof *nb);

    if (nnb == NULL || nb == NULL) { free(nnb); free(nb); return -1; }
    for (a = 0; a < nrec; a++) {
        cnt = 0;
        for (b = 0; b < nrec; b++)
            if (b != a && hypot(sx[a] - sx[b], sy[a] - sy[b]) <= R) cnt++;
        nnb[a] = cnt;
        nb[a]  = malloc((size_t)(cnt > 0 ? cnt : 1) * sizeof *nb[a]);
        if (nb[a] == NULL) {
            for (b = 0; b < a; b++) free(nb[b]);
            free(nb); free(nnb);
            return -1;
        }
        cnt = 0;
        for (b = 0; b < nrec; b++)
            if (b != a && hypot(sx[a] - sx[b], sy[a] - sy[b]) <= R) nb[a][cnt++] = b;
    }
    *nnb_out = nnb;
    *nb_out  = nb;
    return 0;
}

#endif
