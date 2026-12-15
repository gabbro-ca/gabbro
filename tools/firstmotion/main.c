/* the firstmotion tool: Blast labels for picked events by the first motion of each P pick, up or down.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  the first motion of an explosion after Stein and
 *             Wysession (2003), An Introduction to Seismology,
 *             Earthquakes, and Earth Structure, Blackwell; the SEG
 *             sense of an upward motion after Thigpen, Dalby and
 *             Landrum (1975), Geophysics 40:694-699,
 *             doi:10.1190/1.1440562.
 */
/* docs/specs/blast-labels-v1.md sect. 2 and 3. The events and the
 * picks are read whole and the P picks grouped by station; the record
 * is then read one trace at a time and the first motion of every P
 * pick on it found; each event is labelled from the counts of its
 * picks, and the labels and the first motions are written in order. */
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

#define PROG "firstmotion"

/* the refusal of a missing or bad up=, word for word (sect. 3) */
#define UP_LINE "up= must be given: up=1 when a positive sample is upward ground motion, " \
                "up=-1 when it is downward; \"Which sign is up\" in the manual says how to " \
                "tell from StationXML, SAC, the SEG standard or an event of known first motion"

/* the least noise window, in samples (sect. 2) */
#define NNOISE 3

/* why a pick has no first motion */
enum { WHY_NONE = 1, WHY_NOISE = 2, WHY_OUTSIDE = 3, WHY_NAN = 4 };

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
 * stderr is a terminal, nothing otherwise (pickphase's rule) */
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

/* the samples len seconds span at d1, in whole samples: a millionth of
 * a sample short counts whole, as stalta counts win=; at most lim */
static long span(double len, double d1, long lim)
{
    double k = floor(fmin(len / d1 + 1e-6, (double)lim));

    return k > 0.0 ? (long)k : 0;
}

/* the first motion of the pick at sample j of x, n1 samples (sect. 2):
 * the noise sigma is the rms of the nb samples before j, and the motion
 * the sign of the first of the na samples from j on whose magnitude is
 * at least snr times sigma, with its magnitude over sigma in *ratio.
 * 0 when there is none, the reason in *why. */
static int first_motion(const double *x, long n1, long j, long nb, long na, double snr,
                        double *ratio, int *why)
{
    long   i, i0 = j - nb > 0 ? j - nb : 0, i1 = j + na < n1 ? j + na : n1;
    double ss = 0.0, sigma, thr;

    *ratio = 0.0;
    if (j < 0 || j >= n1) {
        *why = WHY_OUTSIDE;
        return 0;
    }
    if (j - i0 < NNOISE) {
        *why = WHY_NOISE;
        return 0;
    }
    for (i = i0; i < j; i++) {
        if (!isfinite(x[i])) {
            *why = WHY_NAN;
            return 0;
        }
        ss += x[i] * x[i];
    }
    sigma = sqrt(ss / (double)(j - i0));
    if (!(sigma > 0.0)) {
        *why = WHY_NOISE;
        return 0;
    }
    thr = snr * sigma;
    for (i = j; i < i1; i++) {
        if (!isfinite(x[i])) {
            *why = WHY_NAN;
            return 0;
        }
        if (fabs(x[i]) >= thr) {
            *ratio = fabs(x[i]) / sigma;
            return x[i] > 0.0 ? 1 : -1;
        }
    }
    *why = WHY_NONE;
    return 0;
}

/* a table of n1 columns and n2 rows, axes without label, its columns
 * named under key, with record_epoch1 when an input binds it: a key
 * bound to no axis, since axis 1 of a table is its columns (pickphase's
 * tables, phase-picking-v1.md sect. 2) */
static gb_file *open_table(const gb_args *a, const char *path, int n1, int n2, const char *key,
                           const char *cols, const char *epoch, gb_error *e)
{
    gb_axis  ax = { 0, 1.0, 0.0, NULL, NULL };
    gb_error scratch;
    gb_file *f  = path ? gb_open_write(path, e) : gbcli_open_output(a, 1, e);

    if (f == NULL) return NULL;
    ax.n = n1;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) == 0 &&
        gb_format_set(f, GB_NATIVE_DOUBLE, e) == 0 && gb_axis_set(f, 1, ax, e) == 0) {
        ax.n = n2;
        if (gb_axis_set(f, 2, ax, e) == 0 && gb_put_string(f, key, cols, e) == 0 &&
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
 * of that form. pickphase's rule: days from the civil date by the
 * proleptic gregorian count of whole years, months and days. */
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

/* a table against the record, as pickphase holds trig= to its record
 * (phase-picking-v1.md sect. 2): a record_epoch1 that names another
 * instant than the record's epoch1, or a record_mseed_ids other than
 * its mseed_ids, is refused, both named. where only one of the two
 * binds the instant (times true) or names the stations (stations
 * true), a line says it is not checked. 0, or 1 when refused. */
static int hold_table(const gb_file *t, const char *name, const char *epoch, const char *ids,
                      int times, int stations)
{
    const char *tepoch, *tids;
    char        id1[64], id2[64];

    if (!gb_get_string(t, "record_epoch1", &tepoch)) tepoch = NULL;
    if (!gb_get_string(t, "record_mseed_ids", &tids)) tids = NULL;
    if (tepoch != NULL && epoch != NULL && !same_epoch(tepoch, epoch)) {
        fprintf(stderr, PROG ": %s= was made on a record whose epoch1 is %s, and this record's "
                "is %s, so its times would give wrong first motions\n", name, tepoch, epoch);
        return 1;
    }
    if (times && tepoch == NULL && epoch != NULL)
        fprintf(stderr, PROG ": the record has epoch1 and %s= no record_epoch1, so whether %s= "
                "was made on this record's times is not checked\n", name, name);
    if (times && tepoch != NULL && epoch == NULL)
        fprintf(stderr, PROG ": %s= has record_epoch1 and the record no epoch1, so whether %s= "
                "was made on this record's times is not checked\n", name, name);
    if (tids != NULL && ids != NULL) {
        int at = ids_differ(tids, ids, id1, id2, sizeof id1);

        if (at >= 0) {
            fprintf(stderr, PROG ": %s= was made on stations in another order than this "
                    "record's: trace %d is %s in its record_mseed_ids and %s in the record's "
                    "mseed_ids, so its first motions would be read at the wrong stations\n", name,
                    at, id1[0] ? id1 : "none", id2[0] ? id2 : "none");
            return 1;
        }
    }
    if (stations && tids == NULL && ids != NULL)
        fprintf(stderr, PROG ": the record has mseed_ids and %s= no record_mseed_ids, so the "
                "station order of %s= is not checked\n", name, name);
    if (stations && tids != NULL && ids == NULL)
        fprintf(stderr, PROG ": %s= has record_mseed_ids and the record no mseed_ids, so the "
                "station order of %s= is not checked\n", name, name);
    return 0;
}

/* a table of n columns, read whole: refused unless it is float or
 * double of n1 = n and one row or more, and its columns are not those
 * a key of pickphase or stalta names for another table. *rows, and
 * the values in *tab, or 1 refused */
static int read_table(const char *path, const char *name, int n, const char *cols,
                      const char *layout, gb_file **f, double **tab, int64_t *rows, gb_error *e)
{
    const char *pc, *sc;

    *f = gb_open_read(path, e);
    if (*f == NULL) return gbcli_fail(PROG, e);
    if (gb_real_kind(*f) == GB_REAL_NONE) return gb_refuse_type(PROG, *f, NULL, GB_REAL_TAKES);
    if (gb_axis_get(*f, 1).n != n || gb_size(*f) < n) {
        fprintf(stderr, PROG ": %s= must be n1 = %d (%s), as pickphase writes it\n", name, n,
                layout);
        return 1;
    }
    if (!gb_get_string(*f, "pickphase_columns", &pc)) pc = NULL;
    if (!gb_get_string(*f, "stalta_columns", &sc)) sc = NULL;
    if ((pc != NULL && strcmp(pc, cols) != 0) || sc != NULL) {
        fprintf(stderr, PROG ": %s= is a table of %s_columns=%s, not the %s pickphase writes, "
                "n1 = %d (%s)\n", name, pc ? "pickphase" : "stalta", pc ? pc : sc, name, n,
                layout);
        return 1;
    }
    *rows = gb_size(*f) / n;
    if (*rows > 2147483647 / n) return fail_msg("a table holds more rows than this tool counts");
    *tab = malloc((size_t)n * (size_t)*rows * sizeof **tab);
    if (*tab == NULL) return fail_msg("out of memory");
    if (gb_read_reals(*f, *tab, (size_t)n * (size_t)*rows, e) < (ssize_t)n * (ssize_t)*rows) {
        if (gb_error_ok(e)) fprintf(stderr, PROG ": %s= ended early\n", name);
        else                (void)gbcli_fail(PROG, e);
        return 1;
    }
    return 0;
}

/* a whole number of the table at least 0 and below lim: 0, or 1 */
static int whole(double v, double lim)
{
    return v >= 0.0 && v < lim && v == floor(v);
}

int gb_tool_firstmotion(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *pf = NULL, *ef = NULL, *out = NULL, *of = NULL;
    double     *ptab = NULL, *etab = NULL, *x = NULL, *ratio = NULL, *lrow = NULL, *orow = NULL;
    size_t     *bysta = NULL, *first = NULL;
    int        *motion = NULL, *why = NULL, *nup = NULL, *ndown = NULL;
    const char *up_s, *ppath, *epath, *opath = NULL, *epoch = NULL, *ids = NULL, *oepoch;
    char        b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];
    gb_axis     ax1;
    double      before, after, snr, frac, t_run, t0, lo, hi;
    int64_t     ntr = 1, tr, np = 0, nev = 0, r, k;
    long        n1, nb, na;
    int         up = 0, nmin, nd, mode, rc = 0;
    long long   np0 = 0, nother = 0, nmot = 0, nu = 0, ndn = 0, cnt[5] = { 0, 0, 0, 0, 0 };
    long long   nblast = 0, nnot = 0, nunk = 0;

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

    /* ---- the parameters (sect. 3): up= first, and no default ---- */
    t_run = now_s();
    up_s  = gbcli_str(&a, "up", NULL);
    if (up_s == NULL || !gb_parse_int(up_s, &up) || (up != 1 && up != -1)) {
        rc = fail_msg(UP_LINE);
        goto done;
    }
    ppath  = gbcli_str  (&a, "picks", NULL);
    epath  = gbcli_str  (&a, "events", NULL);
    before = gbcli_float(&a, "before", 0.5);
    after  = gbcli_float(&a, "after", 0.05);
    snr    = gbcli_float(&a, "snr", 3.0);
    nmin   = gbcli_int  (&a, "nmin", 8);
    frac   = gbcli_float(&a, "frac", 0.9);
    if (ppath == NULL) {
        rc = fail_msg("picks= must be given, the picks pickphase writes");
        goto done;
    }
    if (epath == NULL) {
        rc = fail_msg("events= must be given, the events pickphase eventsout= writes");
        goto done;
    }
    if (!(before > 0.0) || !isfinite(before) || !(after > 0.0) || !isfinite(after)) {
        fprintf(stderr, PROG ": before=%s and after=%s must each be positive and finite\n",
                num(b1, before), num(b2, after));
        rc = 1;
        goto done;
    }
    if (!(snr > 0.0) || !isfinite(snr)) {
        fprintf(stderr, PROG ": snr=%s must be positive and finite\n", num(b1, snr));
        rc = 1;
        goto done;
    }
    if (nmin < 1) {
        fprintf(stderr, PROG ": nmin=%d must be 1 or more, the first motions an event needs\n",
                nmin);
        rc = 1;
        goto done;
    }
    if (!(frac > 0.5 && frac <= 1.0)) {
        fprintf(stderr, PROG ": frac=%s must be above 0.5 and at most 1, the fraction of upward "
                "first motions a blast needs\n", num(b1, frac));
        rc = 1;
        goto done;
    }
    if (gbcli_output_named(&a, "polout", &opath, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }

    /* ---- the record's shape, as pickphase reads it ---- */
    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        goto done;
    }
    if (!gb_get_string(in, "epoch1", &epoch)) epoch = NULL;
    if (!gb_get_string(in, "mseed_ids", &ids)) ids = NULL;
    nd  = gb_ndim(in);
    ax1 = gb_axis_get(in, 1);
    n1  = ax1.n;
    if (ax1.unit != NULL && ax1.unit[0] != '\0' && strcmp(ax1.unit, "s") != 0) {
        fprintf(stderr, PROG ": axis 1 is in unit1=\"%s\", not seconds; before=, after= and the "
                "picks need time in seconds, unit1=\"s\"\n", ax1.unit);
        rc = 1;
        goto done;
    }
    for (k = 3; k <= nd; k++)
        if (gb_axis_get(in, (int)k).n > 1) {
            fprintf(stderr, PROG ": axis %d has %d indices; the record is time on axis 1 and "
                    "one trace per station on axis 2, nothing beyond\n", (int)k,
                    gb_axis_get(in, (int)k).n);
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
    nb = span(before, ax1.d, n1 + 1);
    na = span(after, ax1.d, n1 + 1);
    if (na < 1) {
        fprintf(stderr, PROG ": after=%s is shorter than one sample of %s; the first motion is "
                "searched for in the samples it spans from each pick\n", num(b1, after),
                num(b2, ax1.d));
        rc = 1;
        goto done;
    }
    if (nb < NNOISE)
        fprintf(stderr, PROG ": before=%s spans fewer than three samples of %s, so no pick has a "
                "noise window and every event is unknown\n", num(b1, before), num(b2, ax1.d));

    /* ---- the events, then the picks, each against the record ---- */
    if ((rc = read_table(epath, "events", 3, "event,start,picks", "event, start, picks", &ef,
                         &etab, &nev, &e)) != 0)
        goto done;
    if ((rc = hold_table(ef, "events", epoch, ids, 1, 0)) != 0) goto done;
    lo = ax1.o - 0.5 * ax1.d;
    hi = ax1.o + ((double)n1 - 0.5) * ax1.d;
    for (r = 0; r < nev; r++) {
        const double *t = etab + 3 * r;

        if (!isfinite(t[0]) || !isfinite(t[1]) || !isfinite(t[2])) {
            fprintf(stderr, PROG ": events= holds a value that is nan or inf, in row %lld\n",
                    (long long)r);
            rc = 1;
            goto done;
        }
        if (!whole(t[0], 2147483647.0)) {
            fprintf(stderr, PROG ": events= row %lld names event %s, not a whole number of 0 or "
                    "more\n", (long long)r, num(b1, t[0]));
            rc = 1;
            goto done;
        }
        if (t[1] < lo || t[1] > hi) {
            fprintf(stderr, PROG ": events= row %lld starts at %s, which the record does not "
                    "hold: its axis 1 runs from %s to %s\n", (long long)r, num(b1, t[1]),
                    num(b2, ax1.o), num(b3, gb_snap(ax1.o + (double)(n1 - 1) * ax1.d)));
            rc = 1;
            goto done;
        }
    }
    if ((rc = read_table(ppath, "picks", 5, "event,station,phase,time,unc",
                         "event, station, phase, time, unc", &pf, &ptab, &np, &e)) != 0)
        goto done;
    if ((rc = hold_table(pf, "picks", epoch, ids, 0, 1)) != 0) goto done;
    for (r = 0; r < np; r++) {
        const double *t = ptab + 5 * r;

        if (!isfinite(t[0]) || !isfinite(t[1]) || !isfinite(t[2]) || !isfinite(t[3]) ||
            !isfinite(t[4])) {
            fprintf(stderr, PROG ": picks= holds a value that is nan or inf, in row %lld\n",
                    (long long)r);
            rc = 1;
            goto done;
        }
        if (!whole(t[0], (double)nev)) {
            fprintf(stderr, PROG ": picks= row %lld names event %s, not a row of the %lld of "
                    "events=\n", (long long)r, num(b1, t[0]), (long long)nev);
            rc = 1;
            goto done;
        }
        if (!whole(t[1], (double)ntr)) {
            fprintf(stderr, PROG ": picks= row %lld names station %s, not a trace of the %lld "
                    "of the record\n", (long long)r, num(b1, t[1]), (long long)ntr);
            rc = 1;
            goto done;
        }
        if (t[2] == 0.0) np0++;
        else             nother++;
    }

    /* the P picks by station (a counting sort), so each trace is read once */
    first  = calloc((size_t)ntr + 1, sizeof *first);
    bysta  = malloc(((size_t)np0 + 1) * sizeof *bysta);
    motion = calloc((size_t)np + 1, sizeof *motion);
    why    = calloc((size_t)np + 1, sizeof *why);
    ratio  = calloc((size_t)np + 1, sizeof *ratio);
    x      = malloc(((size_t)n1 + 1) * sizeof *x);
    if (first == NULL || bysta == NULL || motion == NULL || why == NULL || ratio == NULL ||
        x == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (r = 0; r < np; r++)
        if (ptab[5 * r + 2] == 0.0) first[(size_t)ptab[5 * r + 1] + 1]++;
    for (tr = 0; tr < ntr; tr++) first[tr + 1] += first[tr];
    {
        size_t *at = malloc(((size_t)ntr + 1) * sizeof *at);

        if (at == NULL) { rc = fail_msg("out of memory"); goto done; }
        memcpy(at, first, ((size_t)ntr + 1) * sizeof *at);
        for (r = 0; r < np; r++)
            if (ptab[5 * r + 2] == 0.0) bysta[at[(size_t)ptab[5 * r + 1]]++] = (size_t)r;
        free(at);
    }

    /* ---- the first motions, one trace at a time (sect. 2) ---- */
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
            double tp  = etab[3 * (size_t)ptab[5 * row] + 1] + ptab[5 * row + 3];
            double at  = (tp - ax1.o) / ax1.d;
            long   j;

            if (!(at > -(double)nb - 2.0 && at < (double)n1 + 2.0)) {
                why[row] = WHY_OUTSIDE;
                continue;
            }
            j           = lround(at);
            motion[row] = up * first_motion(x, n1, j, nb, na, snr, &ratio[row], &why[row]);
        }
        if (mode == 1 || (tr + 1) % 64 == 0 || tr + 1 == ntr) progress(mode, tr + 1, ntr, t0);
    }

    /* ---- the labels (sect. 2), then the writes ---- */
    nup   = calloc((size_t)nev, sizeof *nup);
    ndown = calloc((size_t)nev, sizeof *ndown);
    lrow  = malloc(6 * (size_t)nev * sizeof *lrow);
    orow  = malloc(4 * ((size_t)np0 + 1) * sizeof *orow);
    if (nup == NULL || ndown == NULL || lrow == NULL || orow == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    {
        size_t w = 0;

        for (r = 0; r < np; r++) {
            const double *t = ptab + 5 * r;

            if (t[2] != 0.0) continue;
            if (motion[r] == 1)       nup[(size_t)t[0]]++;
            else if (motion[r] == -1) ndown[(size_t)t[0]]++;
            else                      cnt[why[r]]++;
            orow[4 * w]     = t[0];
            orow[4 * w + 1] = t[1];
            orow[4 * w + 2] = (double)motion[r];
            orow[4 * w + 3] = ratio[r];
            w++;
        }
    }
    for (k = 0; k < nev; k++) {
        int    n   = nup[k] + ndown[k];
        double f   = n > 0 ? (double)nup[k] / (double)n : NAN;
        double lab = n < nmin ? -1.0 : (f >= frac ? 1.0 : 0.0);

        lrow[6 * k]     = (double)k;
        lrow[6 * k + 1] = etab[3 * k + 1];
        lrow[6 * k + 2] = lab;
        lrow[6 * k + 3] = (double)nup[k];
        lrow[6 * k + 4] = (double)ndown[k];
        lrow[6 * k + 5] = f;
        nu  += nup[k];
        ndn += ndown[k];
        if (lab > 0.0)       nblast++;
        else if (lab == 0.0) nnot++;
        else                 nunk++;
    }
    nmot = nu + ndn;

    /* the instant of axis 1's zero, from whichever input binds it */
    oepoch = epoch;
    if (oepoch == NULL && !gb_get_string(ef, "record_epoch1", &oepoch)) oepoch = NULL;
    if (oepoch == NULL && !gb_get_string(pf, "record_epoch1", &oepoch)) oepoch = NULL;
    out = open_table(&a, NULL, 6, (int)nev, PROG "_columns", "event,start,label,up,down,frac",
                     oepoch, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_write_doubles(out, lrow, 6 * (size_t)nev, &e) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (opath != NULL) {
        of = open_table(&a, opath, 4, (int)np0, PROG "_polcolumns", "event,station,motion,ratio",
                        oepoch, &e);
        if (of == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        if (gb_write_doubles(of, orow, 4 * (size_t)np0, &e) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    fprintf(stderr, PROG ": %lld event%s labelled, %lld blast%s, %lld not %s and %lld unknown; "
            "%lld of %lld P picks with a first motion, %lld up and %lld down, and of the rest "
            "%lld with no sample at snr= times the noise, %lld with a noise window under three "
            "samples or of zeros, %lld outside the record and %lld at a sample that is nan or "
            "inf; %lld pick%s of other phases passed over, %.1f s\n", (long long)nev,
            nev == 1 ? "" : "s", nblast, nblast == 1 ? "" : "s", nnot,
            nnot == 1 ? "a blast" : "blasts", nunk, nmot, np0, nu, ndn, cnt[WHY_NONE],
            cnt[WHY_NOISE], cnt[WHY_OUTSIDE], cnt[WHY_NAN], nother, nother == 1 ? "" : "s",
            now_s() - t_run);

done:
    free(ptab);
    free(etab);
    free(x);
    free(ratio);
    free(lrow);
    free(orow);
    free(bysta);
    free(first);
    free(motion);
    free(why);
    free(nup);
    free(ndown);
    gb_close(in, &e);
    gb_close(pf, &e);
    gb_close(ef, &e);
    if (rc != 0) {
        gb_discard(out);
        gb_discard(of);
    }
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(of, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
