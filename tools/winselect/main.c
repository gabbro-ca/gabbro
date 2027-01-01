/* the winselect tool: Keep the windows whose rms sits below a global threshold.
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
 * Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
 *             doi:10.26182/5d1ad35f77f01;
 *             Girard and Shragge (2020), Geophysical Prospecting
 *             68(1):293-312, doi:10.1111/1365-2478.12794.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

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

static int fail_msg(const char *msg)
{
    fprintf(stderr, "winselect: %s\n", msg);
    return 1;
}

/* segment writes its windows on a new axis 2 labelled Window and
 * shifts the receivers up; this tool reads receivers on axis 2 and
 * windows last (qc-chain-v1.md sect. 2), so that layout would be read
 * with the two swapped. only the exact label segment writes is
 * matched (issue #366). */
static int window_on_axis2(const gb_file *in, const char *path)
{
    const char *lab = gb_axis_get(in, 2).label;

    if (lab == NULL || strcmp(lab, "Window") != 0) return 0;
    fprintf(stderr, "winselect: %s has axis 2 labelled Window, as segment "
            "writes it, but the QC chain reads receivers on axis 2 and "
            "windows last; run transp plane=23 first\n",
            path != NULL ? path : "stdin");
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool would index with when it is nan or inf:
 * every range test is false for nan, and (int) of either is
 * undefined. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "winselect: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* an anonymous scratch file under GB_DATAPATH (where binaries live
 * and there is room) or, without one, the working directory: made,
 * opened, and unlinked, so it lasts exactly as long as the handle. */
static FILE *spill_open(void)
{
    const char *root = getenv("GB_DATAPATH");
    char        path[1024];
    int         fd;
    FILE       *fp;

    if (root == NULL || root[0] != '/') root = ".";
    snprintf(path, sizeof path, "%s/winselect-spill-XXXXXX", root);
    fd = mkstemp(path);
    if (fd < 0) return NULL;
    fp = fdopen(fd, "w+b");
    if (fp == NULL) close(fd);
    unlink(path);
    return fp;
}

/* the rms of one window, the squares summed in order */
static double window_rms(const float *win, int64_t per)
{
    double  ss = 0.0;
    int64_t i;

    for (i = 0; i < per; i++) ss += (double)win[i] * (double)win[i];
    return sqrt(ss / (double)per);
}

/* the same of a double input's window. squares past the range of
 * double with every sample finite (samples past about 1e154) are
 * summed again scaled by the largest magnitude, so only a sample that
 * is not finite gives an rms that is not; a float's square cannot
 * overflow. any other window gives the bytes it always did */
static double window_rms_d(const double *win, int64_t per)
{
    double  ss = 0.0, big = 0.0;
    int64_t i;

    for (i = 0; i < per; i++) ss += win[i] * win[i];
    if (!isinf(ss)) return sqrt(ss / (double)per);
    for (i = 0; i < per; i++) if (fabs(win[i]) > big) big = fabs(win[i]);
    if (isinf(big)) return ss;
    ss = 0.0;
    for (i = 0; i < per; i++) {
        const double y = win[i] / big;

        ss += y * y;
    }
    return big * sqrt(ss / (double)per);
}

static int cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

/* the q-th percentile of n sorted values, linearly interpolated
 * between order statistics as quantile and numpy.percentile do. */
static double percentile(const double *sorted, int n, double q)
{
    double pos = q / 100.0 * (double)(n - 1);
    int    lo  = (int)floor(pos);
    double fr  = pos - (double)lo;

    if (lo >= n - 1) return sorted[n - 1];
    return sorted[lo] + fr * (sorted[lo + 1] - sorted[lo]);
}

int gb_tool_winselect(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    gb_file    *kout  = NULL;
    gb_file    *rout  = NULL;
    gb_file    *df    = NULL;
    FILE       *spill = NULL;
    int32_t    *dropi = NULL;
    int        *drop  = NULL;
    float      *data  = NULL;
    double     *ddat  = NULL;   /* a double input's windows */
    float      *rmsf  = NULL;
    double     *rms   = NULL;
    double     *srt   = NULL;
    int32_t    *idx   = NULL;
    const char *kpath, *rpath, *stat, *dpath;
    double     *stt   = NULL;
    double      keep, level;
    int         nd, ax, nwin, kept, w, lta, stalta, whole, stream;
    int         nthr, nblk, dbl, nnan = 0, fnan = -1;
    int64_t     total, per, budget, esz;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("winselect"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("winselect", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("winselect"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("winselect %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("winselect"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    budget = gbcli_mem_budget(&a, "winselect");
    if (budget < 0) { gbcli_free(&a); return 1; }
    keep  = gbcli_float(&a, "keep", 60.0);
    if (gbcli_output_named(&a, "keepout", &kpath, &e) != 0 ||
        gbcli_output_named(&a, "rmsout",  &rpath, &e) != 0) {
        rc = gbcli_fail("winselect", &e);
        goto done;
    }
    stat  = gbcli_str  (&a, "stat",    "rms");
    dpath = gbcli_str  (&a, "drop",    NULL);
    lta   = gbcli_int  (&a, "lta",     120);

    if (strcmp(stat, "rms") != 0 && strcmp(stat, "stalta") != 0) {
        fprintf(stderr, "winselect: stat=%s is not rms or stalta\n", stat);
        rc = 1;
        goto done;
    }
    stalta = strcmp(stat, "stalta") == 0;
    if (stalta && lta < 1) {
        fprintf(stderr, "winselect: lta=%d must be at least 1\n", lta);
        rc = 1;
        goto done;
    }

    if (need_finite("keep", keep) ||
        (gbcli_has(&a, "thresh") &&
         need_finite("thresh", gbcli_float(&a, "thresh", 0.0)))) {
        rc = 1;
        goto done;
    }
    if (!(keep > 0.0 && keep <= 100.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "winselect: keep=%s must lie in (0, 100]\n",
                num(b1, keep));
        rc = 1;
        goto done;
    }
    if (gbcli_has(&a, "thresh") && !(gbcli_float(&a, "thresh", 0.0) >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "winselect: thresh=%s must not be negative\n",
                num(b1, gbcli_float(&a, "thresh", 0.0)));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("winselect", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("winselect", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    if (window_on_axis2(in, gbcli_input(&a, 0))) {
        rc = 1;
        goto done;
    }
    /* a float input is held as float, a double one as double: the
     * bytes of one sample, in memory and in the scratch file */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    esz = dbl ? (int64_t)sizeof(double) : (int64_t)sizeof(float);

    nd = gb_ndim(in);
    for (ax = 4; ax <= nd; ax++) {
        if (gb_axis_get(in, ax).n > 1) {
            fprintf(stderr, "winselect: axis %d has %d indices; windows "
                    "live on axis 3, so put or transp first\n",
                    ax, gb_axis_get(in, ax).n);
            rc = 1;
            goto done;
        }
    }
    nwin = nd >= 3 ? gb_axis_get(in, 3).n : 1;

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / (uint64_t)esz) {
        rc = fail_msg("the input holds nothing to select from");
        goto done;
    }
    /* one window in memory at a time when the input can be read
     * twice (pass one ranks, pass two copies the survivors). a pipe
     * cannot be: within mem= it is read whole, past it the first
     * pass spills every window to a scratch file and the second
     * reads the survivors back from there. */
    per    = total / nwin;
    stream = gb_format_get(in) == GB_ASCII_FLOAT || gb_binary_bytes(in) < 0;
    whole  = stream && total <= budget / esz;
    if (stream && !whole) {
        spill = spill_open();
        if (spill == NULL) {
            rc = fail_msg("cannot open a scratch file for the pipe under "
                          "GB_DATAPATH; set it, or name the input a file");
            goto done;
        }
    }
    /* the ranking pass sums a window per thread at a time, in
     * parallel, within mem=; a pipe held whole sums all of its
     * windows at once. the copying pass moves one window. */
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    nblk = nthr;
    if (nblk > nwin) nblk = nwin;
    if (nblk > budget / (per * esz))
        nblk = (int)(budget / (per * esz));
    if (nblk < 1) nblk = 1;
    if (whole) nblk = nwin;
    if (dbl) ddat = malloc((size_t)(whole ? total : nblk * per) * sizeof *ddat);
    else     data = malloc((size_t)(whole ? total : nblk * per) * sizeof *data);
    rms  = malloc((size_t)nwin * sizeof *rms);
    srt  = malloc((size_t)nwin * sizeof *srt);
    rmsf = malloc((size_t)nwin * sizeof *rmsf);
    stt  = malloc((size_t)nwin * sizeof *stt);
    idx  = malloc((size_t)nwin * sizeof *idx);
    drop = calloc((size_t)nwin, sizeof *drop);
    if ((data == NULL && ddat == NULL) || rms == NULL || srt == NULL ||
        rmsf == NULL ||
        stt == NULL || idx == NULL || drop == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if (dpath != NULL) {
        int64_t nd_, k;

        df = gb_open_read(dpath, &e);
        if (df == NULL) { rc = gbcli_fail("winselect", &e); goto done; }
        if (gb_format_get(df) != GB_NATIVE_INT) {
            rc = fail_msg("drop= must be an int file of window indices");
            goto done;
        }
        nd_   = gb_size(df);
        dropi = malloc((size_t)nd_ * sizeof *dropi);
        if (dropi == NULL) { rc = fail_msg("out of memory"); goto done; }
        if (gb_read_ints(df, dropi, (size_t)nd_, &e) < (ssize_t)nd_) {
            rc = fail_msg("drop= ended early");
            goto done;
        }
        for (k = 0; k < nd_; k++) {
            if (dropi[k] < 0 || dropi[k] >= nwin) {
                fprintf(stderr, "winselect: drop= names window %d of %d\n", dropi[k], nwin);
                rc = 1;
                goto done;
            }
            drop[dropi[k]] = 1;
        }
    }

    for (w = 0; w < nwin; w += nblk) {
        const int     nb    = nwin - w < nblk ? nwin - w : nblk;
        const int64_t off   = whole ? (int64_t)w * per : 0;
        float        *base  = dbl ? NULL : data + off;
        double       *dbase = dbl ? ddat + off : NULL;
        int           b;

        got = dbl ? gb_read_reals(in, dbase, (size_t)nb * (size_t)per, &e)
                  : gb_read_floats(in, base, (size_t)nb * (size_t)per, &e);
        if (got < 0) { rc = gbcli_fail("winselect", &e); goto done; }
        if (got < (ssize_t)(nb * per)) {
            rc = fail_msg("the input ended early");
            goto done;
        }
        if (spill != NULL &&
            fwrite(dbl ? (const void *)dbase : (const void *)base,
                   (size_t)esz, (size_t)nb * (size_t)per, spill) !=
            (size_t)nb * (size_t)per) {
            rc = fail_msg("cannot write the scratch file");
            goto done;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
        for (b = 0; b < nb; b++)
            rms[w + b] = dbl
                ? window_rms_d(dbase + (size_t)b * (size_t)per, per)
                : window_rms(base + (size_t)b * (size_t)per, per);
    }

    /* the statistic ranked: the rms itself, or the rms over the mean
     * rms of the lta windows centred on it, clipped at the ends. a
     * window holding a sample that is not finite has an rms that is
     * not finite, nan or inf; its statistic is nan under either stat,
     * and under stalta it is left out of its neighbours' means, so it
     * reaches no other window (issue #718) */
    for (w = 0; w < nwin; w++) {
        if (!isfinite(rms[w])) {
            stt[w] = NAN;
        } else if (stalta) {
            int    lo  = w - (lta - 1) / 2 < 0 ? 0 : w - (lta - 1) / 2;
            int    hi  = w + lta / 2 > nwin - 1 ? nwin - 1 : w + lta / 2;
            double avg = 0.0;
            int    k, m = 0;

            for (k = lo; k <= hi; k++)
                if (isfinite(rms[k])) { avg += rms[k]; m++; }
            /* a sum past the range of double is summed again scaled; a float's rms is at most FLT_MAX */
            if (isinf(avg)) {
                double big = 0.0, s = 0.0;

                for (k = lo; k <= hi; k++) if (isfinite(rms[k]) && rms[k] > big) big = rms[k];
                for (k = lo; k <= hi; k++) if (isfinite(rms[k])) s += rms[k] / big;
                avg = big * (s / (double)m);
            } else {
                avg /= (double)m;
            }
            stt[w] = avg > 0.0 ? rms[w] / avg : 0.0;
        } else {
            stt[w] = rms[w];
        }
        rmsf[w] = (float)stt[w];
        if (!drop[w] && isnan(stt[w]) && nnan++ == 0) fnan = w;
    }

    /* the diagnostic first, so a run that keeps nothing still leaves it */
    if (rpath != NULL) {
        gb_axis axw;

        if (nd >= 3) {
            axw = gb_axis_get(in, 3);
        } else {
            axw.d = 1.0; axw.o = 0.0; axw.label = "Window"; axw.unit = NULL;
        }
        axw.n = nwin;
        rout = gb_open_write(rpath, &e);
        if (rout == NULL) { rc = gbcli_fail("winselect", &e); goto done; }
        /* the statistic is of the samples, so it takes their type */
        if (gbcli_stamp(rout, gb_tool_find("winselect"), &a, 1, &e) != 0 ||
            gb_axis_set(rout, 1, axw, &e) != 0 ||
            (dbl && gb_format_set(rout, GB_NATIVE_DOUBLE, &e) != 0) ||
            (dbl ? gb_write_reals(rout, stt, (size_t)nwin, &e)
                 : gb_write_floats(rout, rmsf, (size_t)nwin, &e)) < 0) {
            rc = gbcli_fail("winselect", &e);
            goto done;
        }
        if (gb_close(rout, &e) != 0) {
            rout = NULL;
            rc = gbcli_fail("winselect", &e);
            goto done;
        }
        rout = NULL;
    }

    if (gbcli_has(&a, "thresh")) {
        level = gbcli_float(&a, "thresh", 0.0);
    } else {
        int nleft = 0;

        int ndrop = 0;

        /* a nan window (a nan sample) has no rank: the comparator's
         * order was undefined with one, so the level came from an
         * arbitrary order (issue #630). it is left out of the level,
         * and is never kept, since nan <= level is false. */
        for (w = 0; w < nwin; w++) {
            if (drop[w])              ndrop++;
            else if (!isnan(stt[w]))  srt[nleft++] = stt[w];
        }
        if (nleft == 0 && ndrop == nwin) {
            rc = fail_msg("drop= excludes every window");
            goto done;
        }
        if (nleft == 0) {
            rc = fail_msg("every window left has a nan statistic, so none "
                          "can be ranked");
            goto done;
        }
        qsort(srt, (size_t)nleft, sizeof *srt, cmp_double);
        level = percentile(srt, nleft, keep);
    }

    kept = 0;
    for (w = 0; w < nwin; w++)
        if (!drop[w] && stt[w] <= level) idx[kept++] = w;
    if (kept == 0) {
        double quiet = NAN;
        char   b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        for (w = 0; w < nwin; w++)
            if (isnan(quiet) || stt[w] < quiet) quiet = stt[w];
        fprintf(stderr, "winselect: no window has %s at or below %s; "
                "the quietest is %s\n", stalta ? "rms/lta" : "rms",
                num(b1, level), num(b2, quiet));
        rc = 1;
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("winselect", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("winselect"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("winselect", &e);
        goto done;
    }
    if (nd >= 3) {
        gb_axis ax3 = gb_axis_get(in, 3);

        ax3.n = kept;
        if (gb_axis_set(out, 3, ax3, &e) != 0) {
            rc = gbcli_fail("winselect", &e);
            goto done;
        }
    }
    for (w = 0; w < kept; w++) {
        const int64_t off = whole ? (int64_t)idx[w] * per : 0;

        if (spill != NULL) {
            if (fseeko(spill, (off_t)((int64_t)idx[w] * per * esz),
                       SEEK_SET) != 0 ||
                fread(dbl ? (void *)ddat : (void *)data, (size_t)esz,
                      (size_t)per, spill) != (size_t)per) {
                rc = fail_msg("cannot read the scratch file back");
                goto done;
            }
        } else if (!whole) {
            if (gb_seek(in, (int64_t)idx[w] * per, GB_SEEK_SET, &e) != 0) {
                rc = gbcli_fail("winselect", &e);
                goto done;
            }
            got = dbl ? gb_read_reals(in, ddat, (size_t)per, &e)
                      : gb_read_floats(in, data, (size_t)per, &e);
            if (got < 0) { rc = gbcli_fail("winselect", &e); goto done; }
            if (got < (ssize_t)per) {
                rc = fail_msg("the input ended early");
                goto done;
            }
        }
        if ((dbl ? gb_write_reals(out, ddat + off, (size_t)per, &e)
                 : gb_write_floats(out, data + off, (size_t)per, &e)) < 0) {
            rc = gbcli_fail("winselect", &e);
            goto done;
        }
    }

    if (kpath != NULL) {
        gb_axis axk;

        axk.n = kept; axk.d = 1.0; axk.o = 0.0;
        axk.label = "Window"; axk.unit = NULL;
        kout = gb_open_write(kpath, &e);
        if (kout == NULL) { rc = gbcli_fail("winselect", &e); goto done; }
        if (gbcli_stamp(kout, gb_tool_find("winselect"), &a, 1, &e) != 0 ||
            gb_format_set(kout, GB_NATIVE_INT, &e) != 0 ||
            gb_axis_set(kout, 1, axk, &e) != 0 ||
            gb_write_ints(kout, idx, (size_t)kept, &e) < 0) {
            rc = gbcli_fail("winselect", &e);
            goto done;
        }
    }
    if (nnan == 1)
        fprintf(stderr, "winselect: 1 window holds a sample that is not finite and was left "
                "out (window %d)\n", fnan);
    else if (nnan > 1)
        fprintf(stderr, "winselect: %d windows hold a sample that is not finite and were left "
                "out (the first is window %d)\n", nnan, fnan);

done:
    free(data);
    free(ddat);
    free(rms);
    free(srt);
    free(rmsf);
    free(stt);
    free(idx);
    free(drop);
    free(dropi);
    if (spill != NULL) fclose(spill);
    gb_close(in, &e);
    if (rc != 0) { gb_discard(out); gb_discard(rout); gb_discard(kout); }
    gb_close(rout, &e);
    gb_close(kout, &e);
    gb_close(df, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("winselect", &e);
    gbcli_free(&a);
    return rc;
}
