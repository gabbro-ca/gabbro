/* the ftan tool: Group and phase velocity of every station pair by frequency-time analysis.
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
 *             Mftan_disp.c, a maintainer's program; frequency-time
 *             analysis after Dziewonski, Bloch and Landisman (1969),
 *             Bulletin of the Seismological Society of America
 *             59(1):427-444, doi:10.1785/BSSA0590010427; the
 *             far-field phase after Lin, Moschetti and Ritzwoller
 *             (2008), Geophysical Journal International
 *             173(1):281-298, doi:10.1111/j.1365-246X.2008.03720.x.
 */
/* docs/specs/ftan-eikonal-v1.md sect. 4. Per virtual source (master) the
 * two sides of every receiver's correlation are transformed once; per
 * centre frequency the gaussian band of each is formed, the side in use
 * chosen by the energy asymmetry, and every receiver's stack is picked
 * (ftan_core.h): the envelope peak for the group time, the phase at the
 * peak on the cycle nearest the reference for the phase time. A pair is
 * measured in both of its stations' gathers (sect. 9 D3): in its
 * master's, where the receiver lies above the master, the pick is held;
 * in its receiver's, where it lies below, the second pick is combined
 * with it and the pair's outputs written. The masters are read one at a
 * time, a slab of receivers by lags, so the tool holds one master's
 * spectra and not the volume; the receivers of a master run in
 * parallel, each pair is finished by one thread, and the bytes do not
 * depend on the thread count. */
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

#include "ftan_core.h"

#define PROG "ftan"

/* the outputs after the group velocity: six grids, frequency by pair,
 * then the pair table */
enum { O_PHASE, O_SNR, O_ASYM, O_ENERGY, O_MARG, O_NSTK, NGRID, O_PAIR = NGRID, NSIDE };

static const char *const okey[NSIDE] = {
    "phaseout", "snrout", "asymout", "energyout", "margout", "nstkout", "pairout"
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

/* the masters done: a line each under verbose=, one updating line when
 * stderr is a terminal, nothing otherwise (arraybeam's rule); the
 * updating line is padded, so a shorter estimate leaves no tail */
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

/* an output on two axes, opened and described, native_double when dbl;
 * path null is the primary output */
static gb_file *open_out(const gb_args *a, const char *path, gb_axis a1, gb_axis a2,
                         int dbl, gb_error *e)
{
    gb_file *f = (path == NULL) ? gbcli_open_output(a, 1, e) : gb_open_write(path, e);

    if (f == NULL) return NULL;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) != 0 ||
        (dbl && gb_format_set(f, GB_NATIVE_DOUBLE, e) != 0) ||
        gb_axis_set(f, 1, a1, e) != 0 || gb_axis_set(f, 2, a2, e) != 0) {
        gb_discard(f);
        gb_close(f, NULL);
        return NULL;
    }
    return f;
}

static double min_d(double x, double y) { return x < y ? x : y; }

/* the side code of a receiver below its master: pos and neg exchanged,
 * since the pair's trace in that gather is its trace in the other
 * reversed, so both gathers read one arrival (sect. 4 item 4) */
static int side_below(int side) { return side == 2 ? 3 : side == 3 ? 2 : side; }

int gb_tool_ftan(int argc, char **argv)
{
    gb_args      a;
    gb_error     e;
    gb_file     *in = NULL, *rf = NULL, *cf = NULL, *out = NULL, *side_f[NSIDE];
    const char  *names = NULL, *blk, *sides, *noises, *opath[NSIDE];
    float       *xy = NULL, *crv = NULL, *slab = NULL, *grp = NULL, *res[NGRID], *tab = NULL;
    double      *dslab = NULL, *dgrp = NULL, *dres[NGRID], *dtab = NULL;   /* a double input's */
    double      *dxy = NULL, *dcrv = NULL;                                  /* double recs=, ref= */
    double      *sx = NULL, *sy = NULL, *rr = NULL, *msig = NULL, *tm = NULL;
    double      *t1g = NULL, *t1p = NULL;
    int         *pidx = NULL, *pm = NULL, *pr = NULL, *nnb = NULL, **nb = NULL;
    char        *inpair = NULL;
    ftan_src    *src = NULL;
    ftan_work  **wk = NULL;
    double     **sc = NULL;
    ftan_cpx   **stk = NULL;
    gb_axis      ax1, af, ap, axc;
    double       f_lo, f_hi, df, vmin, vmax, bw, amin, smin, nwl, phi0, dmin, dmax;
    double       mutev, muter0, mutesmax, stackr, stackwl, t0;
    int          nf, side, after, t0mute, pad, nd, nt, nrec = 0, nblk = 1, ib, it0, npos, nfft;
    int          npair = 0, nrp = 0, m, q, nthr = 1, mode, dbl, pdbl = 0, oneax, tsign;
    char         bname[64];
    size_t       ng, slabn, i;
    long long    nmeas = 0, nboth = 0, nfar = 0, nstk = 0, nbad = 0;
    int          rc = 0;

    for (q = 0; q < NSIDE; q++) { opath[q] = NULL; side_f[q] = NULL; }
    for (q = 0; q < NGRID; q++) { res[q] = NULL; dres[q] = NULL; }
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
        static const char *const need[] = { "recs", "fmin", "fmax", "vmin", "vmax", "ref" };

        for (q = 0; q < 6; q++) {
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
    dmin     = gbcli_float(&a, "dmin", 0.0);
    dmax     = gbcli_float(&a, "dmax", HUGE_VAL);
    sides    = gbcli_str  (&a, "side", "auto");
    if      (strcmp(sides, "auto") == 0) side = 0;
    else if (strcmp(sides, "sym")  == 0) side = 1;
    else if (strcmp(sides, "pos")  == 0) side = 2;
    else if (strcmp(sides, "neg")  == 0) side = 3;
    else {
        fprintf(stderr, PROG ": side=%s is not auto, sym, pos or neg\n", sides);
        rc = 1;
        goto done;
    }
    noises = gbcli_str(&a, "noise", "both");
    if      (strcmp(noises, "both")  == 0) after = 0;
    else if (strcmp(noises, "after") == 0) after = 1;
    else {
        fprintf(stderr, PROG ": noise=%s is not both or after\n", noises);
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
    if (!(bw > 0.0) || !(stackwl > 0.0) || !isfinite(bw) || !isfinite(stackwl)) {
        rc = fail_msg("bw= and stackwl= must be positive");
        goto done;
    }
    if (!(amin >= 0.0) || !(smin >= 0.0) || !(nwl >= 0.0) || !(mutev >= 0.0) ||
        !(mutesmax >= 0.0) || !(stackr >= 0.0) || !(dmin >= 0.0) || t0mute < 0 || pad < 0 ||
        !isfinite(smin) || !isfinite(nwl) || !isfinite(mutev) || !isfinite(mutesmax) ||
        !isfinite(stackr)) {
        rc = fail_msg("amin=, smin=, nwl=, mutev=, mutesmax=, stackr=, dmin=, t0mute= and pad= "
                      "must not be negative");
        goto done;
    }
    if (!(dmax >= dmin) || !isfinite(phi0) || !isfinite(muter0)) {
        rc = fail_msg("need dmax >= dmin, and phi0= and muter0= finite");
        goto done;
    }
    if (pad > (1 << 26)) { rc = fail_msg("pad= is too long"); goto done; }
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
        rc = gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        goto done;
    }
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
    (void)gb_get_string(in, "xcorr_blocks", &names);
    blk = gbcli_str(&a, "block", NULL);
    ib  = block_index(gbcli_input(&a, 0) ? gbcli_input(&a, 0) : "stdin", names, blk, nblk,
                      nd >= 4 ? gb_axis_get(in, 4).n : 1, bname, sizeof bname);
    if (ib < 0) { rc = 1; goto done; }
    tsign = transverse_sign(in, gbcli_input(&a, 0) ? gbcli_input(&a, 0) : "stdin", bname);

    /* ---- the stations and the reference curve ---- */
    rf = gb_open_read(gbcli_str(&a, "recs", NULL), &e);
    if (rf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_axis_get(rf, 1).n != 2 || gb_size(rf) != 2 * (int64_t)nrec) {
        fprintf(stderr, PROG ": recs= must hold n1 = 2 and n2 = %d stations\n", nrec);
        rc = 1;
        goto done;
    }
    /* recs= held in its own type, as ref= below; pairout= copies its
     * coordinates: double when they are, or when the volume is */
    pdbl = dbl || gb_real_kind(rf) == GB_REAL_DOUBLE;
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

    /* ---- the pairs: master m, receiver r above it ---- */
    pidx = malloc((size_t)nrec * (size_t)nrec * sizeof *pidx);
    if (pidx == NULL) { rc = fail_msg("out of memory"); goto done; }
    for (i = 0; i < (size_t)nrec * (size_t)nrec; i++) pidx[i] = -1;
    {
        int nsame = 0;

        for (m = 0; m < nrec; m++) {
            int r;

            for (r = m + 1; r < nrec; r++) {
                double d = hypot(sx[r] - sx[m], sy[r] - sy[m]);

                if (d < dmin || d > dmax) continue;
                if (d <= 0.0) { nsame++; continue; }
                pidx[(size_t)m * (size_t)nrec + (size_t)r] = npair++;
            }
        }
        if (nsame > 0)
            fprintf(stderr, PROG ": %d pair(s) of stations at one point dropped\n", nsame);
    }
    if (npair == 0) { rc = fail_msg("no pair between dmin= and dmax="); goto done; }
    pm     = malloc((size_t)npair * sizeof *pm);
    pr     = malloc((size_t)npair * sizeof *pr);
    inpair = calloc((size_t)nrec, sizeof *inpair);
    if (pm == NULL || pr == NULL || inpair == NULL) { rc = fail_msg("out of memory"); goto done; }
    for (m = 0; m < nrec; m++) {
        int r;

        for (r = m + 1; r < nrec; r++) {
            int p = pidx[(size_t)m * (size_t)nrec + (size_t)r];

            if (p >= 0) { pm[p] = m; pr[p] = r; inpair[m] = inpair[r] = 1; }
        }
    }

    /* ---- work space ---- */
    nfft = ftan_next_pow2(pad > 0 ? pad : 4 * nt);
    if (nfft < npos) {
        fprintf(stderr, PROG ": pad=%d is shorter than the %d lags from zero\n", pad, npos);
        rc = 1;
        goto done;
    }
    df    = nf > 1 ? (f_hi - f_lo) / (nf - 1) : 0.0;
    ng    = (size_t)nf * (size_t)npair;
    /* the velocities and measurements in the input's type; the stack
     * counts float either way */
    if (dbl) dgrp = calloc(ng, sizeof *dgrp);
    else     grp  = calloc(ng, sizeof *grp);
    for (q = 0; q < NGRID; q++) {
        if (dbl && q != O_NSTK) dres[q] = calloc(ng, sizeof *dres[q]);
        else                    res[q]  = calloc(ng, sizeof *res[q]);
        if (res[q] == NULL && dres[q] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    /* the first gather's group and phase times, held until the second */
    t1g = malloc(ng * sizeof *t1g);
    t1p = malloc(ng * sizeof *t1p);
    if (t1g == NULL || t1p == NULL) { rc = fail_msg("out of memory"); goto done; }
    for (i = 0; i < ng; i++) t1g[i] = t1p[i] = -1.0;
    slabn = (size_t)nrec * (size_t)nt;
    if (dbl) dslab = malloc(slabn * sizeof *dslab);
    else     slab  = malloc(slabn * sizeof *slab);
    rr    = malloc((size_t)nrec * sizeof *rr);
    msig  = malloc((size_t)nrec * sizeof *msig);
    tm    = malloc((size_t)nrec * sizeof *tm);
    src   = ftan_src_alloc(nrec, npos, nfft);
    if ((grp == NULL && dgrp == NULL) || (slab == NULL && dslab == NULL) || rr == NULL ||
        msig == NULL || tm == NULL || src == NULL) {
        rc = fail_msg("out of memory: one master's spectra do not fit");
        goto done;
    }
    if (stackr > 0.0 && ftan_neighbours(sx, sy, nrec, stackr, &nnb, &nb) != 0) {
        rc = fail_msg("out of memory");
        goto done;
    }
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    wk  = calloc((size_t)nthr, sizeof *wk);
    sc  = calloc((size_t)nthr, sizeof *sc);
    stk = calloc((size_t)nthr, sizeof *stk);
    if (wk == NULL || sc == NULL || stk == NULL) { rc = fail_msg("out of memory"); goto done; }
    for (q = 0; q < nthr; q++) {
        wk[q]  = ftan_work_alloc(nfft);
        sc[q]  = malloc(3 * (size_t)npos * sizeof *sc[q]);
        stk[q] = malloc((size_t)npos * sizeof *stk[q]);
        if (wk[q] == NULL || sc[q] == NULL || stk[q] == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
    }

    /* ---- the outputs open before the work, so a bad name costs nothing ---- */
    af.n = nf;    af.o = f_lo; af.d = nf > 1 ? df : 1.0; af.label = "Frequency"; af.unit = "Hz";
    ap.n = npair; ap.o = 0.0;  ap.d = 1.0;               ap.label = "Pair";      ap.unit = NULL;
    out = open_out(&a, NULL, af, ap, dbl, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    for (q = 0; q < NSIDE; q++) {
        gb_axis a1 = af;

        if (opath[q] == NULL) continue;
        if (q == O_PAIR) {
            a1.n = 6; a1.o = 0.0; a1.d = 1.0; a1.label = NULL; a1.unit = NULL;
        }
        side_f[q] = open_out(&a, opath[q], a1, ap, q == O_PAIR ? pdbl : (dbl && q != O_NSTK),
                             &e);
        if (side_f[q] == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    }
    if (a.verbose)
        fprintf(stderr, PROG ": %d pairs of %d stations, %d bands from %g to %g Hz, nfft %d, "
                "side=%s, noise=%s, %d thread(s)\n", npair, nrec, nf, f_lo, f_hi, nfft, sides,
                noises, nthr);

    /* ---- the masters, one slab at a time ---- */
    if (skip_slabs(in, ib * nrec, slab, dslab, slabn, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    mode = a.verbose ? 1 : (isatty(2) ? 2 : 0);
    t0   = now_s();
    progress(mode, 0, nrec, t0);
    for (m = 0; m < nrec; m++) {
        int r, k;

        if (read_all(in, slab, dslab, slabn, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (!inpair[m]) { progress(mode, m + 1, nrec, t0); continue; }
        if (tsign < 0) negate(slab, dslab, slabn);
        for (r = 0; r < nrec; r++) {
            double sg;

            rr[r]   = hypot(sx[r] - sx[m], sy[r] - sy[m]);
            sg      = mutev > 0.0 ? (rr[r] - muter0) / mutev : 0.0;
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
            if (ftan_src_spectrum_x(src, wk[th], dbl ? NULL : slab + (size_t)r * (size_t)nt,
                                    dbl ? dslab + (size_t)r * (size_t)nt : NULL, nt, it0,
                                    t0mute, msig[r], r, m, s, s + npos, s + 2 * npos) == 2)
                nbad++;
        }
        for (k = 0; k < nf; k++) {
            double    fk  = f_lo + k * df;
            double    cr  = ref_at(crv, dcrv, nrp, fk), lam = cr / fk;
            double    rad = stackr > 0.0 ? min_d(stackr, stackwl * lam) : 0.0;
            double    rnb = 0.5 * nwl * lam;
            long long lm  = 0, lb = 0, lq = 0, ls = 0;

            for (r = 0; r < nrec; r++) tm[r] = rr[r] / cr;
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 4)
#endif
            for (r = 0; r < nrec; r++) {
                int th = 0;

#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                ftan_src_band(src, wk[th], r, ax1.d, fk, bw, rr[r], vmin, vmax,
                              r < m ? side_below(side) : side, amin);
            }
            /* receivers above m: the pair's first gather, the pick held;
             * receivers below m: its second, the pair finished here */
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 4) reduction(+:lm, lb, lq, ls)
#endif
            for (r = 0; r < nrec; r++) {
                int       first = r > m, p, th = 0, cnt, h1, h2;
                size_t    o;
                double    tref = rr[r] / cr, tg, tp, snr, n;
                ftan_meas mm = { -1.0, -1.0, 0.0, 0.0, -1.0 };

                if (r == m) continue;
                p = first ? pidx[(size_t)m * (size_t)nrec + (size_t)r]
                          : pidx[(size_t)r * (size_t)nrec + (size_t)m];
                if (p < 0) continue;
#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                o = (size_t)p * (size_t)nf + (size_t)k;
                if (first) {
                    grid_put(res[O_ASYM], dres[O_ASYM], o,
                             (src->ep[r] - src->en[r]) / (src->ep[r] + src->en[r] + 1e-300));
                    grid_put(res[O_ENERGY], dres[O_ENERGY], o, src->ep[r] + src->en[r]);
                }
                if (rr[r] * fk / cr < nwl) continue;
                if (rad > 0.0)
                    cnt = ftan_src_stack(src, r, nb[r], nnb[r], rr, sx, sy, rad, rnb, tm, fk,
                                         ax1.d, stk[th]);
                else
                    cnt = ftan_src_stack(src, r, NULL, 0, rr, sx, sy, 0.0, 0.0, tm, fk, ax1.d,
                                         stk[th]);
                if (cnt >= 1)
                    mm = ftan_measure(stk[th], npos, ax1.d, rr[r], fk, vmin, vmax, smin, phi0,
                                      tref, after);
                h2 = cnt >= 1 && mm.tg >= 0.0;
                if (first) {
                    if (h2) {
                        t1g[o]          = mm.tg;
                        t1p[o]          = mm.tp;
                        res[O_NSTK][o]  = (float)cnt;
                        grid_put(res[O_SNR], dres[O_SNR], o, mm.snr);
                    }
                    continue;
                }
                h1 = t1g[o] >= 0.0;
                if (h1 && h2) {
                    /* the group times averaged; the phase times as phases,
                     * the second within half a cycle of the first, then
                     * on the cycle nearest the reference */
                    double d = mm.tp - t1p[o];

                    d  -= floor(d * fk + 0.5) / fk;
                    tg  = 0.5 * (t1g[o] + mm.tg);
                    tp  = t1p[o] + 0.5 * d;
                    tp += floor((tref - tp) * fk + 0.5) / fk;
                    /* a float input's first ratio is the one its
                     * snrout= grid held, narrowed; a double's is whole */
                    snr = 0.5 * (grid_at(res[O_SNR], dres[O_SNR], o) + mm.snr);
                    n   = (double)res[O_NSTK][o] + cnt;
                    if (tp <= 0.0) {
                        res[O_NSTK][o] = 0.0f;
                        grid_put(res[O_SNR], dres[O_SNR], o, 0.0);
                        continue;
                    }
                    lb++;
                    if (fabs(d * fk) >= 0.25) lq++;
                } else if (h1) {
                    tg  = t1g[o];
                    tp  = t1p[o];
                    snr = grid_at(res[O_SNR], dres[O_SNR], o);
                    n   = res[O_NSTK][o];
                } else if (h2) {
                    tg  = mm.tg;
                    tp  = mm.tp;
                    snr = mm.snr;
                    n   = cnt;
                } else {
                    continue;
                }
                grid_put(grp, dgrp, o, rr[r] / tg);
                grid_put(res[O_PHASE], dres[O_PHASE], o, rr[r] / tp);
                grid_put(res[O_SNR], dres[O_SNR], o, snr);
                grid_put(res[O_MARG], dres[O_MARG], o, fabs((tp - tref) * fk));
                res[O_NSTK][o]  = (float)n;
                lm++;
                ls += (long long)n;
            }
            nmeas += lm;
            nboth += lb;
            nfar  += lq;
            nstk  += ls;
        }
        progress(mode, m + 1, nrec, t0);
    }

    /* ---- the writes ---- */
    if ((dbl ? gb_write_reals(out, dgrp, ng, &e) : gb_write_floats(out, grp, ng, &e)) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    for (q = 0; q < NGRID; q++) {
        if (side_f[q] == NULL) continue;
        if ((dres[q] ? gb_write_reals(side_f[q], dres[q], ng, &e)
                     : gb_write_floats(side_f[q], res[q], ng, &e)) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    if (side_f[O_PAIR] != NULL) {
        int p;

        if (pdbl) dtab = malloc(6 * (size_t)npair * sizeof *dtab);
        else      tab  = malloc(6 * (size_t)npair * sizeof *tab);
        if (tab == NULL && dtab == NULL) { rc = fail_msg("out of memory"); goto done; }
        for (p = 0; p < npair; p++) {
            size_t o = 6 * (size_t)p;

            grid_put(tab, dtab, o,     (double)pm[p]);
            grid_put(tab, dtab, o + 1, (double)pr[p]);
            grid_put(tab, dtab, o + 2, sx[pm[p]]);
            grid_put(tab, dtab, o + 3, sy[pm[p]]);
            grid_put(tab, dtab, o + 4, sx[pr[p]]);
            grid_put(tab, dtab, o + 5, sy[pr[p]]);
        }
        if ((pdbl ? gb_write_reals(side_f[O_PAIR], dtab, 6 * (size_t)npair, &e)
                  : gb_write_floats(side_f[O_PAIR], tab, 6 * (size_t)npair, &e)) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    if (nbad > 0)
        fprintf(stderr, PROG ": %lld trace(s) held a sample that is not finite and were "
                "left out\n", nbad);
    fprintf(stderr, PROG ": %d pairs, %d bands from %g to %g Hz: %lld of %zu measured "
            "(%.1f percent), %lld in both gathers, %lld of those with phase times a quarter "
            "cycle or more apart; mean stack %.1f traces\n", npair, nf, f_lo, f_hi, nmeas, ng,
            100.0 * (double)nmeas / (double)ng, nboth, nfar,
            nmeas ? (double)nstk / (double)nmeas : 0.0);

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
    free(wk);
    free(sc);
    free(stk);
    if (nb != NULL) {
        for (m = 0; m < nrec; m++) free(nb[m]);
        free(nb);
    }
    free(nnb);
    ftan_src_free(src);
    for (q = 0; q < NGRID; q++) { free(res[q]); free(dres[q]); }
    free(grp);
    free(dgrp);
    free(dslab);
    free(tab);
    free(dtab);
    free(xy);
    free(crv);
    free(dxy);
    free(dcrv);
    free(slab);
    free(sx);
    free(sy);
    free(rr);
    free(msig);
    free(tm);
    free(pidx);
    free(pm);
    free(pr);
    free(inpair);
    free(t1g);
    free(t1p);
    gbcli_free(&a);
    return rc;
}
