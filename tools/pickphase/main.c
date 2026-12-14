/* the pickphase tool: P onsets by the AIC of each trace around its STA/LTA trigger, written as the picks hypoloc reads.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
/* docs/specs/phase-picking-v1.md sect. 4. The trigger table is read
 * whole and its rows grouped by station; the record is then read one
 * trace at a time and every trigger of that trace picked; the events
 * with enough picks are numbered again and written in order. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <unistd.h>

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define PROG "pickphase"

/* the least window searched, in samples: the splits from 2 to n - 2
 * with one inside the two edges, which are no pick */
#define NMIN 7

static int fail_msg(const char *msg)
{
    fprintf(stderr, PROG ": %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static double now_s(void)
{
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + 1e-9 * (double)ts.tv_nsec;
}

/* the traces done: a line each under verbose=, one updating line when
 * stderr is a terminal, nothing otherwise (arraybeam's rule) */
static void progress(int mode, int64_t done, int64_t total, double t0)
{
    double now, left;

    if (mode == 0) return;
    now  = now_s();
    left = done > 0 ? (now - t0) * (double)(total - done) / (double)done : 0.0;
    fprintf(stderr, "%s" PROG ": %lld of %lld traces, %.0f s elapsed, about %.0f s left%s%s",
            mode == 2 ? "\r" : "", (long long)done, (long long)total, now - t0, left,
            mode == 2 ? "      " : "", (mode == 2 && done < total) ? "" : "\n");
    fflush(stderr);
}

/* the split of x (n samples) where the AIC is least (sect. 4 item 2):
 * aic(k) = k ln var(x[0..k-1]) + (n - k - 1) ln var(x[k..n-1]), each
 * part two samples or more, the variances by Welford's recurrence.
 * returns k, the first sample of the second part, or -1 for an edge
 * or a window with no variance. v is scratch of n doubles. */
static int aic_split(const double *x, int n, double *v)
{
    double mean = 0.0, m2 = 0.0, floor_v, best = HUGE_VAL;
    int    i, k, kbest = -1;

    for (i = 0; i < n; i++) {
        double d = x[i] - mean;

        mean += d / (double)(i + 1);
        m2   += d * (x[i] - mean);
        v[i]  = m2 / (double)(i + 1);        /* the variance of x[0..i] */
    }
    if (!(v[n - 1] > 0.0)) return -1;
    floor_v = 1e-12 * v[n - 1];
    mean = 0.0;
    m2   = 0.0;
    for (k = n - 1; k >= 2; k--) {
        int    m = n - k;                    /* the samples x[k..n-1] */
        double d = x[k] - mean;

        mean += d / (double)m;
        m2   += d * (x[k] - mean);
        if (m >= 2 && k <= n - 2) {
            double v1  = v[k - 1] > floor_v ? v[k - 1] : floor_v;
            double v2  = m2 / (double)m > floor_v ? m2 / (double)m : floor_v;
            double aic = (double)k * log(v1) + (double)(n - k - 1) * log(v2);

            if (aic <= best) {
                best  = aic;
                kbest = k;
            }
        }
    }
    if (kbest <= 2 || kbest >= n - 2) return -1;
    return kbest;
}

/* a table of n1 columns and n2 rows, axes without label, with the
 * record's epoch1 as record_epoch1 when it has one: a key bound to no
 * axis, since axis 1 of a table is its columns (sect. 2) */
static gb_file *open_table(const gb_args *a, const char *path, int n1, int n2, gb_format fmt,
                           const char *cols, const char *epoch, gb_error *e)
{
    gb_axis  ax = { 0, 1.0, 0.0, NULL, NULL };
    gb_error scratch;
    gb_file *f  = path ? gb_open_write(path, e) : gbcli_open_output(a, 1, e);

    if (f == NULL) return NULL;
    ax.n = n1;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) == 0 && gb_format_set(f, fmt, e) == 0 &&
        gb_axis_set(f, 1, ax, e) == 0) {
        ax.n = n2;
        if (gb_axis_set(f, 2, ax, e) == 0 && gb_put_string(f, PROG "_columns", cols, e) == 0 &&
            (epoch == NULL || gb_put_string(f, "record_epoch1", epoch, e) == 0))
            return f;
    }
    gb_error_clear(&scratch);
    gb_discard(f);
    gb_close(f, &scratch);
    return NULL;
}

/* an epoch<i> instant, YYYY-MM-DDTHH:MM:SS[.fffffffff]Z (rsf-v1.md),
 * as whole seconds from 1970 and nanoseconds; 0, or -1 when it is not
 * of that form. days from the civil date by the proleptic gregorian
 * count of whole years, months and days. */
static int parse_epoch(const char *v, long long *sec, long *nsec)
{
    int       y, mo, d, h, mi, se, k = 0, nd = 0;
    long      ns = 0;
    long long yy, era, doe, days;
    unsigned  yoe, doy;

    if (sscanf(v, "%4d-%2d-%2dT%2d:%2d:%2d%n", &y, &mo, &d, &h, &mi, &se, &k) != 6 || k != 19)
        return -1;
    v += k;
    if (*v == '.')
        for (v++; *v >= '0' && *v <= '9'; v++, nd++) {
            if (nd >= 9) return -1;
            ns = 10 * ns + (*v - '0');
        }
    if (strcmp(v, "Z") != 0 || mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 ||
        se > 60)
        return -1;
    for (; nd < 9; nd++) ns *= 10;
    yy   = (long long)y - (mo <= 2);
    era  = (yy >= 0 ? yy : yy - 399) / 400;
    yoe  = (unsigned)(yy - era * 400);
    doy  = (unsigned)((153 * (mo + (mo > 2 ? -3 : 9)) + 2) / 5 + d - 1);
    doe  = (long long)yoe * 365 + yoe / 4 - yoe / 100 + doy;
    days = era * 146097 + doe - 719468;
    *sec  = days * 86400 + h * 3600 + mi * 60 + se;
    *nsec = ns;
    return 0;
}

/* whether two epoch<i> values name one instant; text compared when
 * either is not of the form */
static int same_epoch(const char *a, const char *b)
{
    long long sa, sb;
    long      na, nb;

    if (parse_epoch(a, &sa, &na) != 0 || parse_epoch(b, &sb, &nb) != 0) return strcmp(a, b) == 0;
    return sa == sb && na == nb;
}

/* the first index at which two comma lists of ids differ, with the two
 * ids there, an empty one past the end of a list; -1 when they agree */
static int ids_differ(const char *a, const char *b, char *ia, char *ib, size_t len)
{
    int idx;

    for (idx = 0;; idx++) {
        size_t la = a ? strcspn(a, ",") : 0, lb = b ? strcspn(b, ",") : 0;

        if (a == NULL && b == NULL) return -1;
        if (a == NULL || b == NULL || la != lb || strncmp(a, b, la) != 0) {
            snprintf(ia, len, "%.*s", (int)la, a ? a : "");
            snprintf(ib, len, "%.*s", (int)lb, b ? b : "");
            return idx;
        }
        a = a[la] == ',' ? a + la + 1 : NULL;
        b = b[lb] == ',' ? b + lb + 1 : NULL;
    }
}

/* a whole number of the table at least 0 and below lim: 0, or 1 */
static int whole(double v, double lim)
{
    return v >= 0.0 && v < lim && v == floor(v);
}

int gb_tool_pickphase(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *tf = NULL, *out = NULL, *ef = NULL;
    double     *tab = NULL, *x = NULL, *v = NULL, *pick = NULL, *start = NULL;
    double     *prow = NULL, *erow = NULL;
    size_t     *bysta = NULL, *byev = NULL, *first = NULL, *efirst = NULL;
    int        *npk = NULL, *nst = NULL, *mark = NULL, *code = NULL;
    const char *tpath, *epath = NULL, *epoch = NULL, *ids = NULL, *tepoch, *tids;
    char        b1[GB_NUM_MAX], b2[GB_NUM_MAX], id1[64], id2[64];
    gb_axis     ax1;
    double      before, after, unc, t0;
    int64_t     ntr = 1, tr, nrow, r;
    int         n1, nb, na, nd, k, mode, nev = 0, nkeep = 0, dbl;
    long long   npick = 0, nedge = 0, nshort = 0, ndrop = 0;
    int         rc = 0;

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

    tpath  = gbcli_str  (&a, "trig", NULL);
    (void)   gbcli_str  (&a, "method", "aic");   /* the one method; the parser refuses another */
    before = gbcli_float(&a, "before", 1.0);
    after  = gbcli_float(&a, "after", 0.5);
    unc    = gbcli_float(&a, "unc", 0.05);
    if (tpath == NULL) {
        rc = fail_msg("trig= must be given, the trigger table of stalta trigout=");
        goto done;
    }
    if (!isfinite(before) || !isfinite(after)) {
        rc = fail_msg("before= and after= must be finite");
        goto done;
    }
    if (!(unc > 0.0) || !isfinite(unc)) {
        fprintf(stderr, PROG ": unc=%s must be positive and finite\n", num(b1, unc));
        rc = 1;
        goto done;
    }
    if (gbcli_output_named(&a, "eventsout", &epath, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }

    /* ---- the record's shape, then the trigger table against it ---- */
    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (!gb_get_string(in, "epoch1", &epoch)) epoch = NULL;
    if (!gb_get_string(in, "mseed_ids", &ids)) ids = NULL;
    nd  = gb_ndim(in);
    ax1 = gb_axis_get(in, 1);
    n1  = ax1.n;
    if (ax1.unit != NULL && ax1.unit[0] != '\0' && strcmp(ax1.unit, "s") != 0) {
        fprintf(stderr, PROG ": axis 1 is in unit1=\"%s\", not seconds; the picks and unc= "
                "need time in seconds, unit1=\"s\"\n", ax1.unit);
        rc = 1;
        goto done;
    }
    for (k = 3; k <= nd; k++)
        if (gb_axis_get(in, k).n > 1) {
            fprintf(stderr, PROG ": axis %d has %d indices; the record is time on axis 1 and "
                    "one trace per station on axis 2, nothing beyond\n", k, gb_axis_get(in, k).n);
            rc = 1;
            goto done;
        }
    if (nd >= 2) ntr = gb_axis_get(in, 2).n;
    if (!(ax1.d > 0.0)) {
        fprintf(stderr, PROG ": d1=%s must be positive, the sampling of the record\n",
                num(b1, ax1.d));
        rc = 1;
        goto done;
    }
    nb = (int)lround(fmax(fmin(before / ax1.d, (double)n1), -1.0));
    na = (int)lround(fmax(fmin(after / ax1.d, (double)n1), -1.0));
    if (nb < 3 || na < 3) {
        fprintf(stderr, PROG ": before=%s and after=%s must each span three samples of %s or "
                "more\n", num(b1, before), num(b2, after), num(b2, ax1.d));
        rc = 1;
        goto done;
    }

    tf = gb_open_read(tpath, &e);
    if (tf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(tf) == GB_REAL_NONE) {
        rc = gb_refuse_type(PROG, tf, NULL, GB_REAL_TAKES);
        goto done;
    }
    if (gb_axis_get(tf, 1).n != 4 || gb_size(tf) < 4) {
        rc = fail_msg("trig= must be n1 = 4 (event, station, begin, end), as stalta trigout= "
                      "writes it");
        goto done;
    }
    /* the trigger table against the record it was found on: the same
     * zero of axis 1 and the same stations in the same order, where
     * both say (sect. 2) */
    if (!gb_get_string(tf, "record_epoch1", &tepoch)) tepoch = NULL;
    if (!gb_get_string(tf, "record_mseed_ids", &tids)) tids = NULL;
    if (tepoch != NULL && epoch != NULL && !same_epoch(tepoch, epoch)) {
        fprintf(stderr, PROG ": trig= was found on a record whose epoch1 is %s, and this record's "
                "is %s, so its times would give wrong picks\n", tepoch, epoch);
        rc = 1;
        goto done;
    }
    if ((tepoch == NULL) != (epoch == NULL))
        fprintf(stderr, PROG ": %s, so whether trig= was found on this record's times is not "
                "checked\n", epoch ? "the record has epoch1 and trig= no record_epoch1"
                                    : "trig= has record_epoch1 and the record no epoch1");
    if (tids != NULL && ids != NULL) {
        int at = ids_differ(tids, ids, id1, id2, sizeof id1);

        if (at >= 0) {
            fprintf(stderr, PROG ": trig= was found on stations in another order than this "
                    "record's: trace %d is %s in its record_mseed_ids and %s in the record's "
                    "mseed_ids, so its picks would go to the wrong stations\n", at,
                    id1[0] ? id1 : "none", id2[0] ? id2 : "none");
            rc = 1;
            goto done;
        }
    }
    if ((tids == NULL) != (ids == NULL))
        fprintf(stderr, PROG ": %s, so the station order of trig= is not checked\n",
                ids ? "the record has mseed_ids and trig= no record_mseed_ids"
                    : "trig= has record_mseed_ids and the record no mseed_ids");
    nrow = gb_size(tf) / 4;
    tab  = malloc(4 * (size_t)nrow * sizeof *tab);
    if (tab == NULL) { rc = fail_msg("out of memory"); goto done; }
    if (gb_read_reals(tf, tab, 4 * (size_t)nrow, &e) < 4 * (ssize_t)nrow) {
        rc = gb_error_ok(&e) ? fail_msg("trig= ended early") : gbcli_fail(PROG, &e);
        goto done;
    }
    for (r = 0; r < nrow; r++) {
        const double *t = tab + 4 * r;

        if (!isfinite(t[0]) || !isfinite(t[1]) || !isfinite(t[2]) || !isfinite(t[3])) {
            fprintf(stderr, PROG ": trig= holds a value that is nan or inf, in row %lld\n",
                    (long long)r);
            rc = 1;
            goto done;
        }
        if (!whole(t[0], 2147483647.0)) {
            fprintf(stderr, PROG ": trig= row %lld names event %s, not a whole number of 0 or "
                    "more\n", (long long)r, num(b1, t[0]));
            rc = 1;
            goto done;
        }
        if (!whole(t[1], (double)ntr)) {
            fprintf(stderr, PROG ": trig= row %lld names station %s, not a trace of the %lld "
                    "of the record\n", (long long)r, num(b1, t[1]), (long long)ntr);
            rc = 1;
            goto done;
        }
        if ((int)t[0] + 1 > nev) nev = (int)t[0] + 1;
    }

    /* the rows by station (a counting sort), so each trace is read once */
    first = calloc((size_t)ntr + 1, sizeof *first);
    bysta = malloc((size_t)nrow * sizeof *bysta);
    pick  = malloc((size_t)nrow * sizeof *pick);
    code  = malloc((size_t)nrow * sizeof *code);
    x     = malloc((size_t)n1 * sizeof *x);
    v     = malloc((size_t)(nb + na + 1) * sizeof *v);
    if (first == NULL || bysta == NULL || pick == NULL || code == NULL || x == NULL || v == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (r = 0; r < nrow; r++) first[(size_t)tab[4 * r + 1] + 1]++;
    for (tr = 0; tr < ntr; tr++) first[tr + 1] += first[tr];
    {
        size_t *at = malloc(((size_t)ntr + 1) * sizeof *at);

        if (at == NULL) { rc = fail_msg("out of memory"); goto done; }
        memcpy(at, first, ((size_t)ntr + 1) * sizeof *at);
        for (r = 0; r < nrow; r++) bysta[at[(size_t)tab[4 * r + 1]]++] = (size_t)r;
        free(at);
    }

    /* ---- the picks, one trace at a time (sect. 4 items 1 to 3) ---- */
    mode = a.verbose ? 1 : (isatty(2) ? 2 : 0);
    t0   = now_s();
    progress(mode, 0, ntr, t0);
    for (tr = 0; tr < ntr; tr++) {
        ssize_t got = gb_read_reals(in, x, (size_t)n1, &e);
        size_t  q;

        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (got < (ssize_t)n1) { rc = fail_msg("the input ended early"); goto done; }
        for (q = first[tr]; q < first[tr + 1]; q++) {
            size_t row = bysta[q];
            double at  = (tab[4 * row + 2] - ax1.o) / ax1.d;
            long   ion, i0, i1;
            int    n, ks;

            if (at < -(double)nb - 1.0 || at > (double)n1 + (double)na + 1.0) {
                code[row] = 2;
                continue;
            }
            ion = lround(at);
            i0  = ion - nb;
            i1  = ion + na;
            if (i0 < 0) i0 = 0;
            if (i1 > (long)n1 - 1) i1 = (long)n1 - 1;
            n = i1 >= i0 ? (int)(i1 - i0 + 1) : 0;
            for (k = 0; k < n; k++)
                if (!isfinite(x[i0 + k])) {
                    fprintf(stderr, PROG ": trace %lld holds a sample that is nan or inf, at "
                            "time %s\n", (long long)tr, num(b1, ax1.o + (double)(i0 + k) * ax1.d));
                    rc = 1;
                    goto done;
                }
            if (n < NMIN) {
                code[row] = 2;
                continue;
            }
            ks = aic_split(x + i0, n, v);
            if (ks < 0) {
                code[row] = 1;
                continue;
            }
            code[row] = 0;
            pick[row] = gb_snap(ax1.o + (double)(i0 + ks) * ax1.d);
        }
        if (mode == 1 || (tr + 1) % 64 == 0 || tr + 1 == ntr) progress(mode, tr + 1, ntr, t0);
    }

    /* ---- the events: their start, their picks and stations (sect. 4 item 4) ---- */
    start  = malloc((size_t)nev * sizeof *start);
    npk    = calloc((size_t)nev, sizeof *npk);
    nst    = calloc((size_t)nev, sizeof *nst);
    mark   = calloc((size_t)ntr, sizeof *mark);
    efirst = calloc((size_t)nev + 1, sizeof *efirst);
    byev   = malloc((size_t)nrow * sizeof *byev);
    if (start == NULL || npk == NULL || nst == NULL || mark == NULL || efirst == NULL ||
        byev == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (k = 0; k < nev; k++) start[k] = HUGE_VAL;
    for (r = 0; r < nrow; r++) {
        int ev = (int)tab[4 * r];

        if (tab[4 * r + 2] < start[ev]) start[ev] = tab[4 * r + 2];
        efirst[ev + 1]++;
        if (code[r] == 1) nedge++;
        if (code[r] == 2) nshort++;
    }
    for (k = 0; k < nev; k++) efirst[k + 1] += efirst[k];
    {
        size_t *at = malloc(((size_t)nev + 1) * sizeof *at);

        if (at == NULL) { rc = fail_msg("out of memory"); goto done; }
        memcpy(at, efirst, ((size_t)nev + 1) * sizeof *at);
        for (r = 0; r < nrow; r++) byev[at[(size_t)tab[4 * r]]++] = (size_t)r;
        free(at);
    }
    for (k = 0; k < nev; k++) {
        size_t q;

        for (q = efirst[k]; q < efirst[k + 1]; q++) {
            size_t row = byev[q];
            int    s   = (int)tab[4 * row + 1];

            if (code[row] != 0) continue;
            npk[k]++;
            if (mark[s] != k + 1) {
                mark[s] = k + 1;
                nst[k]++;
            }
        }
        if (npk[k] >= 4 && nst[k] >= 3) {
            nkeep++;
            npick += npk[k];
        } else if (efirst[k + 1] > efirst[k]) {
            ndrop++;
        }
    }
    if (nkeep == 0) {
        fprintf(stderr, PROG ": no event has four picks at three stations or more, what "
                "hypoloc locates from: %lld triggers, %lld picks at the edge of their window, "
                "%lld windows too short or flat\n", (long long)nrow, nedge, nshort);
        rc = 1;
        goto done;
    }

    /* ---- the writes ---- */
    prow = malloc(5 * (size_t)npick * sizeof *prow);
    erow = malloc(3 * (size_t)nkeep * sizeof *erow);
    if (prow == NULL || erow == NULL) { rc = fail_msg("out of memory"); goto done; }
    {
        size_t p = 0, w = 0, q;
        int    ek = 0;

        for (k = 0; k < nev; k++) {
            if (!(npk[k] >= 4 && nst[k] >= 3)) continue;
            for (q = efirst[k]; q < efirst[k + 1]; q++) {
                size_t row = byev[q];

                if (code[row] != 0) continue;
                prow[5 * p]     = (double)ek;
                prow[5 * p + 1] = tab[4 * row + 1];
                prow[5 * p + 2] = 0.0;
                prow[5 * p + 3] = gb_snap(pick[row] - start[k]);
                prow[5 * p + 4] = unc;
                p++;
            }
            erow[3 * w]     = (double)k;
            erow[3 * w + 1] = start[k];
            erow[3 * w + 2] = (double)npk[k];
            w++;
            ek++;
        }
    }
    out = open_table(&a, NULL, 5, (int)npick, dbl ? GB_NATIVE_DOUBLE : GB_NATIVE_FLOAT,
                     "event,station,phase,time,unc", epoch, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_write_reals(out, prow, 5 * (size_t)npick, &e) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (epath != NULL) {
        ef = open_table(&a, epath, 3, nkeep, GB_NATIVE_DOUBLE, "event,start,picks", epoch, &e);
        if (ef == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        if (gb_write_doubles(ef, erow, 3 * (size_t)nkeep, &e) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    fprintf(stderr, PROG ": %lld picks of %d event%s written, from %lld triggers: %lld at the "
            "edge of their window, %lld in a window too short or flat; %lld event%s with fewer "
            "than four picks at three stations left out, %.1f s\n", npick, nkeep,
            nkeep == 1 ? "" : "s", (long long)nrow, nedge, nshort, ndrop, ndrop == 1 ? "" : "s",
            now_s() - t0);

done:
    free(tab);
    free(x);
    free(v);
    free(pick);
    free(start);
    free(prow);
    free(erow);
    free(bysta);
    free(byev);
    free(first);
    free(efirst);
    free(npk);
    free(nst);
    free(mark);
    free(code);
    gb_close(in, &e);
    gb_close(tf, &e);
    if (rc != 0) {
        gb_discard(out);
        gb_discard(ef);
    }
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(ef, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
