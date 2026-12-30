/* the eikonal tool: Phase and group velocity maps by eikonal tomography of a correlation volume.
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
 * Algorithm:  after Girard (2026), Kilauea_ambient NEW_CODES
 *             Meikonal_ant.c, a maintainer's program; eikonal
 *             tomography after Lin, Ritzwoller and Snieder (2009),
 *             Geophysical Journal International 177(3):1091-1110,
 *             doi:10.1111/j.1365-246X.2009.04105.x; the arrival
 *             times by frequency-time analysis after Dziewonski, Bloch
 *             and Landisman (1969), Bulletin of the Seismological
 *             Society of America 59(1):427-444,
 *             doi:10.1785/BSSA0590010427.
 */
/* docs/specs/ftan-eikonal-v1.md sect. 5. Every station is a virtual
 * source. Per source and band the arrival times at every other station
 * are picked on the receiver-side stack (ftan_core.h), the phase times
 * made continuous outward from the source on the reduced time, and the
 * gradient of each time surface fitted over the stations within
 * radius=; its magnitude is the local slowness in the source's
 * propagation direction. The sums over sources give per cell the mean
 * slowness, its scatter, and the 2-psi fit. The masters run in
 * sequence, a slab of receivers at a time; their receivers run in
 * parallel, and every sum is taken in station order, so the bytes do
 * not depend on the thread count. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <unistd.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#include "../ftan/ftan_core.h"

#define PROG "eikonal"
#define NACC 10              /* per cell and band: n, c, s, t, tc, ts, cc, ss, cs, tt */
#define NONE (-1e30)         /* no pick: the lags of the source-aware modes are signed */

/* the outputs after the phase velocity map: eight maps, then the times */
enum { O_GROUP, O_SCAT, O_GSCAT, O_HITS, O_ANIS, O_FAST, O_GANIS, O_GFAST, NMAP,
       O_TIMES = NMAP, NSIDE };

static const char *const okey[NSIDE] = {
    "groupout", "scatterout", "groupscatterout", "hitsout", "anisout", "fastout",
    "groupanisout", "groupfastout", "timesout"
};

/* what ref= may be, the words of its refusals */
#define REF_LAYOUT "ref= is a curve: n1 = 2 (frequency in Hz, phase velocity in m/s), " \
                   "n2 >= 2 points, or one axis of a velocity per frequency bin, unit1=Hz"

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

/* the sources done: a line each under verbose=, one updating line when
 * stderr is a terminal, nothing otherwise (arraybeam's rule) */
static void progress(int mode, int done, int total, double t0)
{
    double now, left;

    if (mode == 0) return;
    now  = now_s();
    left = done > 0 ? (now - t0) * (double)(total - done) / (double)done : 0.0;
    fprintf(stderr, "%s" PROG ": %d of %d sources, %.0f s elapsed, about %.0f s left%s%s",
            mode == 2 ? "\r" : "", done, total, now - t0, left,
            mode == 2 ? "      " : "", (mode == 2 && done < total) ? "" : "\n");
    fflush(stderr);
}

/* sample o of a grid held as float (f) or as double (d, f then NULL) */
static double grid_at(const float *f, const double *d, size_t o)
{
    return d ? d[o] : (double)f[o];
}

/* v into sample o of a grid: as it is when double, narrowed when float */
static void grid_put(float *f, double *d, size_t o, double v)
{
    if (d) d[o] = v;
    else   f[o] = (float)v;
}

/* the reference curve, np pairs (f, v) held as float (cf) or double
 * (cd), at f: linear between its points and its end values beyond them */
static double ref_at(const float *cf, const double *cd, int np, double f)
{
    int k;

    if (f <= grid_at(cf, cd, 0)) return grid_at(cf, cd, 1);
    for (k = 1; k < np; k++) {
        size_t j  = 2 * (size_t)k;
        double f0 = grid_at(cf, cd, j - 2), f1 = grid_at(cf, cd, j);
        double v0 = grid_at(cf, cd, j - 1), v1 = grid_at(cf, cd, j + 1);

        if (f <= f1) return v0 + (f - f0) / (f1 - f0) * (v1 - v0);
    }
    return grid_at(cf, cd, 2 * (size_t)np - 1);
}

/* a ref= of one axis in Hz, the curve pickpanel writes (issue #358):
 * its n values, read into the second half of a buffer of 2 n, float
 * (cf) or double (cd), become (frequency, velocity) pairs from the
 * front. bin k is at o1 + k d1 in the file's type, the product rounded
 * before the sum as two statements keep it (clang fuses a multiply-add
 * within one): the frequency pickpanel refout= writes. a bin of zero
 * is outside the curve and left out. a pair is written no further
 * than the place of the bin it is made from. returns the count of
 * pairs. */
static int curve_pairs(float *cf, double *cd, int n, double o1, double d1)
{
    int k, np = 0;

    for (k = 0; k < n; k++) {
        const size_t o = 2 * (size_t)np;
        const double v = grid_at(cf, cd, (size_t)n + (size_t)k);
        double       f;

        if (v == 0.0) continue;
        f  = (double)k * d1;
        f += o1;
        grid_put(cf, cd, o, f);
        grid_put(cf, cd, o + 1, v);
        np++;
    }
    return np;
}

/* the np pairs of a reference, float (cf) or double (cd), without
 * those whose frequency or velocity is not finite: the rest moved to
 * the front in their order, as pickdisp leaves such a point out (part
 * of issue #358). returns the count of pairs left. */
static int finite_pairs(float *cf, double *cd, int np)
{
    int q, nk = 0;

    for (q = 0; q < np; q++) {
        const size_t j  = 2 * (size_t)q;
        const double fq = grid_at(cf, cd, j), vq = grid_at(cf, cd, j + 1);

        if (!isfinite(fq) || !isfinite(vq)) continue;
        grid_put(cf, cd, 2 * (size_t)nk, fq);
        grid_put(cf, cd, 2 * (size_t)nk + 1, vq);
        nk++;
    }
    return nk;
}

/* n samples into a float buffer, or a double one when db is not NULL
 * (float data widened exactly), a short read refused */
static int read_all(gb_file *f, float *buf, double *db, size_t n, gb_error *e)
{
    ssize_t got = db ? gb_read_reals(f, db, n, e) : gb_read_floats(f, buf, n, e);

    if (got < 0) return -1;
    if ((size_t)got < n) return gb_error_set(e, GB_E_IO, "the input ended early");
    return 0;
}

/* past nslab slabs of n samples: a seek where the input can, reads into
 * buf or db where it cannot (a pipe) */
static int skip_slabs(gb_file *f, int nslab, float *buf, double *db, size_t n, gb_error *e)
{
    gb_error es;
    int      q;

    if (nslab <= 0) return 0;
    gb_error_clear(&es);
    if (gb_seek(f, (int64_t)nslab * (int64_t)n, GB_SEEK_CUR, &es) == 0) return 0;
    for (q = 0; q < nslab; q++)
        if (read_all(f, buf, db, n, e) != 0) return -1;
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

/* the sign the block named bname takes from the transverse's
 * handedness: a block of one T index (RT, TR, ZT, TZ, TP, PT) turns
 * sign with T, and its phase with it. xcorr takes T clockwise from R
 * and says so in xcorr_transverse=; a volume that says counterclockwise
 * is read negated, that convention's conversion, and one with another
 * value or none is read as clockwise; each but clockwise says so in
 * one line (surface-wave D6, issue #69). returns 1 or -1. */
static int transverse_sign(const gb_file *in, const char *src, const char *bname)
{
    const char *s = NULL;
    int         has;

    if (strlen(bname) != 2 || (bname[0] == 'T') == (bname[1] == 'T')) return 1;
    has = gb_get_string(in, "xcorr_transverse", &s);
    if (has && strcmp(s, "clockwise") == 0) return 1;
    if (has && strcmp(s, "counterclockwise") == 0) {
        fprintf(stderr, PROG ": %s takes T counterclockwise from R "
                "(xcorr_transverse=counterclockwise), so block %s, whose sign turns with T, "
                "is read negated, as T clockwise from R gives it\n", src, bname);
        return -1;
    }
    if (has)
        fprintf(stderr, PROG ": %s says xcorr_transverse=%s, neither clockwise nor "
                "counterclockwise, so block %s, whose sign turns with T, is read with T "
                "clockwise from R, as xcorr writes it\n", src, s, bname);
    else
        fprintf(stderr, PROG ": %s has no xcorr_transverse=, so block %s, whose sign turns "
                "with T, is read with T clockwise from R, as xcorr writes it; a volume xcorr "
                "rotated before 2026-11-17 has T counterclockwise, which "
                "xcorr_transverse=counterclockwise in its header says\n", src, bname);
    return 1;
}

/* n samples negated in place, in the buffer that holds them */
static void negate(float *buf, double *db, size_t n)
{
    size_t k;

    if (db != NULL) for (k = 0; k < n; k++) db[k]  = -db[k];
    else            for (k = 0; k < n; k++) buf[k] = -buf[k];
}

/* an output on three axes, opened and described, native_double when
 * dbl; path null is the primary output */
static gb_file *open_out(const gb_args *a, const char *path, gb_axis a1, gb_axis a2,
                         gb_axis a3, int dbl, gb_error *e)
{
    gb_file *f = (path == NULL) ? gbcli_open_output(a, 1, e) : gb_open_write(path, e);

    if (f == NULL) return NULL;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) != 0 ||
        (dbl && gb_format_set(f, GB_NATIVE_DOUBLE, e) != 0) ||
        gb_axis_set(f, 1, a1, e) != 0 || gb_axis_set(f, 2, a2, e) != 0 ||
        gb_axis_set(f, 3, a3, e) != 0) {
        gb_discard(f);
        gb_close(f, NULL);
        return NULL;
    }
    return f;
}

static double min_d(double x, double y) { return x < y ? x : y; }

/* the least-squares plane t = a + gx x + gy y through n points; the rms
 * residual, or -1 when the points lie on a line */
static double plane_fit(const double *x, const double *y, const double *t, int n,
                        double *gx, double *gy)
{
    double sx = 0, sy = 0, st = 0, sxx = 0, syy = 0, sxy = 0, sxt = 0, syt = 0;
    double mx, my, mt, cxx, cyy, cxy, cxt, cyt, det, res = 0.0;
    int    i;

    for (i = 0; i < n; i++) {
        sx  += x[i];        sy  += y[i];        st  += t[i];
        sxx += x[i] * x[i]; syy += y[i] * y[i]; sxy += x[i] * y[i];
        sxt += x[i] * t[i]; syt += y[i] * t[i];
    }
    mx  = sx / n;  my  = sy / n;  mt = st / n;
    cxx = sxx / n - mx * mx;  cyy = syy / n - my * my;  cxy = sxy / n - mx * my;
    cxt = sxt / n - mx * mt;  cyt = syt / n - my * mt;
    det = cxx * cyy - cxy * cxy;
    if (det <= 1e-6 * (cxx * cyy + 1e-30)) return -1.0;
    *gx = (cyt * (-cxy) + cxt * cyy) / det;
    *gy = (cxx * cyt - cxy * cxt) / det;
    for (i = 0; i < n; i++) {
        double e = t[i] - mt - *gx * (x[i] - mx) - *gy * (y[i] - my);

        res += e * e;
    }
    return sqrt(res / n);
}

/* the slope of t against the distance rho along (ux, uy) through n
 * points, as the gradient (gx, gy); the rms residual, or -1 when the
 * points spread less than 100 m along the line */
static double line_fit(const double *x, const double *y, const double *t, int n, double ux,
                       double uy, double *gx, double *gy)
{
    double sr = 0, st = 0, srr = 0, srt = 0, vr, sl, res = 0.0;
    int    i;

    for (i = 0; i < n; i++) {
        double rho = x[i] * ux + y[i] * uy;

        sr += rho; st += t[i]; srr += rho * rho; srt += rho * t[i];
    }
    vr = srr / n - (sr / n) * (sr / n);
    if (vr < 1e4) return -1.0;
    sl = (srt / n - (sr / n) * (st / n)) / vr;
    for (i = 0; i < n; i++) {
        double rho = x[i] * ux + y[i] * uy, e = t[i] - st / n - sl * (rho - sr / n);

        res += e * e;
    }
    *gx = sl * ux;
    *gy = sl * uy;
    return sqrt(res / n);
}

/* the determinant of a 3 by 3 matrix */
static double det3(double m[3][3])
{
    return m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
         - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
         + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
}

int gb_tool_eikonal(int argc, char **argv)
{
    gb_args      a;
    gb_error     e;
    gb_file     *in = NULL, *rf = NULL, *cf = NULL, *out = NULL, *side_f[NSIDE];
    const char  *names = NULL, *blk, *sides, *modes, *noises, *opath[NSIDE];
    float       *xy = NULL, *crv = NULL, *slab = NULL, *map[NMAP + 1], *times = NULL;
    double      *dxy = NULL, *dcrv = NULL, *dslab = NULL, *dmap[NMAP + 1];  /* double runs only */
    double      *dtimes = NULL;
    double      *sx = NULL, *sy = NULL, *rr = NULL, *msig = NULL, *tm = NULL, *dsrc = NULL;
    double      *tg = NULL, *tp = NULL, *accp = NULL, *accg = NULL, *fs = NULL, *fpsi = NULL;
    double     **fx = NULL;
    unsigned char *secp = NULL;
    int         *cnsrc = NULL, *clast = NULL;
    int         *ord = NULL, *incone = NULL, *fcell = NULL, *nnf = NULL, **nbf = NULL;
    int         *nns = NULL, **nbs = NULL;
    ftan_src    *src = NULL;
    ftan_work  **wk = NULL;
    double     **sc = NULL;
    ftan_cpx   **stk = NULL;
    gb_axis      ax1, axx, axy, axf, axc;
    double       f_lo, f_hi, df, vmin, vmax, bw, amin, smin, nwl, phi0;
    double       mutev, muter0, mutesmax, stackr, stackwl, radius, tres, cov, vwin, cone;
    double       ox, oy, dx, dy, xsrc = 0.0, ysrc = 0.0, az = 0.0, sgn, cone_cos, t0;
    double       xmin, xmax, ymin, ymax;
    int          nf, side, after, srcmode, t0mute, pad, nfit, nmin, msub, moff, one, nx, ny;
    int          nd, nt, nrec = 0, nblk = 1, ib, it0, npos, nwork, nfft, nsrc = 0, nout = 0;
    int          nrp = 0, m, q, nthr = 1, mode, done = 0, vdbl, dbl = 0, oneax, tsign;
    char         bname[64];
    size_t       ncell, nmap, slabn, c;
    long long    npick = 0, nstk = 0, nbad = 0;
    int          rc = 0;

    for (q = 0; q < NSIDE; q++) { opath[q] = NULL; side_f[q] = NULL; }
    for (q = 0; q <= NMAP; q++) { map[q] = NULL; dmap[q] = NULL; }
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
    {
        static const char *const need[] = { "recs", "fmin", "fmax", "vmin", "vmax", "nx", "ny",
                                            "ref" };

        for (q = 0; q < 8; q++) {
            if (!gbcli_has(&a, need[q])) {
                fprintf(stderr, PROG ": %s= must be given\n", need[q]);
                rc = 1;
                goto done;
            }
        }
    }
    f_lo     = gbcli_float(&a, "fmin", 0.0);
    f_hi     = gbcli_float(&a, "fmax", 0.0);
    nf       = gbcli_int  (&a, "nf", 30);
    vmin     = gbcli_float(&a, "vmin", 0.0);
    vmax     = gbcli_float(&a, "vmax", 0.0);
    bw       = gbcli_float(&a, "bw", 0.2);
    amin     = gbcli_float(&a, "amin", 0.3);
    smin     = gbcli_float(&a, "smin", 3.0);
    nwl      = gbcli_float(&a, "nwl", 1.0);
    phi0     = gbcli_float(&a, "phi0", 0.125);
    pad      = gbcli_int  (&a, "pad", 0);
    t0mute   = gbcli_int  (&a, "t0mute", 2);
    mutev    = gbcli_float(&a, "mutev", 0.0);
    muter0   = gbcli_float(&a, "muter0", 300.0);
    mutesmax = gbcli_float(&a, "mutesmax", 0.5);
    stackr   = gbcli_float(&a, "stackr", 800.0);
    stackwl  = gbcli_float(&a, "stackwl", 1.0);
    radius   = gbcli_float(&a, "radius", 800.0);
    nfit     = gbcli_int  (&a, "nfit", 6);
    tres     = gbcli_float(&a, "tres", 0.25);
    nmin     = gbcli_int  (&a, "nmin", 10);
    cov      = gbcli_float(&a, "cov", 0.5);
    msub     = gbcli_int  (&a, "msub", 1);
    moff     = gbcli_int  (&a, "moff", 0);
    one      = gbcli_int  (&a, "master", -1);
    vwin     = gbcli_float(&a, "vwin", 0.0);
    cone     = gbcli_float(&a, "cone", 0.0);
    sgn      = gbcli_float(&a, "sign", 1.0);
    nx       = gbcli_int  (&a, "nx", 0);
    ny       = gbcli_int  (&a, "ny", 0);
    sides    = gbcli_str  (&a, "side", "auto");
    modes    = gbcli_str  (&a, "srcmode", "virtual");
    if      (strcmp(sides, "auto") == 0) side = 0;
    else if (strcmp(sides, "sym")  == 0) side = 1;
    else if (strcmp(sides, "pos")  == 0) side = 2;
    else if (strcmp(sides, "neg")  == 0) side = 3;
    else {
        fprintf(stderr, PROG ": side=%s is not auto, sym, pos or neg\n", sides);
        rc = 1;
        goto done;
    }
    noises   = gbcli_str  (&a, "noise", "both");
    if      (strcmp(noises, "both")  == 0) after = 0;
    else if (strcmp(noises, "after") == 0) after = 1;
    else {
        fprintf(stderr, PROG ": noise=%s is not both or after\n", noises);
        rc = 1;
        goto done;
    }
    if      (strcmp(modes, "virtual") == 0) srcmode = 0;
    else if (strcmp(modes, "point")   == 0) srcmode = 1;
    else if (strcmp(modes, "plane")   == 0) srcmode = 2;
    else {
        fprintf(stderr, PROG ": srcmode=%s is not virtual, point or plane\n", modes);
        rc = 1;
        goto done;
    }
    if (!(f_lo > 0.0) || !(f_hi >= f_lo) || !isfinite(f_hi) || nf < 1 ||
        (nf > 1 && !(f_hi > f_lo))) {
        rc = fail_msg("need 0 < fmin <= fmax and nf >= 1, with fmin < fmax when nf > 1");
        goto done;
    }
    if (!(vmin > 0.0) || !(vmax > vmin) || !isfinite(vmax)) {
        rc = fail_msg("need 0 < vmin < vmax: vmin= is the slow edge of the window");
        goto done;
    }
    if (!(bw > 0.0) || !(stackwl > 0.0) || !(radius > 0.0) || !(tres > 0.0) ||
        !isfinite(bw) || !isfinite(stackwl) || !isfinite(radius) || !isfinite(tres)) {
        rc = fail_msg("bw=, stackwl=, radius= and tres= must be positive");
        goto done;
    }
    if (!(amin >= 0.0) || !(smin >= 0.0) || !(nwl >= 0.0) || !(mutev >= 0.0) ||
        !(mutesmax >= 0.0) || !(stackr >= 0.0) || t0mute < 0 || pad < 0 ||
        !isfinite(smin) || !isfinite(nwl) || !isfinite(mutev) || !isfinite(mutesmax) ||
        !isfinite(stackr) || !isfinite(phi0) || !isfinite(muter0)) {
        rc = fail_msg("amin=, smin=, nwl=, mutev=, mutesmax=, stackr=, t0mute= and pad= must "
                      "not be negative, and phi0= and muter0= finite");
        goto done;
    }
    if (pad > (1 << 26)) { rc = fail_msg("pad= is too long"); goto done; }
    if (nfit < 3 || nmin < 1 || !(cov >= 0.0 && cov <= 1.0)) {
        rc = fail_msg("need nfit >= 3 (a plane needs three stations), nmin >= 1 and "
                      "0 <= cov <= 1");
        goto done;
    }
    if (msub < 1 || moff < 0 || moff >= msub) {
        rc = fail_msg("need msub >= 1 and 0 <= moff < msub");
        goto done;
    }
    if (!(sgn == 1.0 || sgn == -1.0)) { rc = fail_msg("sign= is 1 or -1"); goto done; }
    if (!(vwin >= 0.0 && vwin < 1.0)) { rc = fail_msg("need 0 <= vwin < 1"); goto done; }
    if (!(cone >= 0.0 && cone < 90.0)) {
        rc = fail_msg("cone= is a half-angle from 0 (off) to below 90 degrees");
        goto done;
    }
    if (vwin > 0.0 && srcmode != 0) {
        rc = fail_msg("vwin= needs srcmode=virtual: the window is about the reference's lags");
        goto done;
    }
    if (srcmode == 2 && cone > 0.0) {
        rc = fail_msg("cone= has no axis under srcmode=plane");
        goto done;
    }
    if (srcmode == 1 || cone > 0.0) {
        if (!gbcli_has(&a, "xsrc") || !gbcli_has(&a, "ysrc")) {
            rc = fail_msg(srcmode == 1 ? "srcmode=point needs xsrc= and ysrc="
                                       : "cone= needs xsrc= and ysrc= for its axis");
            goto done;
        }
        xsrc = gbcli_float(&a, "xsrc", 0.0);
        ysrc = gbcli_float(&a, "ysrc", 0.0);
        if (!isfinite(xsrc) || !isfinite(ysrc)) { rc = fail_msg("xsrc=, ysrc= must be finite"); goto done; }
    }
    if (srcmode == 2) {
        if (!gbcli_has(&a, "az")) { rc = fail_msg("srcmode=plane needs az="); goto done; }
        az = gbcli_float(&a, "az", 0.0);
        if (!isfinite(az)) { rc = fail_msg("az= must be finite"); goto done; }
    }
    cone_cos = cos(cone * FTAN_PI / 180.0);
    if (nx < 1 || ny < 1) { rc = fail_msg("need nx >= 1 and ny >= 1"); goto done; }
    for (q = 0; q < NSIDE; q++) {
        if (gbcli_output_named(&a, okey[q], &opath[q], &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    if (opath[O_TIMES] != NULL && !gbcli_has(&a, "master")) {
        rc = fail_msg("timesout= needs master=: it holds one source's arrival times");
        goto done;
    }

    /* ---- the volume: lag, receiver, master, blocks ---- */
    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("eikonal", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    vdbl = gb_real_kind(in) == GB_REAL_DOUBLE;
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
    if (!(ax1.d > 0.0) || !(ax1.o < 0.0)) {
        rc = fail_msg("axis 1 must be lag with o1 < 0 and d1 > 0, as xcorr domain=time writes");
        goto done;
    }
    /* a zero lag past the axis is refused while it is a double: lround
     * of one past long, or of nan, is unspecified (C11 7.12.9.7) */
    it0 = -ax1.o / ax1.d < (double)nt ? (int)lround(-ax1.o / ax1.d) : nt;
    if (it0 <= 0 || it0 >= nt - 1) { rc = fail_msg("the zero lag lies outside axis 1"); goto done; }
    npos = nt - it0;
    if (!(f_hi < 0.5 / ax1.d)) {
        fprintf(stderr, PROG ": fmax=%g is not below the Nyquist frequency %g Hz\n", f_hi,
                0.5 / ax1.d);
        rc = 1;
        goto done;
    }
    if (nt > (1 << 26)) { rc = fail_msg("the lag axis is too long"); goto done; }
    /* a master= that is given names one station; only its absence means
     * every source (issue #678) */
    if (gbcli_has(&a, "master") && (one < 0 || one >= nrec)) {
        fprintf(stderr, PROG ": master=%d is outside the %d stations: master= takes one source "
                "by its 0-based station index, 0 to %d (axis 3 of the volume); leave it out to "
                "run every source (the manual, master=)\n", one, nrec, nrec - 1);
        rc = 1;
        goto done;
    }
    (void)gb_get_string(in, "xcorr_blocks", &names);
    blk = gbcli_str(&a, "block", NULL);
    ib  = block_index(gbcli_input(&a, 0) ? gbcli_input(&a, 0) : "stdin", names, blk, nblk,
                      nd >= 4 ? gb_axis_get(in, 4).n : 1, bname, sizeof bname);
    if (ib < 0) { rc = 1; goto done; }
    tsign = transverse_sign(in, gbcli_input(&a, 0) ? gbcli_input(&a, 0) : "stdin", bname);

    /* ---- the stations, the reference curve and the grid ---- */
    rf = gb_open_read(gbcli_str(&a, "recs", NULL), &e);
    if (rf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_axis_get(rf, 1).n != 2 || gb_size(rf) != 2 * (int64_t)nrec) {
        fprintf(stderr, PROG ": recs= must hold n1 = 2 and n2 = %d stations\n", nrec);
        rc = 1;
        goto done;
    }
    /* recs= and ref= are held in their own type; the outputs are double
     * when the volume, recs= or ref= is */
    if (gb_real_kind(rf) == GB_REAL_DOUBLE) dxy = malloc(2 * (size_t)nrec * sizeof *dxy);
    else                                    xy  = malloc(2 * (size_t)nrec * sizeof *xy);
    sx = malloc((size_t)nrec * sizeof *sx);
    sy = malloc((size_t)nrec * sizeof *sy);
    if ((xy == NULL && dxy == NULL) || sx == NULL || sy == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if (read_all(rf, xy, dxy, 2 * (size_t)nrec, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    for (m = 0; m < nrec; m++) {
        sx[m] = grid_at(xy, dxy, 2 * (size_t)m);
        sy[m] = grid_at(xy, dxy, 2 * (size_t)m + 1);
        if (!isfinite(sx[m]) || !isfinite(sy[m])) {
            fprintf(stderr, PROG ": station %d of recs= is not finite\n", m);
            rc = 1;
            goto done;
        }
    }
    cf = gb_open_read(gbcli_str(&a, "ref", NULL), &e);
    if (cf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    /* pairs, or one axis in Hz, the curve pickpanel writes, read as the
     * pairs of its bins (issue #358). one axis with another unit or
     * none cannot be told from pairs written in a row, and is refused
     * with what to add (issue #271) */
    axc   = gb_axis_get(cf, 1);
    oneax = gb_size(cf) == (int64_t)axc.n;
    if (oneax && (axc.unit == NULL || strcmp(axc.unit, "Hz") != 0)) {
        const int has = axc.unit != NULL && axc.unit[0] != '\0';

        fprintf(stderr, PROG ": " REF_LAYOUT "; ref=%s has one axis of %d values and %s%s, so "
                "give it unit1=Hz with put if o1 and d1 place its bins in Hz\n",
                gbcli_str(&a, "ref", NULL), axc.n, has ? "unit1=" : "no unit1",
                has ? axc.unit : "");
        rc = 1;
        goto done;
    }
    nrp = oneax ? axc.n : (int)(gb_size(cf) / 2);
    if ((!oneax && axc.n != 2) || nrp < 2) { rc = fail_msg(REF_LAYOUT); goto done; }
    if (gb_real_kind(cf) == GB_REAL_DOUBLE) dcrv = malloc(2 * (size_t)nrp * sizeof *dcrv);
    else                                    crv  = malloc(2 * (size_t)nrp * sizeof *crv);
    if (crv == NULL && dcrv == NULL) { rc = fail_msg("out of memory"); goto done; }
    if (oneax) {
        const int nbin = nrp;

        if (read_all(cf, crv ? crv + nbin : NULL, dcrv ? dcrv + nbin : NULL, (size_t)nbin,
                     &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
        nrp = curve_pairs(crv, dcrv, nbin, axc.o, axc.d);
        if (nrp < 2) {
            fprintf(stderr, PROG ": ref=%s holds %d of its %d frequency bins on the curve, the "
                    "rest zero, where a reference needs two\n", gbcli_str(&a, "ref", NULL),
                    nrp, nbin);
            rc = 1;
            goto done;
        }
        if (nrp < nbin)
            fprintf(stderr, PROG ": ref=%s: %d of its %d frequency bins are zero, outside the "
                    "curve, and left out\n", gbcli_str(&a, "ref", NULL), nbin - nrp, nbin);
    } else if (read_all(cf, crv, dcrv, 2 * (size_t)nrp, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    dbl = vdbl || dxy != NULL || dcrv != NULL;
    /* a point, or a bin of a curve, that is not finite is left out and
     * counted, as a bin of zero is and as pickdisp does (part of issue
     * #358); what is left is held as before */
    {
        const int nall = oneax ? axc.n : nrp, nfin = finite_pairs(crv, dcrv, nrp);
        int       held = nfin >= 2;

        if (nfin < nrp)
            fprintf(stderr, PROG ": ref=%s: %d of its %d %s are not finite and left out\n",
                    gbcli_str(&a, "ref", NULL), nrp - nfin, nall,
                    oneax ? "frequency bins" : "points");
        nrp = nfin;
        for (q = 0; q < nrp && held; q++) {
            const size_t j  = 2 * (size_t)q;
            const double fq = grid_at(crv, dcrv, j), vq = grid_at(crv, dcrv, j + 1);

            held = vq > 0.0 && (q == 0 || fq > grid_at(crv, dcrv, j - 2));
        }
        if (!held) {
            rc = fail_msg("ref= needs increasing frequencies and positive velocities");
            goto done;
        }
    }
    xmin = xmax = sx[0];
    ymin = ymax = sy[0];
    for (m = 1; m < nrec; m++) {
        xmin = min_d(xmin, sx[m]); xmax = sx[m] > xmax ? sx[m] : xmax;
        ymin = min_d(ymin, sy[m]); ymax = sy[m] > ymax ? sy[m] : ymax;
    }
    /* the default grid is the stations' box with a one-cell margin on
     * each side, three cells at least: one or two on an axis whose d
     * and o are both left to it would leave stations outside, so they
     * are asked for (issue #156). */
    for (q = 0; q < 2; q++) {
        const int n = q == 0 ? nx : ny;

        if (n < 3 && !gbcli_has(&a, q == 0 ? "dx" : "dy") &&
            !gbcli_has(&a, q == 0 ? "ox" : "oy")) {
            fprintf(stderr, PROG ": n%c=%d is too few cells for the default grid, the "
                    "stations' box with a one-cell margin on each side; give d%c= and o%c=\n",
                    "xy"[q], n, "xy"[q], "xy"[q]);
            rc = 1;
            goto done;
        }
    }
    dx = gbcli_has(&a, "dx") ? gbcli_float(&a, "dx", 0.0) : (xmax - xmin) / (nx > 2 ? nx - 2 : 1);
    dy = gbcli_has(&a, "dy") ? gbcli_float(&a, "dy", 0.0) : (ymax - ymin) / (ny > 2 ? ny - 2 : 1);
    if (!(dx > 0.0) || !(dy > 0.0) || !isfinite(dx) || !isfinite(dy)) {
        rc = fail_msg("dx= and dy= must be positive (a one-cell grid, or stations on a line, "
                      "needs them given)");
        goto done;
    }
    ox = gbcli_has(&a, "ox") ? gbcli_float(&a, "ox", 0.0) : xmin - dx;
    oy = gbcli_has(&a, "oy") ? gbcli_float(&a, "oy", 0.0) : ymin - dy;
    if (!isfinite(ox) || !isfinite(oy)) { rc = fail_msg("ox=, oy= must be finite"); goto done; }
    for (m = 0; m < nrec; m++) {
        double ix = floor((sx[m] - ox) / dx), iy = floor((sy[m] - oy) / dy);

        if (ix < 0 || ix >= nx || iy < 0 || iy >= ny) nout++;
    }
    ncell = (size_t)nx * (size_t)ny;
    nmap  = ncell * (size_t)nf;
    if (nmap > ((size_t)1 << 30) / NACC) { rc = fail_msg("the grid is too large"); goto done; }

    /* ---- work space ---- */
    nwork = srcmode ? nt : npos;
    nfft  = ftan_next_pow2(pad > 0 ? pad : 4 * nt);
    if (nfft < nwork) {
        fprintf(stderr, PROG ": pad=%d is shorter than the %d lags in use\n", pad, nwork);
        rc = 1;
        goto done;
    }
    df    = nf > 1 ? (f_hi - f_lo) / (nf - 1) : 0.0;
    slabn = (size_t)nrec * (size_t)nt;
    if (vdbl) dslab = malloc(slabn * sizeof *dslab);
    else      slab  = malloc(slabn * sizeof *slab);
    rr    = malloc((size_t)nrec * sizeof *rr);
    msig  = malloc((size_t)nrec * sizeof *msig);
    tm    = malloc((size_t)nrec * sizeof *tm);
    dsrc  = malloc((size_t)nrec * sizeof *dsrc);
    ord   = malloc((size_t)nrec * sizeof *ord);
    incone = malloc((size_t)nrec * sizeof *incone);
    fs    = malloc((size_t)nrec * sizeof *fs);
    fpsi  = malloc((size_t)nrec * sizeof *fpsi);
    fcell = malloc((size_t)nrec * sizeof *fcell);
    tg    = malloc((size_t)nf * (size_t)nrec * sizeof *tg);
    tp    = malloc((size_t)nf * (size_t)nrec * sizeof *tp);
    accp  = calloc(nmap * NACC, sizeof *accp);
    accg  = calloc(nmap * NACC, sizeof *accg);
    secp  = calloc(nmap, sizeof *secp);
    /* per cell, phase then group: the sources that reached it, and the last one */
    cnsrc = calloc(2 * nmap, sizeof *cnsrc);
    clast = malloc(2 * nmap * sizeof *clast);
    src   = ftan_src_alloc(nrec, nwork, nfft);
    if ((slab == NULL && dslab == NULL) || rr == NULL || msig == NULL || tm == NULL || dsrc == NULL ||
        ord == NULL || incone == NULL || fs == NULL || fpsi == NULL || fcell == NULL ||
        tg == NULL || tp == NULL || accp == NULL || accg == NULL || secp == NULL ||
        cnsrc == NULL || clast == NULL ||
        src == NULL) {
        rc = fail_msg("out of memory: one source's spectra and the map's sums do not fit");
        goto done;
    }
    for (c = 0; c < 2 * nmap; c++) clast[c] = -1;
    src->full = srcmode ? 1 : 0;
    if (opath[O_TIMES] != NULL) {
        if (dbl) dtimes = calloc(4 * (size_t)nf * (size_t)nrec, sizeof *dtimes);
        else     times  = calloc(4 * (size_t)nf * (size_t)nrec, sizeof *times);
        if (times == NULL && dtimes == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    if (ftan_neighbours(sx, sy, nrec, radius, &nnf, &nbf) != 0 ||
        (stackr > 0.0 && ftan_neighbours(sx, sy, nrec, stackr, &nns, &nbs) != 0)) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (m = 0; m < nrec; m++) {
        if      (srcmode == 1) dsrc[m] = hypot(sx[m] - xsrc, sy[m] - ysrc);
        else if (srcmode == 2) dsrc[m] = sx[m] * cos(az * FTAN_PI / 180.0) +
                                         sy[m] * sin(az * FTAN_PI / 180.0);
        else                   dsrc[m] = 0.0;
    }
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    wk  = calloc((size_t)nthr, sizeof *wk);
    sc  = calloc((size_t)nthr, sizeof *sc);
    stk = calloc((size_t)nthr, sizeof *stk);
    fx  = calloc((size_t)nthr, sizeof *fx);
    if (wk == NULL || sc == NULL || stk == NULL || fx == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (q = 0; q < nthr; q++) {
        wk[q]  = ftan_work_alloc(nfft);
        sc[q]  = malloc(3 * (size_t)nwork * sizeof *sc[q]);
        stk[q] = malloc((size_t)nwork * sizeof *stk[q]);
        fx[q]  = malloc(3 * (size_t)nrec * sizeof *fx[q]);
        if (wk[q] == NULL || sc[q] == NULL || stk[q] == NULL || fx[q] == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
    }
    for (m = 0; m < nrec; m++) {
        if (one >= 0 ? m == one : (m % msub) == moff) nsrc++;
    }

    /* ---- the outputs open before the work, so a bad name costs nothing ---- */
    axx.n = nx; axx.o = ox + 0.5 * dx; axx.d = dx; axx.label = "x"; axx.unit = "m";
    axy.n = ny; axy.o = oy + 0.5 * dy; axy.d = dy; axy.label = "y"; axy.unit = "m";
    axf.n = nf; axf.o = f_lo; axf.d = nf > 1 ? df : 1.0; axf.label = "Frequency"; axf.unit = "Hz";
    out = open_out(&a, NULL, axx, axy, axf, dbl, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    for (q = 0; q < NSIDE; q++) {
        if (opath[q] == NULL) continue;
        if (q == O_TIMES) {
            gb_axis a1, a3;

            a1.n = nrec; a1.o = 0.0; a1.d = 1.0; a1.label = "Station"; a1.unit = NULL;
            a3.n = 4;    a3.o = 0.0; a3.d = 1.0; a3.label = NULL;      a3.unit = NULL;
            side_f[q] = open_out(&a, opath[q], a1, axf, a3, dbl, &e);
        } else {
            side_f[q] = open_out(&a, opath[q], axx, axy, axf, dbl && q != O_HITS, &e);
        }
        if (side_f[q] == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    }
    if (a.verbose)
        fprintf(stderr, PROG ": %d sources of %d stations, %d bands from %g to %g Hz, grid %d "
                "by %d of %g by %g m, srcmode=%s, noise=%s, nfft %d, %d thread(s)\n", nsrc,
                nrec, nf, f_lo, f_hi, nx, ny, dx, dy, modes, noises, nfft, nthr);
    if (nout > 0)
        fprintf(stderr, PROG ": %d station(s) lie outside the grid and add to no cell\n", nout);

    /* ---- the sources, one slab at a time ---- */
    if (skip_slabs(in, ib * nrec, slab, dslab, slabn, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    mode = a.verbose ? 1 : (isatty(2) ? 2 : 0);
    t0   = now_s();
    progress(mode, 0, nsrc, t0);
    for (m = 0; m < nrec; m++) {
        double ux = 1.0, uy = 0.0;
        int    r, k;

        if (read_all(in, slab, dslab, slabn, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (one >= 0 ? m != one : (m % msub) != moff) continue;
        if (tsign < 0) negate(slab, dslab, slabn);
        for (c = 0; c < (size_t)nf * (size_t)nrec; c++) tg[c] = tp[c] = NONE;
        for (r = 0; r < nrec; r++) rr[r] = (r == m) ? 0.0 : hypot(sx[r] - sx[m], sy[r] - sy[m]);
        if (srcmode == 1 || (srcmode == 0 && cone > 0.0)) {
            double dm0 = hypot(xsrc - sx[m], ysrc - sy[m]) + 1e-9;

            ux = (xsrc - sx[m]) / dm0;
            uy = (ysrc - sy[m]) / dm0;
        }
        for (r = 0; r < nrec; r++) {
            double cs = (r == m) ? 0.0 : ((sx[r] - sx[m]) * ux + (sy[r] - sy[m]) * uy) /
                                         (rr[r] + 1e-9);
            double sg = mutev > 0.0 ? (rr[r] - muter0) / mutev : 0.0;

            incone[r] = cone <= 0.0 || fabs(cs) >= cone_cos;
            if (sg > mutesmax) sg = mutesmax;
            msig[r] = sg > 0.0 ? sg / ax1.d : 0.0;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 4) reduction(+:nbad)
#endif
        for (r = 0; r < nrec; r++) {
            int     th = 0;
            double *s;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            s = sc[th];
            if (ftan_src_spectrum_x(src, wk[th], vdbl ? NULL : slab + (size_t)r * (size_t)nt,
                                    vdbl ? dslab + (size_t)r * (size_t)nt : NULL, nt, it0,
                                    t0mute, msig[r], r, m, s, s + nwork, s + 2 * nwork) == 2)
                nbad++;
        }

        /* the arrival times at every station, on the receiver-side stack */
        for (k = 0; k < nf; k++) {
            double    fk  = f_lo + k * df;
            double    cr  = ref_at(crv, dcrv, nrp, fk), lam = cr / fk;
            double    rad = stackr > 0.0 ? min_d(stackr, stackwl * lam) : 0.0;
            double    rnb = srcmode ? 0.0 : 0.5 * nwl * lam;
            double   *tgk = tg + (size_t)k * (size_t)nrec, *tpk = tp + (size_t)k * (size_t)nrec;
            long long lp  = 0, ls = 0;

            for (r = 0; r < nrec; r++)
                tm[r] = srcmode ? sgn * (dsrc[m] - dsrc[r]) / cr : rr[r] / cr;
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 4)
#endif
            for (r = 0; r < nrec; r++) {
                int th = 0;

#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                ftan_src_band(src, wk[th], r, ax1.d, fk, bw, rr[r], vmin, vmax, side, amin);
                if (cone > 0.0 && !incone[r]) src->use[r] = -1;
            }
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 4) reduction(+:lp, ls)
#endif
            for (r = 0; r < nrec; r++) {
                int       th = 0, cnt;
                double    rv = rr[r];
                ftan_meas mm;

                if (r == m || rv < 1.0 || src->use[r] < 0) continue;
                if (!srcmode && rv * fk / cr < nwl) continue;
                if (srcmode && fabs(tm[r]) * fk < 0.5) continue;
#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                if (rad > 0.0)
                    cnt = ftan_src_stack(src, r, nbs[r], nns[r], rr, sx, sy, rad, rnb, tm, fk,
                                         ax1.d, stk[th]);
                else
                    cnt = ftan_src_stack(src, r, NULL, 0, rr, sx, sy, 0.0, 0.0, tm, fk, ax1.d,
                                         stk[th]);
                if (cnt < 1) continue;
                if (srcmode) {
                    /* about the model lag on the two-sided trace, inside |lag| <= r/vmin */
                    double half = 0.5 * fabs(tm[r]) + 2.0 / fk, tmax = rv / vmin + 1.0 / fk;
                    double lo = tm[r] - half, hi = tm[r] + half;

                    if (lo < -tmax) lo = -tmax;
                    if (hi >  tmax) hi =  tmax;
                    mm = ftan_measure_win(stk[th], nt, ax1.d,
                                          it0 + ftan_index(floor(lo / ax1.d), -it0, nt - it0),
                                          it0 + ftan_index(ceil(hi / ax1.d), -it0, nt - it0),
                                          fk, smin, phi0, tm[r] + it0 * ax1.d, after);
                    if (mm.tg < 0.0) continue;
                    mm.tg -= it0 * ax1.d;
                    mm.tp -= it0 * ax1.d;
                } else {
                    double tref = rv / cr;

                    if (vwin > 0.0) {
                        /* the lags of the reference widened by vwin, at least a period */
                        double wlo = rv / (cr * (1.0 + vwin)), whi = rv / (cr * (1.0 - vwin));
                        int    tlo, thi;

                        if (whi - wlo < 1.0 / fk) {
                            double wc = 0.5 * (wlo + whi);

                            wlo = wc - 0.5 / fk;
                            whi = wc + 0.5 / fk;
                        }
                        tlo = ftan_index(floor(wlo / ax1.d), 1, npos);
                        thi = ftan_index(ceil(whi / ax1.d), 0, npos - 2);
                        if (thi <= tlo + 1) continue;
                        mm = ftan_measure_win(stk[th], npos, ax1.d, tlo, thi, fk, smin, phi0,
                                              tref, after);
                        if (mm.tg < 0.0 || mm.tp <= 0.0) continue;
                    } else {
                        mm = ftan_measure(stk[th], npos, ax1.d, rv, fk, vmin, vmax, smin, phi0,
                                          tref, after);
                        if (mm.tg < 0.0) continue;
                    }
                }
                tgk[r] = mm.tg;
                tpk[r] = mm.tp;
                lp++;
                ls += cnt;
            }
            npick += lp;
            nstk  += ls;
        }
        if (times != NULL || dtimes != NULL) {
            for (c = 0; c < (size_t)nf * (size_t)nrec; c++) {
                grid_put(times, dtimes, c, tg[c] > NONE ? tg[c] : 0.0);
                grid_put(times, dtimes, (size_t)nf * (size_t)nrec + c, tp[c] > NONE ? tp[c] : 0.0);
            }
        }

        /* the stations in order of distance from the source, ties by index */
        for (r = 0; r < nrec; r++) {
            int v = r, b = r - 1;

            while (b >= 0 && rr[ord[b]] > rr[v]) { ord[b + 1] = ord[b]; b--; }
            ord[b + 1] = v;
        }

        /* per band: continuity, gradients, sums */
        for (k = 0; k < nf; k++) {
            double  fk  = f_lo + k * df;
            double  cr  = ref_at(crv, dcrv, nrp, fk), sref = 1.0 / cr;
            double *tgk = tg + (size_t)k * (size_t)nrec, *tpk = tp + (size_t)k * (size_t)nrec;
            int     which, io;

            /* continuity outward from the source on the reduced time tp - model */
            for (r = 0; r < nrec; r++)
                tm[r] = srcmode ? sgn * (dsrc[m] - dsrc[r]) / cr : rr[r] * sref;
            for (io = 0; io < nrec; io++) {
                int    i = ord[io], cnt = 0, j;
                double sum = 0.0;

                if (tpk[i] <= NONE) continue;
                for (j = 0; j < nnf[i]; j++) {
                    int b = nbf[i][j];

                    if (tpk[b] > NONE && rr[b] < rr[i]) { sum += tpk[b] - tm[b]; cnt++; }
                }
                if (cnt >= 2)
                    tpk[i] += floor((sum / cnt + tm[i] - tpk[i]) * fk + 0.5) / fk;
            }
            if (times != NULL || dtimes != NULL)
                for (r = 0; r < nrec; r++)
                    grid_put(times, dtimes, (2 * (size_t)nf + (size_t)k) * (size_t)nrec + (size_t)r,
                             tpk[r] > NONE ? tpk[r] : 0.0);

            /* the gradient at every station, phase then group; the sums in station order */
            for (which = 0; which < 2; which++) {
                double *tt  = which ? tgk : tpk;
                double *acc = which ? accg : accp;
                double  tol = which ? 2.0 * tres : tres;

#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 8)
#endif
                for (r = 0; r < nrec; r++) {
                    int     th = 0, n = 0, j, ix, iy;
                    double *px, *py, *pt, gx = 0.0, gy = 0.0, res, s, cx, cy;

                    fcell[r] = -1;
                    if (tt[r] <= NONE || r == m) continue;
#ifdef _OPENMP
                    th = omp_get_thread_num();
#endif
                    px = fx[th]; py = px + nrec; pt = py + nrec;
                    px[n] = sx[r]; py[n] = sy[r]; pt[n] = tt[r]; n++;
                    for (j = 0; j < nnf[r]; j++) {
                        int b = nbf[r][j];

                        if (tt[b] <= NONE || b == m) continue;
                        px[n] = sx[b]; py[n] = sy[b]; pt[n] = tt[b]; n++;
                    }
                    if (n < nfit) continue;
                    res = (cone > 0.0) ? line_fit(px, py, pt, n, ux, uy, &gx, &gy)
                                       : plane_fit(px, py, pt, n, &gx, &gy);
                    if (res < 0.0 || res > tol) continue;
                    s = hypot(gx, gy);
                    if (s < 1.0 / vmax || s > 1.0 / vmin) continue;
                    /* the cell is found while a double, as the count of
                     * stations outside the grid finds it: a fine dx= puts
                     * a far station past int */
                    cx = floor((sx[r] - ox) / dx);
                    cy = floor((sy[r] - oy) / dy);
                    fs[r]   = s;
                    fpsi[r] = atan2(gy, gx);
                    if (!(cx >= 0.0 && cx < nx && cy >= 0.0 && cy < ny)) {
                        fcell[r] = -2;
                        continue;
                    }
                    ix = (int)cx;
                    iy = (int)cy;
                    fcell[r] = (int)(((size_t)k * (size_t)ny + (size_t)iy) * (size_t)nx +
                                     (size_t)ix);
                }
                for (r = 0; r < nrec; r++) {
                    double *A, c2, s2, s = fs[r], psi = fpsi[r];

                    if (fcell[r] == -1) continue;
                    if ((times != NULL || dtimes != NULL) && !which)
                        grid_put(times, dtimes,
                                 (3 * (size_t)nf + (size_t)k) * (size_t)nrec + (size_t)r, 1.0 / s);
                    if (fcell[r] < 0) continue;
                    A  = acc + (size_t)fcell[r] * NACC;
                    if (clast[(size_t)which * nmap + (size_t)fcell[r]] != m) {
                        clast[(size_t)which * nmap + (size_t)fcell[r]] = m;
                        cnsrc[(size_t)which * nmap + (size_t)fcell[r]]++;
                    }
                    c2 = cos(2.0 * psi);
                    s2 = sin(2.0 * psi);
                    A[0] += 1.0;    A[1] += c2;     A[2] += s2;     A[3] += s;
                    A[4] += s * c2; A[5] += s * s2; A[6] += c2 * c2; A[7] += s2 * s2;
                    A[8] += c2 * s2; A[9] += s * s;
                    if (!which) {
                        int sec = (int)floor((psi + FTAN_PI) / (2.0 * FTAN_PI) * 8.0);

                        if (sec < 0) sec = 0;
                        if (sec > 7) sec = 7;
                        secp[fcell[r]] = (unsigned char)(secp[fcell[r]] | (1u << sec));
                    }
                }
            }
        }
        progress(mode, ++done, nsrc, t0);
    }

    /* ---- per cell and band: the mean, the scatter and the 2-psi fit ---- */
    /* a double run holds its maps as double, the hits, a count, as float */
    for (q = 0; q <= NMAP; q++) {
        if (dbl && q != O_HITS) dmap[q] = calloc(nmap, sizeof *dmap[q]);
        else                    map[q]  = calloc(nmap, sizeof *map[q]);
        if (map[q] == NULL && dmap[q] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    {
        /* map[NMAP] is the phase velocity, the primary output */
        float  *vel[2]   = { map[NMAP], map[O_GROUP] };
        float  *scat[2]  = { map[O_SCAT], map[O_GSCAT] };
        float  *anis[2]  = { map[O_ANIS], map[O_GANIS] };
        float  *fast[2]  = { map[O_FAST], map[O_GFAST] };
        double *dvel[2]  = { dmap[NMAP], dmap[O_GROUP] };
        double *dscat[2] = { dmap[O_SCAT], dmap[O_GSCAT] };
        double *danis[2] = { dmap[O_ANIS], dmap[O_GANIS] };
        double *dfast[2] = { dmap[O_FAST], dmap[O_GFAST] };
        int     which, nsec_min = (int)ceil(cov * 8.0);

        for (which = 0; which < 2; which++) {
            double *acc = which ? accg : accp;

            for (c = 0; c < nmap; c++) {
                double *A = acc + c * NACC, n = A[0], s0, var, coef[3], amp;
                int     nsec = 0, b, fit = 0, ns = cnsrc[(size_t)which * nmap + c];

                /* the hits and the gate count sources; the sums, station fits */
                if (!which) map[O_HITS][c] = (float)ns;
                if (ns < nmin) continue;
                s0      = A[3] / n;
                var     = A[9] / n - s0 * s0;
                coef[0] = s0; coef[1] = coef[2] = 0.0;
                for (b = 0; b < 8; b++) if (secp[c] & (1u << b)) nsec++;
                if (nsec >= nsec_min) {
                    double M[3][3] = { { n, A[1], A[2] }, { A[1], A[6], A[8] },
                                       { A[2], A[8], A[7] } };
                    double rhs[3]  = { A[3], A[4], A[5] }, det = det3(M);
                    int    col, i2, j2;

                    if (fabs(det) > 1e-12 * n * n * n) {
                        for (col = 0; col < 3; col++) {
                            double Mc[3][3];

                            for (i2 = 0; i2 < 3; i2++)
                                for (j2 = 0; j2 < 3; j2++)
                                    Mc[i2][j2] = (j2 == col) ? rhs[i2] : M[i2][j2];
                            coef[col] = det3(Mc) / det;
                        }
                        fit = 1;
                    }
                }
                if (coef[0] <= 0.0) continue;
                amp          = hypot(coef[1], coef[2]);
                grid_put(vel[which], dvel[which], c, 1.0 / coef[0]);
                grid_put(scat[which], dscat[which], c, sqrt(var > 0.0 ? var : 0.0) / s0);
                if (fit) {
                    grid_put(anis[which], danis[which], c, amp / coef[0]);
                    grid_put(fast[which], dfast[which], c,
                             180.0 / FTAN_PI * (0.5 * atan2(coef[2], coef[1]) + 0.5 * FTAN_PI));
                }
            }
        }
    }

    /* ---- the writes ---- */
    for (q = -1; q < NMAP; q++) {
        gb_file *f = (q < 0) ? out : side_f[q];
        int      j = (q < 0) ? NMAP : q;

        if (f == NULL) continue;
        if ((dmap[j] ? gb_write_reals(f, dmap[j], nmap, &e)
                     : gb_write_floats(f, map[j], nmap, &e)) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    if (side_f[O_TIMES] != NULL &&
        (dtimes ? gb_write_reals(side_f[O_TIMES], dtimes, 4 * (size_t)nf * (size_t)nrec, &e)
                : gb_write_floats(side_f[O_TIMES], times, 4 * (size_t)nf * (size_t)nrec, &e)) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (nbad > 0)
        fprintf(stderr, PROG ": %lld trace(s) held a sample that is not finite and were "
                "left out\n", nbad);
    {
        size_t nok = 0;

        for (c = 0; c < nmap; c++) if (grid_at(map[NMAP], dmap[NMAP], c) > 0.0) nok++;
        fprintf(stderr, PROG ": %d sources, %d bands from %g to %g Hz: %lld station picks, "
                "mean stack %.1f traces; %zu of %zu cells and bands mapped\n", nsrc, nf, f_lo,
                f_hi, npick, npick ? (double)nstk / (double)npick : 0.0, nok, nmap);
    }

done:
    if (rc != 0) {
        gb_discard(out);
        for (q = 0; q < NSIDE; q++) gb_discard(side_f[q]);
    }
    for (q = 0; q < NSIDE; q++) {
        if (gb_close(side_f[q], &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    }
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gb_close(in, &e);
    gb_close(rf, &e);
    gb_close(cf, &e);
    if (wk != NULL)  for (q = 0; q < nthr; q++) ftan_work_free(wk[q]);
    if (sc != NULL)  for (q = 0; q < nthr; q++) free(sc[q]);
    if (stk != NULL) for (q = 0; q < nthr; q++) free(stk[q]);
    if (fx != NULL)  for (q = 0; q < nthr; q++) free(fx[q]);
    free(wk);
    free(sc);
    free(stk);
    free(fx);
    if (nbf != NULL) {
        for (m = 0; m < nrec; m++) free(nbf[m]);
        free(nbf);
    }
    if (nbs != NULL) {
        for (m = 0; m < nrec; m++) free(nbs[m]);
        free(nbs);
    }
    free(nnf);
    free(nns);
    ftan_src_free(src);
    for (q = 0; q <= NMAP; q++) { free(map[q]); free(dmap[q]); }
    free(times);
    free(dtimes);
    free(xy);
    free(crv);
    free(dxy);
    free(dcrv);
    free(slab);
    free(dslab);
    free(sx);
    free(sy);
    free(rr);
    free(msig);
    free(tm);
    free(dsrc);
    free(ord);
    free(incone);
    free(fs);
    free(fpsi);
    free(fcell);
    free(tg);
    free(tp);
    free(accp);
    free(accg);
    free(secp);
    free(cnsrc);
    free(clast);
    gbcli_free(&a);
    return rc;
}
