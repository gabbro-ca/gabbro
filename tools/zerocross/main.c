/* the zerocross tool: Every zero crossing of every pair's cross-spectrum, matched to every zero of the kernel.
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
 * Algorithm:  after Girard (2026), Kilauea_ambient DELIVERABLES/src
 *             Mbessel_disp.c, a maintainer's program; the zero
 *             crossings matched to the kernel's zeros after Ekstrom,
 *             Abers and Webb (2009), Geophysical Research Letters
 *             36(18):L18301, doi:10.1029/2009GL039131; the kernels
 *             after Aki (1957), Bull. Earthq. Res. Inst. 35:415-456.
 */
/* docs/specs/crossing-heatmap-v1.md sect. 9. Per pair, the folded
 * correlation's one-sided spectrum is formed, every sign change of its
 * real part (the imaginary part for the odd kernel) inside fmin= to
 * fmax= is interpolated to a crossing, a narrowband signal-to-noise
 * ratio gates it, and the crossing gives one candidate velocity per
 * zero of the kernel. The program's arithmetic, its binary32 transform
 * included, is kept so that its dots are reproduced to rounding (spec
 * D11). The masters are read one at a time, a slab of receivers by
 * lags, and their pairs run in parallel; every output sample is written
 * by one thread, and the bytes do not depend on the thread count. */
#include <float.h>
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

#define PROG  "zerocross"
#define ZC_PI 3.14159265358979323846
#define ZC_MAXZ 256
#define ZC_STAGE 4096   /* doubles of a double volume narrowed at a time */

/* the side outputs */
enum { O_CURVES, O_MASK, O_PAIR, O_GVEL, NSIDE };

static const char *const okey[NSIDE] = { "curvesout", "maskout", "pairout", "gvelout" };

typedef struct { float r, i; } zc_cpx;

typedef struct { float f, c; } zc_dot;

typedef struct { double b0, b1, b2, a1, a2; } zc_biq;

/* one thread's scratch */
typedef struct {
    float  *tbuf, *causal, *filt, *env, *cf, *cc;
    zc_cpx *spec, *fbuf, *hbuf;
    zc_dot *dots;
    int    *cnt, *pidx, *mtmp;
} zc_work;

static int fail_msg(const char *msg)
{
    fprintf(stderr, PROG ": %s\n", msg);
    return 1;
}

static double now_s(void)
{
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + 1e-9 * (double)ts.tv_nsec;
}

/* the masters done: a line each under verbose=, one updating line when
 * stderr is a terminal, nothing otherwise */
static void progress(int mode, int done, int total, double t0)
{
    double now, left;

    if (mode == 0) return;
    now  = now_s();
    left = done > 0 ? (now - t0) * (double)(total - done) / (double)done : 0.0;
    fprintf(stderr, "%s" PROG ": %d of %d masters, %.0f s elapsed, about %.0f s left%s%s",
            mode == 2 ? "\r" : "", done, total, now - t0, left,
            mode == 2 ? "      " : "", (mode == 2 && done < total) ? "" : "\n");
    fflush(stderr);
}

static int next_pow2(int n)
{
    int p = 1;

    while (p < n) p <<= 1;
    return p;
}

/* the program's in-place radix-2 transform, binary32 with its twiddles
 * by recurrence; sign -1 forward, +1 inverse, unnormalised */
static void zc_fft(zc_cpx *x, int n, int sign)
{
    int i, j = 0, k, len;

    for (i = 1; i < n; ++i) {
        int bit = n >> 1;

        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) { zc_cpx t = x[i]; x[i] = x[j]; x[j] = t; }
    }
    for (len = 2; len <= n; len <<= 1) {
        double ang = sign * 2.0 * ZC_PI / len;
        zc_cpx wlen;

        wlen.r = (float)cos(ang);
        wlen.i = (float)sin(ang);
        for (i = 0; i < n; i += len) {
            zc_cpx w;

            w.r = 1.0f;
            w.i = 0.0f;
            for (k = 0; k < len / 2; ++k) {
                zc_cpx u = x[i + k], t;
                float  wr, wi;

                t.r = x[i + k + len / 2].r * w.r - x[i + k + len / 2].i * w.i;
                t.i = x[i + k + len / 2].r * w.i + x[i + k + len / 2].i * w.r;
                x[i + k].r           = u.r + t.r;
                x[i + k].i           = u.i + t.i;
                x[i + k + len / 2].r = u.r - t.r;
                x[i + k + len / 2].i = u.i - t.i;
                wr  = w.r * wlen.r - w.i * wlen.i;
                wi  = w.r * wlen.i + w.i * wlen.r;
                w.r = wr;
                w.i = wi;
            }
        }
    }
}

/* the kernel: 0 J0, 1 (J0 - J2)/2 = J1', 2 J1 (the xsi Bessel functions
 * of libm) */
static double zc_kern(int kern, double x)
{
    if (kern == 0) return j0(x);
    if (kern == 2) return j1(x);
    return 0.5 * (j0(x) - jn(2, x));
}

/* the first n positive zeros of the kernel: sign changes on a grid of
 * 0.05 from 0.5 (consecutive zeros lie about pi apart, and J1's zero at
 * the origin is passed over), then 80 bisections, as the program finds
 * them */
static void zc_zeros(int kern, int n, float *z)
{
    double x0 = 0.5, f0 = zc_kern(kern, x0);
    int    m = 0, it;

    while (m < n) {
        double x1 = x0 + 0.05, f1 = zc_kern(kern, x1);

        if (f0 * f1 < 0.0) {
            double lo = x0, hi = x1, flo = f0;

            for (it = 0; it < 80; ++it) {
                double mid = 0.5 * (lo + hi), fm = zc_kern(kern, mid);

                if (flo * fm <= 0.0) hi = mid; else { lo = mid; flo = fm; }
            }
            z[m++] = (float)(0.5 * (lo + hi));
        }
        x0 = x1;
        f0 = f1;
    }
}

/* the order-3 Butterworth low-pass at wc rad/sample as a first-order
 * and a second-order section, by the bilinear transform pre-warped */
static void zc_butter3(double wc, zc_biq s[2])
{
    double wd = 2.0 * tan(0.5 * wc), k = wd * 0.5, a0 = 1.0 + k;
    double w2 = wd * wd, d0 = 4.0 + 2.0 * wd + w2, d1 = -8.0 + 2.0 * w2, d2 = 4.0 - 2.0 * wd + w2;

    s[0].b0 = k / a0;
    s[0].b1 = k / a0;
    s[0].b2 = 0.0;
    s[0].a1 = -(1.0 - k) / a0;
    s[0].a2 = 0.0;
    s[1].b0 = w2 / d0;
    s[1].b1 = 2.0 * w2 / d0;
    s[1].b2 = w2 / d0;
    s[1].a1 = d1 / d0;
    s[1].a2 = d2 / d0;
}

/* the two sections in place, direct form II transposed */
static void zc_biq_fwd(const zc_biq s[2], float *x, int n)
{
    int sec, k;

    for (sec = 0; sec < 2; ++sec) {
        double w1 = 0.0, w2 = 0.0;

        for (k = 0; k < n; ++k) {
            double xk = x[k], yk = s[sec].b0 * xk + w1;

            w1   = s[sec].b1 * xk - s[sec].a1 * yk + w2;
            w2   = s[sec].b2 * xk - s[sec].a2 * yk;
            x[k] = (float)yk;
        }
    }
}

static void zc_reverse(float *x, int n)
{
    int k;

    for (k = 0; k < n / 2; ++k) { float t = x[k]; x[k] = x[n - 1 - k]; x[n - 1 - k] = t; }
}

/* the program's narrowband filter about fc of half-width bw: multiplied
 * by cos(phi k), the low-pass forward and backward, multiplied by 2
 * cos(phi k) (spec D13) */
static void zc_zpbp(float *x, int n, float fc, float bw, float dt)
{
    double wc = 2.0 * ZC_PI * (double)bw * (double)dt, phi;
    zc_biq s[2];
    int    k;

    if (wc <= 0.0 || wc >= ZC_PI) return;
    zc_butter3(wc, s);
    phi = 2.0 * ZC_PI * (double)fc * (double)dt;
    for (k = 0; k < n; ++k) x[k] *= (float)cos(phi * k);
    zc_biq_fwd(s, x, n);
    zc_reverse(x, n);
    zc_biq_fwd(s, x, n);
    zc_reverse(x, n);
    for (k = 0; k < n; ++k) x[k] *= 2.0f * (float)cos(phi * k);
}

/* the envelope of n samples by the analytic signal, on nf >= n points */
static void zc_hilbert(const float *x, float *env, int n, zc_cpx *buf, int nf)
{
    int   k;
    float sc;

    for (k = 0; k < n; ++k)  { buf[k].r = x[k]; buf[k].i = 0.0f; }
    for (k = n; k < nf; ++k) { buf[k].r = 0.0f; buf[k].i = 0.0f; }
    zc_fft(buf, nf, -1);
    buf[0].i = 0.0f;
    for (k = 1; k < nf / 2; ++k) {
        buf[k].r *= 2.0f;
        buf[k].i *= 2.0f;
        buf[nf - k].r = 0.0f;
        buf[nf - k].i = 0.0f;
    }
    if ((nf & 1) == 0) buf[nf / 2].i = 0.0f;
    zc_fft(buf, nf, +1);
    sc = 1.0f / (float)nf;
    for (k = 0; k < n; ++k) {
        float vr = buf[k].r * sc, vi = buf[k].i * sc;

        env[k] = sqrtf(vr * vr + vi * vi);
    }
}

/* the program's ratio at fc: the envelope's peak between r/5000 and
 * r/200 (at most 0.95 of the trace) over the rms of the samples before
 * that window less five (at least two); the peak's sample in kpk. a
 * window past the trace's end holds no peak, and the rms is of the
 * samples there are (issue #655) */
static float zc_snr(const float *tr, int n, float dt, float fc, float r_m, float *filt,
                    float *env, zc_cpx *hbuf, int hn, int *kpk)
{
    float  bw = fc * 0.15f, t_max = (float)(n - 1) * dt, grp_lo = r_m / 5000.0f;
    float  grp_hi = r_m / 200.0f, peak = 0.0f, noise;
    int    i_lo, i_hi, k, kbest = -1, noise_end, cnt = 0;
    double rms2 = 0.0;

    if (grp_hi > 0.95f * t_max) grp_hi = 0.95f * t_max;
    /* held while a float, so a far pair at a fine d1 passes no value
     * past int to a cast (C11 6.3.1.4): from n + 5 on, the window is
     * past the trace and the noise all of it, as at any later start */
    i_lo = grp_lo / dt < (float)n + 5.0f ? (int)(grp_lo / dt) : n + 5;
    i_hi = grp_hi / dt < (float)n ? (int)(grp_hi / dt) : n;
    if (i_lo < 0) i_lo = 0;
    if (i_hi >= n) i_hi = n - 1;
    if (i_hi < i_lo) i_hi = i_lo;
    memcpy(filt, tr, (size_t)n * sizeof *filt);
    zc_zpbp(filt, n, fc, bw, dt);
    zc_hilbert(filt, env, n, hbuf, hn);
    for (k = i_lo; k <= i_hi && k < n; ++k)
        if (env[k] > peak) { peak = env[k]; kbest = k; }
    *kpk = kbest;
    noise_end = i_lo - 5;
    if (noise_end < 2) noise_end = 2;
    if (noise_end > n) noise_end = n;
    for (k = 0; k < noise_end; ++k) { rms2 += (double)filt[k] * (double)filt[k]; ++cnt; }
    noise = (cnt > 0) ? (float)sqrt(rms2 / cnt) : 1e-30f;
    if (noise < 1e-30f) noise = 1e-30f;
    return peak / noise;
}

/* one diagonal-offset curve: branch b takes its crossing pick[b] (or
 * none, -1); kept in order of branch while the frequency rises, every
 * velocity is at least vmin (when positive), the first at least v0min
 * (when positive), and no slope exceeds slope_max; mask marks a dot
 * dropped by those rules. Returns the points kept, packed from 0. */
static int zc_curve(const zc_dot *dots, const int *pick, int nb, int nz, float vmin, float v0min,
                    float slope_max, float *cf, float *cc, int *mask)
{
    float prev_f = -1.0f, prev_c = -1.0f;
    int   first = 1, np = 0, b;

    for (b = 0; b < nb; ++b) {
        const zc_dot *d;
        int           iz = pick[b];
        float         f, c;

        cf[b] = 0.0f;
        cc[b] = 0.0f;
        mask[b] = 0;
        if (iz < 0 || iz >= nz) continue;
        d = &dots[b * nz + iz];
        if (d->f <= 0.0f) continue;
        f = d->f;
        c = d->c;
        if (vmin > 0.0f && c < vmin) { mask[b] = 1; continue; }
        if (!first && f <= prev_f) { mask[b] = 1; continue; }
        if (first && v0min > 0.0f && c < v0min) { mask[b] = 1; continue; }
        if (!first) {
            float df = f - prev_f, slope = (df > 1e-12f) ? (c - prev_c) / df : 0.0f;

            if (slope > slope_max) { mask[b] = 1; continue; }
        }
        cf[np] = f;
        cc[np] = c;
        prev_f = f;
        prev_c = c;
        first  = 0;
        ++np;
    }
    for (b = np; b < nb; ++b) { cf[b] = 0.0f; cc[b] = 0.0f; }
    return np;
}

static void work_free(zc_work *w)
{
    if (w == NULL) return;
    free(w->tbuf); free(w->causal); free(w->filt); free(w->env); free(w->cf); free(w->cc);
    free(w->spec); free(w->fbuf); free(w->hbuf); free(w->dots); free(w->cnt); free(w->pidx);
    free(w->mtmp);
    free(w);
}

static zc_work *work_alloc(int nfft, int ntc, int hn, int nz, int nb)
{
    zc_work *w = calloc(1, sizeof *w);

    if (w == NULL) return NULL;
    w->tbuf   = malloc((size_t)nfft * sizeof *w->tbuf);
    w->causal = malloc((size_t)ntc * sizeof *w->causal);
    w->filt   = malloc((size_t)ntc * sizeof *w->filt);
    w->env    = malloc((size_t)ntc * sizeof *w->env);
    w->cf     = malloc((size_t)nb * sizeof *w->cf);
    w->cc     = malloc((size_t)nb * sizeof *w->cc);
    w->spec   = malloc(((size_t)nfft / 2 + 1) * sizeof *w->spec);
    w->fbuf   = malloc((size_t)nfft * sizeof *w->fbuf);
    w->hbuf   = malloc((size_t)hn * sizeof *w->hbuf);
    w->dots   = malloc((size_t)nb * (size_t)nz * sizeof *w->dots);
    w->cnt    = malloc((size_t)nb * sizeof *w->cnt);
    w->pidx   = malloc((size_t)nb * sizeof *w->pidx);
    w->mtmp   = malloc((size_t)nb * sizeof *w->mtmp);
    if (w->tbuf == NULL || w->causal == NULL || w->filt == NULL || w->env == NULL ||
        w->cf == NULL || w->cc == NULL || w->spec == NULL || w->fbuf == NULL ||
        w->hbuf == NULL || w->dots == NULL || w->cnt == NULL || w->pidx == NULL ||
        w->mtmp == NULL) {
        work_free(w);
        return NULL;
    }
    return w;
}

/* n floats, a short read refused */
static int read_all(gb_file *f, float *buf, size_t n, gb_error *e)
{
    ssize_t got = gb_read_floats(f, buf, n, e);

    if (got < 0) return -1;
    if ((size_t)got < n) return gb_error_set(e, GB_E_IO, "the input ended early");
    return 0;
}

/* n samples of the volume as floats, a short read refused. a double
 * volume's are narrowed by a cast as they are read, as dd type=float
 * narrows them, since the arithmetic is the program's binary32 */
static int read_vol(gb_file *f, int dbl, float *buf, size_t n, gb_error *e)
{
    double tmp[ZC_STAGE];
    size_t done = 0;

    if (!dbl) return read_all(f, buf, n, e);
    while (done < n) {
        size_t  want = n - done < ZC_STAGE ? n - done : ZC_STAGE;
        ssize_t got  = gb_read_doubles(f, tmp, want, e);
        size_t  k;

        if (got < 0) return -1;
        if ((size_t)got < want) return gb_error_set(e, GB_E_IO, "the input ended early");
        for (k = 0; k < want; k++) buf[done + k] = (float)tmp[k];
        done += want;
    }
    return 0;
}

/* past nslab slabs of n samples: a seek where the input can, reads where
 * it cannot (a pipe) */
static int skip_slabs(gb_file *f, int dbl, int nslab, float *buf, size_t n, gb_error *e)
{
    gb_error es;
    int      q;

    if (nslab <= 0) return 0;
    gb_error_clear(&es);
    if (gb_seek(f, (int64_t)nslab * (int64_t)n, GB_SEEK_CUR, &es) == 0) return 0;
    for (q = 0; q < nslab; q++)
        if (read_vol(f, dbl, buf, n, e) != 0) return -1;
    return 0;
}

/* the name at idx of a comma-separated list, trimmed of spaces: its
 * start in *p and its length, or 0 past the end */
static size_t list_item(const char *names, int idx, const char **p)
{
    const char *s = names;
    const char *c;
    size_t      ln;
    int         q;

    for (q = 0; q < idx; q++) {
        c = strchr(s, ',');
        if (c == NULL) { *p = s; return 0; }
        s = c + 1;
    }
    c  = strchr(s, ',');
    ln = c ? (size_t)(c - s) : strlen(s);
    while (ln > 0 && *s == ' ') { s++; ln--; }
    while (ln > 0 && s[ln - 1] == ' ') ln--;
    *p = s;
    return ln;
}

/* the block named or numbered by blk among nblk, pickdisp's rule; a
 * list whose count of names is not nblk, as a window of axis 4
 * leaves, is refused (issue #368). with no block= (blk null) it is
 * ZZ where the list names it, the only block of a volume of one
 * block whatever its name, and block 0 where there is no list;
 * several blocks with no ZZ are refused with the values to give
 * (issue #270). bname gets the block's name in the list, or "" when
 * the volume has none */
static int block_index(const char *src, const char *names, const char *blk, int nblk,
                       int n4, char *bname, size_t nbn)
{
    int ib = -1, given = (blk != NULL);

    if (bname != NULL && nbn > 0) bname[0] = '\0';
    if (!given) blk = names ? "ZZ" : "0";
    if (names != NULL) {
        const char *p;
        size_t      lb = strlen(blk);
        int         nn = 1, idx;

        for (p = names; *p != '\0'; p++) if (*p == ',') nn++;
        if (nn != nblk) {
            fprintf(stderr, PROG ": %s names %d blocks in xcorr_blocks= but holds %d (n4=%d): "
                    "the list no longer matches its blocks, as after a window of axis 4; select the "
                    "block with block= on the whole volume, or put xcorr_blocks= to name the "
                    "blocks kept\n",
                    src, nn, nblk, n4);
            return -1;
        }
        for (idx = 0; idx < nn; idx++) {
            size_t ln = list_item(names, idx, &p);

            if (ln == lb && strncmp(p, blk, lb) == 0) { ib = idx; break; }
        }
        if (ib < 0 && !given) {
            if (nblk > 1) {
                fprintf(stderr, PROG ": block= is not given and the default ZZ is not among %s: "
                        "give block= one of those names, or an index from 0 to %d\n", names,
                        nblk - 1);
                return -1;
            }
            ib = 0;
        }
    }
    if (ib < 0) {
        char *end;
        long  v = strtol(blk, &end, 10);

        if (*blk == '\0' || *end != '\0') {
            fprintf(stderr, PROG ": block=%s is not among %s\n", blk,
                    names ? names : "the blocks, which have no names");
            return -1;
        }
        if (v < 0 || v >= nblk) {
            fprintf(stderr, PROG ": block index %ld outside %d blocks\n", v, nblk);
            return -1;
        }
        ib = (int)v;
    }
    if (ib >= nblk) {
        fprintf(stderr, PROG ": block %s is index %d, outside %d blocks\n", blk, ib, nblk);
        return -1;
    }
    if (names != NULL && bname != NULL && nbn > 0) {
        const char *p;
        size_t      ln = list_item(names, ib, &p);

        if (ln >= nbn) ln = nbn - 1;
        memcpy(bname, p, ln);
        bname[ln] = '\0';
    }
    return ib;
}

/* an output, opened, stamped and given its first three axes */
static gb_file *open_out(const gb_args *a, const char *path, const gb_axis *ax, int nax,
                         gb_error *e)
{
    gb_file *f = (path == NULL) ? gbcli_open_output(a, 1, e) : gb_open_write(path, e);
    int      q;

    if (f == NULL) return NULL;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) != 0) goto bad;
    for (q = 0; q < nax; q++)
        if (gb_axis_set(f, q + 1, ax[q], e) != 0) goto bad;
    return f;
bad:
    gb_discard(f);
    gb_close(f, NULL);
    return NULL;
}

int gb_tool_zerocross(int argc, char **argv)
{
    gb_args      a;
    gb_error     e;
    gb_file     *in = NULL, *rf = NULL, *out = NULL, *side_f[NSIDE];
    const char  *names = NULL, *blk, *opath[NSIDE], *kname = NULL, *fname;
    char         bname[32];
    double      *xy = NULL;     /* recs=, held in double whatever its type */
    float       *slab = NULL, *kz = NULL, *rr = NULL, *o_mask = NULL, *o_pair = NULL;
    gb_complex  *o_dots = NULL, *o_curv = NULL, *o_gv = NULL;
    int         *pm = NULL, *pr = NULL, *mstart = NULL;
    zc_work    **wk = NULL;
    gb_axis      ax1, axs[3];
    double       fmin, fmax, dmin, dmax, smin, vmin, v0min, slopemax, t0;
    int          nd, nt, nrec, nblk = 1, ib, kern, fold, t0mute, t0half, nfft, nz, nb;
    int          kmin, kmax, noff, npair = 0, m, q, nthr = 1, mode, it0, ntc, hn, nfs, dbl;
    long long    ncross = 0, nlow = 0, nkept = 0, nbad = 0;
    size_t       slabn;
    int          rc = 0;

    for (q = 0; q < NSIDE; q++) { opath[q] = NULL; side_f[q] = NULL; }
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

    /* ---- parameters, every one checked before an output opens ---- */
    if (!gbcli_has(&a, "recs")) { rc = fail_msg("recs= must be given"); goto done; }
    fmin     = gbcli_float(&a, "fmin", 0.05);
    fmax     = gbcli_float(&a, "fmax", 2.0);
    dmin     = gbcli_float(&a, "dmin", 0.0);
    dmax     = gbcli_float(&a, "dmax", HUGE_VAL);
    smin     = gbcli_float(&a, "smin", 2.0);
    vmin     = gbcli_float(&a, "vmin", 0.0);
    v0min    = gbcli_float(&a, "v0min", 0.0);
    slopemax = gbcli_float(&a, "slopemax", 0.0);
    nz       = gbcli_int  (&a, "ncross", 58);
    nb       = gbcli_int  (&a, "nbranch", 40);
    kmin     = gbcli_int  (&a, "kmin", 0);
    kmax     = gbcli_int  (&a, "kmax", 0);
    t0mute   = gbcli_int  (&a, "t0mute", 0);
    t0half   = gbcli_bool (&a, "t0half", 0);
    if (!(fmin > 0.0) || !(fmax > fmin) || !isfinite(fmax)) {
        rc = fail_msg("need 0 < fmin < fmax");
        goto done;
    }
    if (!(dmin >= 0.0) || !(dmax >= dmin) || !(smin >= 0.0) || !isfinite(smin) ||
        !(vmin >= 0.0) || !isfinite(vmin) || !(v0min >= 0.0) || !isfinite(v0min) ||
        !isfinite(slopemax) || t0mute < 0) {
        rc = fail_msg("need 0 <= dmin <= dmax, and smin=, vmin=, v0min= and t0mute= not "
                      "negative, slopemax= finite");
        goto done;
    }
    if (nz < 1 || nb < 1 || nz > ZC_MAXZ || nb > ZC_MAXZ) {
        rc = fail_msg("ncross= and nbranch= run from 1 to 256");
        goto done;
    }
    if (kmax < kmin) { int t = kmin; kmin = kmax; kmax = t; }
    if (kmax - kmin > 2 * ZC_MAXZ) { rc = fail_msg("kmin= to kmax= spans too many offsets"); goto done; }
    noff = kmax - kmin + 1;
    for (q = 0; q < NSIDE; q++) {
        if (gbcli_output_named(&a, okey[q], &opath[q], &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }

    /* ---- the volume: lag, receiver, master, blocks ---- */
    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("zerocross", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    /* a double volume is read as float, and said once the work starts */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    nd = gb_ndim(in);
    if (nd < 3) { rc = fail_msg("the volume needs lag, receiver, and master axes"); goto done; }
    ax1  = gb_axis_get(in, 1);
    nt   = ax1.n;
    nrec = gb_axis_get(in, 2).n;
    for (q = 4; q <= nd; q++) nblk *= gb_axis_get(in, q).n;
    if (gb_axis_get(in, 3).n != nrec) {
        fprintf(stderr, PROG ": every station must be a master: n3=%d but n2=%d\n",
                gb_axis_get(in, 3).n, nrec);
        rc = 1;
        goto done;
    }
    if (!(ax1.d > 0.0) || !isfinite(ax1.o)) { rc = fail_msg("axis 1 must be lag, d1 > 0"); goto done; }
    /* the lag interval is a float in the program's arithmetic: one it
     * holds as 0 or inf made every pair's window nan, and a denormal
     * keeps few of its digits */
    if (!(ax1.d >= FLT_MIN && ax1.d <= FLT_MAX)) {
        char b1[GB_NUM_MAX];

        if (gb_fmt_double(b1, sizeof b1, ax1.d) < 0) snprintf(b1, sizeof b1, "?");
        fprintf(stderr, PROG ": d1=%s is outside the normal range of binary32, 2^-126 to below 2^128 s: "
                "the lags are the program's binary32 arithmetic (the manual's description says what the "
                "input holds)\n", b1);
        rc = 1;
        goto done;
    }
    if (nt < 2 || nt > (1 << 26)) { rc = fail_msg("the lag axis is too short or too long"); goto done; }
    /* the zero lag past the axis is refused, as ftan refuses it; it was
     * taken as the last sample (issue #683) */
    if (ax1.o < 0.0 && !(-ax1.o / ax1.d < (double)nt - 0.5)) {
        fprintf(stderr, PROG ": the zero lag lies outside axis 1: -o1/d1 = %.0f is past its %d "
                "samples; axis 1 is the lag, with the zero lag on it, as xcorr domain=time "
                "writes it (the manual's description says what the input holds)\n", -ax1.o / ax1.d, nt);
        rc = 1;
        goto done;
    }
    if (!(fmax < 0.5 / ax1.d)) {
        fprintf(stderr, PROG ": fmax=%g is not below the Nyquist frequency %g Hz\n", fmax,
                0.5 / ax1.d);
        rc = 1;
        goto done;
    }
    (void)gb_get_string(in, "xcorr_blocks", &names);
    blk = gbcli_str(&a, "block", NULL);
    ib  = block_index(gbcli_input(&a, 0) ? gbcli_input(&a, 0) : "stdin", names, blk, nblk,
                      nd >= 4 ? gb_axis_get(in, 4).n : 1, bname, sizeof bname);
    if (ib < 0) { rc = 1; goto done; }
    if (blk == NULL) blk = names ? bname : "0";    /* no block=: the block read, by its name */

    /* ---- the kernel and the fold: a block the list names decides its
     * kernel, by name or by index (ADR 0072, issue #368) ---- */
    {
        static const char *const kn[3] = { "j0", "dj1", "j1" };
        const char *want = NULL;
        char        lbl[80];

        if (strcmp(blk, bname) == 0) snprintf(lbl, sizeof lbl, "%s", bname);
        else snprintf(lbl, sizeof lbl, "%.32s (%s)", blk, bname);
        if (names != NULL) {
            if (strcmp(bname, "ZZ") == 0) want = "j0";
            else if (strcmp(bname, "RR") == 0 || strcmp(bname, "TT") == 0) want = "dj1";
            else if (strcmp(bname, "ZR") == 0 || strcmp(bname, "RZ") == 0) want = "j1";
            else if (strcmp(bname, "RT") == 0 || strcmp(bname, "TR") == 0 ||
                     strcmp(bname, "ZT") == 0 || strcmp(bname, "TZ") == 0) {
                fprintf(stderr, PROG ": block %s has no diffuse-field kernel: it vanishes in "
                        "a diffuse field (ADR 0072)\n", lbl);
                rc = 1;
                goto done;
            }
        }
        kname = gbcli_has(&a, "kernel") ? gbcli_str(&a, "kernel", "j0") : (want ? want : "j0");
        if (want != NULL && strcmp(kname, want) != 0) {
            fprintf(stderr, PROG ": block %s reads with kernel=%s, not kernel=%s\n", lbl, want,
                    kname);
            rc = 1;
            goto done;
        }
        for (kern = 0; kern < 3 && strcmp(kname, kn[kern]) != 0; kern++) {}
        if (kern == 3) {
            fprintf(stderr, PROG ": kernel=%s is not j0, dj1 or j1\n", kname);
            rc = 1;
            goto done;
        }
        /* zc_kern's numbering: 0 J0, 1 J1', 2 J1 */
        fname = gbcli_has(&a, "fold") ? gbcli_str(&a, "fold", "even") : (kern == 2 ? "odd" : "even");
        if      (strcmp(fname, "even") == 0) fold = 1;
        else if (strcmp(fname, "odd") == 0)  fold = -1;
        else if (strcmp(fname, "none") == 0) fold = 0;
        else {
            fprintf(stderr, PROG ": fold=%s is not even, odd or none\n", fname);
            rc = 1;
            goto done;
        }
        if ((kern == 2 && fold == 1) || (kern != 2 && fold == -1))
            fprintf(stderr, PROG ": fold=%s does not match kernel=%s: the folded trace cancels "
                    "the signal\n", fname, kname);
    }

    /* ---- the stations and the pairs: the program's order, master i3,
     * receivers i2 below it ---- */
    rf = gb_open_read(gbcli_str(&a, "recs", NULL), &e);
    if (rf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_axis_get(rf, 1).n != 2 || gb_size(rf) != 2 * (int64_t)nrec) {
        fprintf(stderr, PROG ": recs= must hold n1 = 2 and n2 = %d stations\n", nrec);
        rc = 1;
        goto done;
    }
    xy = malloc(2 * (size_t)nrec * sizeof *xy);
    mstart = malloc(((size_t)nrec + 1) * sizeof *mstart);
    if (xy == NULL || mstart == NULL) { rc = fail_msg("out of memory"); goto done; }
    /* recs= is read in its own type, float or double, as ftan and
     * eikonal read it; the distances are double either way, and a
     * float table's are those it always gave */
    {
        ssize_t got = gb_read_reals(rf, xy, 2 * (size_t)nrec, &e);

        if (got >= 0 && got < 2 * (ssize_t)nrec)
            gb_error_set(&e, GB_E_IO, "the input ended early");
        if (got < 2 * (ssize_t)nrec) { rc = gbcli_fail(PROG, &e); goto done; }
    }
    for (m = 0; m < nrec; m++) {
        if (!isfinite(xy[2 * m]) || !isfinite(xy[2 * m + 1])) {
            fprintf(stderr, PROG ": station %d of recs= is not finite\n", m);
            rc = 1;
            goto done;
        }
    }
    {
        int nsame = 0, pass;

        for (pass = 0; pass < 2; pass++) {
            int i3, i2;

            npair = 0;
            for (i3 = 0; i3 < nrec; i3++) {
                mstart[i3] = npair;
                for (i2 = 0; i2 < i3; i2++) {
                    double d = hypot(xy[2 * i2] - xy[2 * i3],
                                     xy[2 * i2 + 1] - xy[2 * i3 + 1]);

                    if (d < dmin || d > dmax) continue;
                    if (!(d > 0.0)) { if (pass == 0) nsame++; continue; }
                    /* the separation and the velocities from it are floats in the crossings: r,
                     * omega r (a dot's velocity) and r / dt (the group velocity) are held below
                     * half of FLT_MAX, a margin so the float rounding of omega, r and dt cannot
                     * pass it. fmax= is below Nyquist and d1 in binary32's normal range by now */
                    if (pass == 0 && !(d <= 0.5 * FLT_MAX && 2.0 * ZC_PI * fmax * d <= 0.5 * FLT_MAX &&
                                       d / ax1.d <= 0.5 * FLT_MAX)) {
                        fprintf(stderr, PROG ": stations %d and %d of recs= are too far apart for velocities in "
                                "float: their distance r must keep r, 2 pi fmax= r and r over d1 below half the "
                                "largest float, about 1.7e38, or a velocity of the pair is inf; recs= holds x and "
                                "y in metres, and dmax= leaves out longer pairs (recs= in the manual)\n", i2, i3);
                        rc = 1;
                        goto done;
                    }
                    if (pass == 1) { pm[npair] = i3; pr[npair] = i2; rr[npair] = (float)d; }
                    npair++;
                }
            }
            mstart[nrec] = npair;
            if (pass == 0) {
                if (npair == 0) { rc = fail_msg("no pair between dmin= and dmax="); goto done; }
                pm = malloc((size_t)npair * sizeof *pm);
                pr = malloc((size_t)npair * sizeof *pr);
                rr = malloc((size_t)npair * sizeof *rr);
                if (pm == NULL || pr == NULL || rr == NULL) {
                    rc = fail_msg("out of memory");
                    goto done;
                }
            }
        }
        if (nsame > 0)
            fprintf(stderr, PROG ": %d pair(s) of stations at one point dropped\n", nsame);
    }

    /* ---- the transform, the zeros, the work space ---- */
    it0 = ax1.o < 0.0 ? (int)lround(-ax1.o / ax1.d) : 0;
    nfft = next_pow2(nt) * 4;
    if (gbcli_has(&a, "pad")) {
        int pad = gbcli_int(&a, "pad", 0);

        if (pad < 2 || pad > (1 << 26)) { rc = fail_msg("pad= runs from 2 to 2^26"); goto done; }
        nfft = next_pow2(pad);
    }
    if (nfft > (1 << 26)) { rc = fail_msg("the transform is too long"); goto done; }
    nfs = nfft / 2 + 1;
    ntc = nt - it0;
    if (ntc < 1) ntc = 1;
    hn  = next_pow2(ntc);
    kz  = malloc((size_t)nb * sizeof *kz);
    if (kz == NULL) { rc = fail_msg("out of memory"); goto done; }
    zc_zeros(kern, nb, kz);
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    wk = calloc((size_t)nthr, sizeof *wk);
    if (wk == NULL) { rc = fail_msg("out of memory"); goto done; }
    for (q = 0; q < nthr; q++) {
        wk[q] = work_alloc(nfft, ntc, hn, nz, nb);
        if (wk[q] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    slabn = (size_t)nrec * (size_t)nt;
    slab  = malloc(slabn * sizeof *slab);
    {
        size_t most = 0;

        for (m = 0; m < nrec; m++)
            if ((size_t)(mstart[m + 1] - mstart[m]) > most) most = (size_t)(mstart[m + 1] - mstart[m]);
        if (most == 0) most = 1;
        o_dots = malloc(most * (size_t)nz * (size_t)nb * sizeof *o_dots);
        o_curv = malloc(most * (size_t)nb * (size_t)noff * sizeof *o_curv);
        o_mask = malloc(most * (size_t)nb * (size_t)noff * sizeof *o_mask);
        o_pair = malloc(most * 6 * sizeof *o_pair);
        o_gv   = malloc(most * (size_t)nz * sizeof *o_gv);
        if (slab == NULL || o_dots == NULL || o_curv == NULL || o_mask == NULL ||
            o_pair == NULL || o_gv == NULL) {
            rc = fail_msg("out of memory: one master's pairs do not fit");
            goto done;
        }
    }

    /* ---- the outputs open before the work, so a bad name costs nothing ---- */
    axs[0].n = nz;    axs[0].o = 0.0; axs[0].d = 1.0; axs[0].label = "Crossing"; axs[0].unit = NULL;
    axs[1].n = nb;    axs[1].o = 0.0; axs[1].d = 1.0; axs[1].label = "Branch";   axs[1].unit = NULL;
    axs[2].n = npair; axs[2].o = 0.0; axs[2].d = 1.0; axs[2].label = "Pair";     axs[2].unit = NULL;
    out = open_out(&a, NULL, axs, 3, &e);
    if (out == NULL || gb_format_set(out, GB_NATIVE_COMPLEX, &e) != 0 ||
        gb_put_string(out, "kernel", kname, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    for (q = 0; q < NSIDE; q++) {
        gb_axis sa[3];
        int     na = 3;

        if (opath[q] == NULL) continue;
        sa[0] = axs[1];
        sa[1] = axs[1]; sa[1].n = noff; sa[1].o = kmin; sa[1].label = "Offset";
        sa[2] = axs[2];
        if (q == O_PAIR) {
            sa[0].n = 6; sa[0].label = NULL;
            sa[1] = axs[2];
            na = 2;
        } else if (q == O_GVEL) {
            sa[0] = axs[0];
            sa[1] = axs[2];
            na = 2;
        }
        side_f[q] = open_out(&a, opath[q], sa, na, &e);
        if (side_f[q] == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        if (q == O_CURVES || q == O_GVEL) {
            if (gb_format_set(side_f[q], GB_NATIVE_COMPLEX, &e) != 0 ||
                gb_put_string(side_f[q], "kernel", kname, &e) != 0) {
                rc = gbcli_fail(PROG, &e);
                goto done;
            }
        }
    }
    if (dbl)
        fprintf(stderr, PROG ": %s is double and is read as float, as " GB_CLI_PREFIX "dd "
                "type=float would narrow it: the dots are the program's binary32 arithmetic, "
                "written as complex float (docs/specs/crossing-heatmap-v1.md D1, D11)\n",
                gbcli_input(&a, 0) ? gbcli_input(&a, 0) : "stdin");
    if (a.verbose)
        fprintf(stderr, PROG ": %d pairs of %d stations, block %s, kernel=%s, fold=%s, "
                "%g to %g Hz, nfft %d, first zeros %.4f %.4f, %d thread(s)\n", npair, nrec, blk,
                kname, fname, fmin, fmax, nfft, (double)kz[0], (double)kz[nb > 1 ? 1 : 0], nthr);

    /* ---- the masters, one slab at a time ---- */
    if (skip_slabs(in, dbl, ib * nrec, slab, slabn, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    mode = a.verbose ? 1 : (isatty(2) ? 2 : 0);
    t0   = now_s();
    {
        const float dt = (float)ax1.d, fminf = (float)fmin, fmaxf = (float)fmax;
        const float df = 1.0f / ((float)nfft * dt);
        /* held to nfs while a float: a d1 near FLT_MAX makes df 0, and
         * a band past the spectrum then reads as its end, no value past
         * int converted */
        int         kf_lo = fminf / df < (float)nfs ? (int)(fminf / df) : nfs;
        int         kf_hi = (fmaxf / df < (float)nfs ? (int)(fmaxf / df) : nfs) + 1;

        if (kf_lo < 1) kf_lo = 1;
        if (kf_hi >= nfs) kf_hi = nfs - 1;
        for (m = 0; m < nrec; m++) {
            int p0 = mstart[m], np = mstart[m + 1] - mstart[m], j;

            if (read_vol(in, dbl, slab, slabn, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
            if (np == 0) { if (m % 50 == 0 || m == nrec - 1) progress(mode, m + 1, nrec, t0); continue; }
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 4) reduction(+:ncross, nlow, nkept, nbad)
#endif
            for (j = 0; j < np; j++) {
                int          th = 0, p = p0 + j, k, kf, g, ngv = 0, ko;
                zc_work     *w;
                const float *x = slab + (size_t)pr[p] * (size_t)nt;
                float        r_m = rr[p], prev;
                int          kmv = nt - 1 - it0, bad = 0;

#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                w = wk[th];
                /* a trace holding a sample that is not finite is left out,
                 * read as zeros, and counted, as ftan has it (issue #681) */
                for (k = 0; k < nt && !bad; ++k) bad = !isfinite(x[k]);
                if (bad) nbad++;
                /* the causal trace, folded */
                memset(w->tbuf, 0, (size_t)nfft * sizeof *w->tbuf);
                if (kmv >= nfft) kmv = nfft - 1;
                for (k = 0; k <= kmv; ++k) {
                    float fwd = bad ? 0.0f : x[it0 + k], rev = 0.0f;
                    int   km  = it0 - k;

                    if (!bad && fold != 0 && km >= 0 && km < nt) rev = x[km];
                    w->tbuf[k] = (fold != 0) ? 0.5f * (fwd + (float)fold * rev) : fwd;
                }
                if (t0mute > 0) {
                    for (k = 0; k < t0mute && k <= kmv; ++k) w->tbuf[k] = 0.0f;
                    for (k = t0mute; k < 2 * t0mute && k <= kmv; ++k)
                        w->tbuf[k] *= 0.5f * (1.0f - cosf((float)ZC_PI *
                                      ((float)(k - t0mute) + 0.5f) / (float)t0mute));
                }
                for (k = 0; k < ntc; ++k) w->causal[k] = k < nfft ? w->tbuf[k] : 0.0f;
                if (t0half) w->tbuf[0] *= 0.5f;
                for (k = 0; k < nfft; ++k) { w->fbuf[k].r = w->tbuf[k]; w->fbuf[k].i = 0.0f; }
                zc_fft(w->fbuf, nfft, -1);
                for (k = 0; k < nfs; ++k) w->spec[k] = w->fbuf[k];

                /* the crossings, each a dot on every branch */
                memset(w->dots, 0, (size_t)nb * (size_t)nz * sizeof *w->dots);
                memset(w->cnt, 0, (size_t)nb * sizeof *w->cnt);
                {
                    gb_complex *gv = o_gv + (size_t)j * (size_t)nz;

                    for (k = 0; k < nz; ++k) { gv[k].re = 0.0f; gv[k].im = 0.0f; }
                    prev = kern == 2 ? w->spec[kf_lo - 1].i : w->spec[kf_lo - 1].r;
                    for (kf = kf_lo; kf <= kf_hi; ++kf) {
                        float cur = kern == 2 ? w->spec[kf].i : w->spec[kf].r;

                        if (prev * cur < 0.0f) {
                            float frac = prev / (prev - cur);
                            float fx   = ((float)(kf - 1) + frac) * df;
                            float omega;
                            int   kpk  = -1;

                            if (fx < fminf || fx > fmaxf) { prev = cur; continue; }
                            ncross++;
                            if ((smin > 0.0 || side_f[O_GVEL] != NULL) && ntc >= 4) {
                                float s = zc_snr(w->causal, ntc, dt, fx, r_m, w->filt, w->env,
                                                 w->hbuf, hn, &kpk);

                                if (smin > 0.0 && s < (float)smin) { nlow++; prev = cur; continue; }
                            }
                            nkept++;
                            if (kpk > 0 && ngv < nz) {
                                gv[ngv].re = fx;
                                gv[ngv].im = r_m / ((float)kpk * dt);
                                ngv++;
                            }
                            omega = (float)(2.0 * ZC_PI * (double)fx);
                            for (g = 0; g < nb; ++g) {
                                float c = omega * r_m / kz[g];
                                int   iz;

                                if (vmin > 0.0 && c < (float)vmin) continue;
                                iz = w->cnt[g];
                                if (iz >= nz) continue;
                                w->dots[g * nz + iz].f = fx;
                                w->dots[g * nz + iz].c = c;
                                w->cnt[g]++;
                            }
                        }
                        prev = cur;
                    }
                }
                {
                    gb_complex *od = o_dots + (size_t)j * (size_t)nz * (size_t)nb;
                    int         b, iz;

                    for (b = 0; b < nb; ++b)
                        for (iz = 0; iz < nz; ++iz) {
                            od[iz + nz * b].re = w->dots[b * nz + iz].f;
                            od[iz + nz * b].im = w->dots[b * nz + iz].c;
                        }
                }
                /* the diagonal-offset curves */
                for (ko = 0; ko < noff; ++ko) {
                    gb_complex *oc = o_curv + ((size_t)j * (size_t)noff + (size_t)ko) * (size_t)nb;
                    float *om = o_mask + ((size_t)j * (size_t)noff + (size_t)ko) * (size_t)nb;
                    int    b;

                    for (b = 0; b < nb; ++b) {
                        int iz = b + kmin + ko;

                        w->pidx[b] = (iz >= 0 && iz < nz) ? iz : -1;
                    }
                    zc_curve(w->dots, w->pidx, nb, nz, (float)vmin, (float)v0min, (float)slopemax,
                             w->cf, w->cc, w->mtmp);
                    for (b = 0; b < nb; ++b) {
                        oc[b].re = w->cf[b];
                        oc[b].im = w->cc[b];
                        om[b]    = (float)w->mtmp[b];
                    }
                }
                {
                    float *op = o_pair + (size_t)j * 6;

                    op[0] = (float)pm[p];
                    op[1] = (float)pr[p];
                    op[2] = (float)xy[2 * pm[p]];
                    op[3] = (float)xy[2 * pm[p] + 1];
                    op[4] = (float)xy[2 * pr[p]];
                    op[5] = (float)xy[2 * pr[p] + 1];
                }
            }
            /* this master's pairs, in order */
            if (gb_write_complex(out, o_dots, (size_t)np * (size_t)nz * (size_t)nb, &e) < 0 ||
                (side_f[O_CURVES] != NULL &&
                 gb_write_complex(side_f[O_CURVES], o_curv,
                                  (size_t)np * (size_t)nb * (size_t)noff, &e) < 0) ||
                (side_f[O_MASK] != NULL &&
                 gb_write_floats(side_f[O_MASK], o_mask, (size_t)np * (size_t)nb * (size_t)noff,
                                 &e) < 0) ||
                (side_f[O_PAIR] != NULL &&
                 gb_write_floats(side_f[O_PAIR], o_pair, (size_t)np * 6, &e) < 0) ||
                (side_f[O_GVEL] != NULL &&
                 gb_write_complex(side_f[O_GVEL], o_gv, (size_t)np * (size_t)nz, &e) < 0)) {
                rc = gbcli_fail(PROG, &e);
                goto done;
            }
            if (m % 50 == 0 || m == nrec - 1) progress(mode, m + 1, nrec, t0);
        }
    }
    if (nbad > 0)
        fprintf(stderr, PROG ": %lld trace(s) held a sample that is not finite and were "
                "left out\n", nbad);
    fprintf(stderr, PROG ": %d pair(s), %lld crossings, %lld kept%s\n", npair, ncross, nkept,
            smin > 0.0 ? (nlow > 0 ? ", the rest below smin=" : "") : " (no ratio gate)");

done:
    if (wk != NULL) for (q = 0; q < nthr; q++) work_free(wk[q]);
    free(wk);
    free(xy); free(slab); free(kz); free(rr); free(pm); free(pr); free(mstart);
    free(o_dots); free(o_curv); free(o_mask); free(o_pair); free(o_gv);
    gb_close(in, &e);
    gb_close(rf, &e);
    if (rc != 0) {
        gb_discard(out);
        for (q = 0; q < NSIDE; q++) gb_discard(side_f[q]);
    }
    for (q = 0; q < NSIDE; q++)
        if (gb_close(side_f[q], &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
