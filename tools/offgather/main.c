/* the offgather tool: Correlations from master-indexed to receiver-indexed common-offset gathers, with fold.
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
 * Algorithm:  common-offset gathers from correlations as in Girard,
 *             Shragge, Danilouchkine, Udengaard and Gerritsen (2024),
 *             Geophysical Journal International 239(1):17-36,
 *             doi:10.1093/gji/ggae249; the binning, gap filling and
 *             fold floor after Shragge and Girard (2026),
 *             Mxcorr_offset_gather, the maintainers' own unpublished
 *             program (see PROVENANCE.md).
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
    fprintf(stderr, "offgather: %s\n", msg);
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
    fprintf(stderr, "offgather: %s=%s is not finite\n", key, num(b, v));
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

/* coordinate k of recs=, held as float (f) or as double (d), the
 * other NULL: a float widens exactly. */
static double coord(const float *f, const double *d, int k)
{
    return d != NULL ? d[k] : (double)f[k];
}

static int cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

int gb_tool_offgather(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *rf = NULL, *out = NULL, *ff = NULL, *sf = NULL;
    float      *slab = NULL, *xy = NULL, *acc = NULL, *fold = NULL, *stk = NULL, *ft = NULL;
    double     *dist = NULL, *srt = NULL;
    double     *dslab = NULL, *dacc = NULL, *dstk = NULL;   /* a double volume's */
    double     *dxy = NULL;                                 /* a double recs= */
    const char *rpath, *fpath, *spath;
    gb_axis     ax1, ax3, oax;
    double      doff, maxoff;
    int         nd, nlag, nr, nm, nblk, nbin, maxgap, minfold, norm;
    int         b, m, r, ib, i, dbl, rdbl, rc = 0;
    int64_t     nnz, plane, total;
    size_t      per;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("offgather"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("offgather", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("offgather"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("offgather %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("offgather"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    rpath   = gbcli_str (&a, "recs", NULL);
    if (gbcli_output_named(&a, "foldout",  &fpath, &e) != 0 ||
        gbcli_output_named(&a, "stackout", &spath, &e) != 0) {
        rc = gbcli_fail("offgather", &e);
        goto done;
    }
    maxgap  = gbcli_int (&a, "maxgap", 0);
    minfold = gbcli_int (&a, "minfold", 1);
    norm    = gbcli_bool(&a, "norm", 0);
    if (rpath == NULL) {
        rc = fail_msg("recs= must be given, the station coordinates");
        goto done;
    }
    if (maxgap < 0 || minfold < 1) {
        rc = fail_msg("need maxgap not negative and minfold at least 1");
        goto done;
    }
    if ((gbcli_has(&a, "doff") &&
         need_finite("doff", gbcli_float(&a, "doff", 0.0))) ||
        (gbcli_has(&a, "maxoff") &&
         need_finite("maxoff", gbcli_float(&a, "maxoff", 0.0)))) {
        rc = 1;
        goto done;
    }
    if (gbcli_has(&a, "doff") && !(gbcli_float(&a, "doff", 0.0) > 0.0)) {
        rc = fail_msg("doff= must be positive");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("offgather", &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("offgather", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    /* a double volume is gathered, filled, normalized and stacked in
     * double; a float one in float, as it always has been */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    nd = gb_ndim(in);
    if (nd < 3) {
        rc = fail_msg("the volume needs lag, receivers, and masters on axes 1 to 3");
        goto done;
    }
    ax1  = gb_axis_get(in, 1);
    ax3  = gb_axis_get(in, 3);
    nlag = ax1.n;
    nr   = gb_axis_get(in, 2).n;
    nm   = ax3.n;
    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to gather");
        goto done;
    }
    if (total / ((int64_t)nlag * nr * nm) > INT_MAX) {
        rc = fail_msg("more blocks on axis 4 than an int can count");
        goto done;
    }
    nblk = (int)(total / ((int64_t)nlag * nr * nm));
    if (nm != nr) {
        fprintf(stderr, "offgather: every station must be a master: n3=%d but n2=%d\n", nm, nr);
        rc = 1;
        goto done;
    }
    rf = gb_open_read(rpath, &e);
    if (rf == NULL) { rc = gbcli_fail("offgather", &e); goto done; }
    if (gb_axis_get(rf, 1).n != 2 || gb_size(rf) != 2 * (int64_t)nr) {
        fprintf(stderr, "offgather: recs= must be n1=2 by n2=%d\n", nr);
        rc = 1;
        goto done;
    }
    /* recs= is a table of coordinates, not samples: a double one is
     * held as double, and the output's type follows the volume alone */
    rdbl = gb_real_kind(rf) == GB_REAL_DOUBLE;
    if (rdbl) dxy = malloc((size_t)nr * 2 * sizeof *dxy);
    else      xy  = malloc((size_t)nr * 2 * sizeof *xy);
    dist = malloc((size_t)nr * (size_t)nr * sizeof *dist);
    srt  = malloc((size_t)nr * (size_t)nr * sizeof *srt);
    if ((xy == NULL && dxy == NULL) || dist == NULL || srt == NULL) { rc = fail_msg("out of memory"); goto done; }
    if ((rdbl ? gb_read_reals(rf, dxy, (size_t)nr * 2, &e)
              : gb_read_floats(rf, xy, (size_t)nr * 2, &e)) < 2 * nr) {
        rc = fail_msg("recs= ended early");
        goto done;
    }
    for (m = 0; m < nr; m++)
        if (!isfinite(coord(xy, dxy, 2 * m)) || !isfinite(coord(xy, dxy, 2 * m + 1))) {
            fprintf(stderr, "offgather: recs= holds a coordinate that is nan or inf at station %d\n", m);
            rc = 1;
            goto done;
        }
    nnz = 0;
    for (m = 0; m < nr; m++)
        for (r = 0; r < nr; r++) {
            double d = hypot(coord(xy, dxy, 2 * r) - coord(xy, dxy, 2 * m),
                             coord(xy, dxy, 2 * r + 1) - coord(xy, dxy, 2 * m + 1));

            dist[(size_t)m * (size_t)nr + (size_t)r] = d;
            if (d > 0.0) srt[nnz++] = d;
        }
    if (nnz == 0) {
        rc = fail_msg("every pair has zero offset");
        goto done;
    }
    qsort(srt, (size_t)nnz, sizeof *srt, cmp_double);
    if (gbcli_has(&a, "doff")) {
        doff = gbcli_float(&a, "doff", 0.0);
    } else {
        double  pos = 0.10 * (double)(nnz - 1);
        int64_t lo  = (int64_t)floor(pos);
        char    b1[GB_NUM_MAX];

        /* snapped before it bins, so the value said is the value used
         * and the one the header carries: retyping it gives the same bins */
        doff = gb_snap(lo >= nnz - 1 ? srt[nnz - 1] : srt[lo] + (pos - (double)lo) * (srt[lo + 1] - srt[lo]));
        fprintf(stderr, "offgather: doff=%s, the 10th percentile of the pair distances\n", num(b1, doff));
    }
    maxoff = gbcli_has(&a, "maxoff") ? gbcli_float(&a, "maxoff", 0.0) : srt[nnz - 1];
    if (!(maxoff > 0.0)) {
        rc = fail_msg("maxoff= must be positive");
        goto done;
    }
    if (floor(maxoff / doff + 0.5) + 1.0 > (double)INT_MAX) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "offgather: more offset bins than an int can count: maxoff=%s over doff=%s\n",
                num(b1, maxoff), num(b2, doff));
        rc = 1;
        goto done;
    }
    nbin = sat_int(floor(maxoff / doff + 0.5) + 1.0);   /* the bin maxoff rounds to */

    per   = (size_t)nlag * (size_t)nr;                  /* one master slice */
    plane = (int64_t)nlag * nr * nbin;                  /* one block's gather */
    if ((uint64_t)plane > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float)) / (uint64_t)nblk) {
        fprintf(stderr, "offgather: a gather of %d offset bins is too large to allocate\n", nbin);
        rc = 1;
        goto done;
    }
    if (dbl) {
        dslab = malloc(per * sizeof *dslab);
        dacc  = calloc((size_t)plane * (size_t)nblk, sizeof *dacc);
    } else {
        slab  = malloc(per * sizeof *slab);
        acc   = calloc((size_t)plane * (size_t)nblk, sizeof *acc);
    }
    fold  = calloc((size_t)nr * (size_t)nbin, sizeof *fold);
    if ((dbl ? dslab == NULL || dacc == NULL : slab == NULL || acc == NULL) || fold == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    /* the gather: one master slice at a time, every block */
    for (b = 0; b < nblk; b++) {
        for (m = 0; m < nm; m++) {
            if ((dbl ? gb_read_reals(in, dslab, per, &e)
                     : gb_read_floats(in, slab, per, &e)) < (ssize_t)per) {
                rc = gb_error_ok(&e) ? fail_msg("the input ended early") : gbcli_fail("offgather", &e);
                goto done;
            }
            for (r = 0; r < nr; r++) {
                double d = dist[(size_t)m * (size_t)nr + (size_t)r];
                size_t at;

                if (d > maxoff) continue;
                ib = sat_int(floor(d / doff + 0.5));
                if (ib >= nbin) continue;
                at = (size_t)b * (size_t)plane + ((size_t)ib * (size_t)nr + (size_t)r) * (size_t)nlag;
                if (dbl) {
                    double *dst = dacc + at;

                    for (i = 0; i < nlag; i++) dst[i] += dslab[(size_t)r * (size_t)nlag + (size_t)i];
                } else {
                    float *dst = acc + at;

                    for (i = 0; i < nlag; i++) dst[i] += slab[(size_t)r * (size_t)nlag + (size_t)i];
                }
                if (b == 0) fold[(size_t)r * (size_t)nbin + (size_t)ib] += 1.0f;
            }
        }
    }
    for (b = 0; b < nblk; b++)
        for (r = 0; r < nr; r++)
            for (ib = 0; ib < nbin; ib++) {
                float  f  = fold[(size_t)r * (size_t)nbin + (size_t)ib];
                size_t at = (size_t)b * (size_t)plane + ((size_t)ib * (size_t)nr + (size_t)r) * (size_t)nlag;

                if (dbl) {
                    double *dst = dacc + at;

                    if (f >= (float)minfold) {
                        for (i = 0; i < nlag; i++) dst[i] /= (double)f;
                    } else {
                        for (i = 0; i < nlag; i++) dst[i] = 0.0;
                    }
                    continue;
                }
                {
                    float *dst = acc + at;

                    if (f >= (float)minfold) {
                        for (i = 0; i < nlag; i++) dst[i] /= f;
                    } else {
                        for (i = 0; i < nlag; i++) dst[i] = 0.0f;
                    }
                }
            }
    for (r = 0; r < nr; r++)
        for (ib = 0; ib < nbin; ib++)
            if (fold[(size_t)r * (size_t)nbin + (size_t)ib] < (float)minfold)
                fold[(size_t)r * (size_t)nbin + (size_t)ib] = 0.0f;

    /* gaps of at most maxgap empty bins between filled ones, per receiver */
    if (maxgap > 0) {
        for (r = 0; r < nr; r++) {
            int prev = -1;

            for (ib = 0; ib < nbin; ib++) {
                if (fold[(size_t)r * (size_t)nbin + (size_t)ib] <= 0.0f) continue;
                if (prev >= 0 && ib - prev - 1 >= 1 && ib - prev - 1 <= maxgap) {
                    int g;

                    for (g = prev + 1; g < ib; g++) {
                        double w = (double)(g - prev) / (double)(ib - prev);

                        for (b = 0; b < nblk; b++) {
                            const size_t a0 = (size_t)b * (size_t)plane + ((size_t)prev * (size_t)nr + (size_t)r) * (size_t)nlag;
                            const size_t a1 = (size_t)b * (size_t)plane + ((size_t)ib * (size_t)nr + (size_t)r) * (size_t)nlag;
                            const size_t ag = (size_t)b * (size_t)plane + ((size_t)g * (size_t)nr + (size_t)r) * (size_t)nlag;

                            if (dbl) {
                                for (i = 0; i < nlag; i++)
                                    dacc[ag + (size_t)i] = (1.0 - w) * dacc[a0 + (size_t)i] + w * dacc[a1 + (size_t)i];
                                continue;
                            }
                            {
                                const float *lo = acc + a0;
                                const float *hi = acc + a1;
                                float       *dst = acc + ag;

                                for (i = 0; i < nlag; i++)
                                    dst[i] = (float)((1.0 - w) * lo[i] + w * hi[i]);
                            }
                        }
                    }
                }
                prev = ib;
            }
        }
    }
    if (norm) {
        for (b = 0; b < nblk; b++)
            for (ib = 0; ib < nbin; ib++)
                for (r = 0; r < nr; r++) {
                    size_t at = (size_t)b * (size_t)plane + ((size_t)ib * (size_t)nr + (size_t)r) * (size_t)nlag;
                    double ss = 0.0;

                    if (dbl) {
                        double *dst = dacc + at;

                        for (i = 0; i < nlag; i++) ss += dst[i] * dst[i];
                        if (ss > 0.0) {
                            double s = sqrt(ss / nlag);

                            for (i = 0; i < nlag; i++) dst[i] = dst[i] / s;
                        }
                        continue;
                    }
                    {
                        float *dst = acc + at;

                        for (i = 0; i < nlag; i++) ss += (double)dst[i] * dst[i];
                        if (ss > 0.0) {
                            double s = sqrt(ss / nlag);

                            for (i = 0; i < nlag; i++) dst[i] = (float)(dst[i] / s);
                        }
                    }
                }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("offgather", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("offgather"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("offgather", &e);
        goto done;
    }
    oax.n = nbin; oax.d = gb_snap(doff); oax.o = 0.0; oax.label = "Offset"; oax.unit = "m";
    if (gb_axis_set(out, 3, oax, &e) != 0 ||
        (dbl ? gb_write_reals(out, dacc, (size_t)plane * (size_t)nblk, &e)
             : gb_write_floats(out, acc, (size_t)plane * (size_t)nblk, &e)) < 0) {
        rc = gbcli_fail("offgather", &e);
        goto done;
    }
    if (fpath != NULL) {
        gb_axis fx, fy;

        fx.n = nr; fx.d = 1.0; fx.o = 0.0; fx.label = "Receiver"; fx.unit = NULL;
        fy = oax;
        ft = malloc((size_t)nr * (size_t)nbin * sizeof *ft);
        if (ft == NULL) { rc = fail_msg("out of memory"); goto done; }
        for (ib = 0; ib < nbin; ib++)                 /* receivers fastest */
            for (r = 0; r < nr; r++)
                ft[(size_t)ib * (size_t)nr + (size_t)r] = fold[(size_t)r * (size_t)nbin + (size_t)ib];
        ff = gb_open_write(fpath, &e);
        if (ff == NULL) { rc = gbcli_fail("offgather", &e); goto done; }
        if (gbcli_stamp(ff, gb_tool_find("offgather"), &a, 1, &e) != 0 ||
            gb_axis_set(ff, 1, fx, &e) != 0 || gb_axis_set(ff, 2, fy, &e) != 0 ||
            gb_write_floats(ff, ft, (size_t)nr * (size_t)nbin, &e) < 0) {
            rc = gbcli_fail("offgather", &e);
            goto done;
        }
    }
    if (spath != NULL) {
        gb_axis sax;

        if (dbl) dstk = calloc((size_t)nlag * (size_t)nbin * (size_t)nblk, sizeof *dstk);
        else     stk  = calloc((size_t)nlag * (size_t)nbin * (size_t)nblk, sizeof *stk);
        if (stk == NULL && dstk == NULL) { rc = fail_msg("out of memory"); goto done; }
        for (b = 0; b < nblk; b++)
            for (ib = 0; ib < nbin; ib++) {
                int          cnt = 0;
                const size_t at  = ((size_t)b * (size_t)nbin + (size_t)ib) * (size_t)nlag;

                for (r = 0; r < nr; r++) {
                    const size_t from = (size_t)b * (size_t)plane + ((size_t)ib * (size_t)nr + (size_t)r) * (size_t)nlag;

                    if (fold[(size_t)r * (size_t)nbin + (size_t)ib] <= 0.0f) continue;
                    cnt++;
                    if (dbl) for (i = 0; i < nlag; i++) dstk[at + (size_t)i] += dacc[from + (size_t)i];
                    else     for (i = 0; i < nlag; i++) stk[at + (size_t)i]  += acc[from + (size_t)i];
                }
                if (cnt > 0 && dbl) for (i = 0; i < nlag; i++) dstk[at + (size_t)i] /= (double)cnt;
                if (cnt > 0 && !dbl) for (i = 0; i < nlag; i++) stk[at + (size_t)i] /= (float)cnt;
            }
        sf = gb_open_write(spath, &e);
        if (sf == NULL) { rc = gbcli_fail("offgather", &e); goto done; }
        sax = gb_axis_get(in, 4);
        if (nd < 4) { sax.n = 1; sax.d = 1.0; sax.o = 0.0; sax.label = NULL; sax.unit = NULL; }
        if (gbcli_stamp(sf, gb_tool_find("offgather"), &a, 1, &e) != 0 ||
            gb_copy_meta(in, sf, &e) != 0 ||
            gb_axis_set(sf, 2, oax, &e) != 0 ||
            gb_axis_set(sf, 3, sax, &e) != 0) {
            rc = gbcli_fail("offgather", &e);
            goto done;
        }
        if (nd >= 4) {
            gb_axis one;

            one.n = 1; one.d = 1.0; one.o = 0.0; one.label = NULL; one.unit = NULL;
            if (gb_axis_set(sf, 4, one, &e) != 0) { rc = gbcli_fail("offgather", &e); goto done; }
        }
        if ((dbl ? gb_write_reals(sf, dstk, (size_t)nlag * (size_t)nbin * (size_t)nblk, &e)
                 : gb_write_floats(sf, stk, (size_t)nlag * (size_t)nbin * (size_t)nblk, &e)) < 0) {
            rc = gbcli_fail("offgather", &e);
            goto done;
        }
    }

done:
    free(slab); free(xy); free(acc); free(fold); free(stk); free(dist); free(srt); free(ft);
    free(dslab); free(dacc); free(dstk); free(dxy);
    gb_close(in, &e);
    gb_close(rf, &e);
    if (rc != 0) { gb_discard(out); gb_discard(ff); gb_discard(sf); }
    gb_close(ff, &e);
    gb_close(sf, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("offgather", &e);
    gbcli_free(&a);
    return rc;
}
