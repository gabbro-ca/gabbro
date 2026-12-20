/* the stalta tool: Events on a continuous record by a recursive STA/LTA trigger on each trace and a coincidence count across stations.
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
/* docs/specs/phase-picking-v1.md sect. 3. Each trace is read, its
 * recursive averages run and its triggers kept; the triggers of every
 * trace are then sorted by the time they began and swept once for the
 * coincidences that declare the events. */
#include <limits.h>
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

#define PROG "stalta"

typedef struct {
    int     sta;            /* the trace, the station index */
    int64_t ion;            /* the sample where the ratio reached on= */
    int64_t ioff;           /* the sample where it fell below off= */
    double  on;             /* their times on axis 1 */
    double  off;
} trig_t;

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

/* one more trigger on the growing list, from samples ion to ioff of
 * trace sta; -1 when memory runs out */
static int push_trig(trig_t **list, size_t *n, size_t *cap, int sta, int64_t ion, int64_t ioff,
                     double o1, double d1)
{
    if (*n == *cap) {
        size_t  nc  = *cap ? 2 * *cap : 256;
        trig_t *grw = realloc(*list, nc * sizeof *grw);

        if (grw == NULL) return -1;
        *list = grw;
        *cap  = nc;
    }
    (*list)[*n].sta  = sta;
    (*list)[*n].ion  = ion;
    (*list)[*n].ioff = ioff;
    (*list)[*n].on   = gb_snap(o1 + (double)ion * d1);
    (*list)[*n].off  = gb_snap(o1 + (double)ioff * d1);
    (*n)++;
    return 0;
}

/* the mean square of the min(nl, n - i0) samples of x from i0, where
 * both averages start: at the first sample of a trace and at the first
 * after a gap (sect. 3 items 1 and 2) */
static double mean_square(const double *x, int i0, int n, int nl)
{
    double ms = 0.0;
    int    i, m = nl < n - i0 ? nl : n - i0;

    for (i = i0; i < i0 + m; i++) ms += x[i] * x[i];
    return ms / (double)m;
}

/* the ratio of the recursive averages of x (n samples) into r, and the
 * triggers of the trace appended to the list (sect. 3 items 1 and 2).
 * a gap is a run of ns exact zeros or more: at the first sample after
 * it the averages start again as at the first sample of the trace, a
 * trigger still on ends on the gap's last sample, and no trigger
 * begins within nl samples of the start, which is from. once the
 * ratio of a trigger has fallen below on=, a sample where the short
 * average reaches on= times its own value ns samples before ends the
 * trigger on the sample before and begins a new one, so a later event
 * inside a long trigger has its own (sect. 3 item 2). sh holds the
 * short average of every sample. */
static int trace_triggers(const double *x, int n, int ns, int nl, double on, double off,
                          double o1, double d1, int sta, double *r, double *sh,
                          trig_t **list, size_t *nlist, size_t *cap)
{
    double s, l;
    int    i, live = 0, i_on = 0, from = 0, zeros = 0, armed = 0;

    s = mean_square(x, 0, n, nl);
    l = s;
    for (i = 0; i < n; i++) {
        double e = x[i] * x[i];

        if (x[i] != 0.0 && zeros >= ns) {
            if (live && push_trig(list, nlist, cap, sta, i_on, i - 1, o1, d1) != 0) return -1;
            live = 0;
            s    = mean_square(x, i, n, nl);
            l    = s;
            from = i;
        }
        zeros = x[i] == 0.0 ? zeros + 1 : 0;
        s += (e - s) / (double)ns;
        l += (e - l) / (double)nl;
        r[i]  = l > 0.0 ? s / l : 0.0;
        sh[i] = s;
        if (i - from < nl) continue;
        if (!live && r[i] >= on) {
            live  = 1;
            i_on  = i;
            armed = 0;
        } else if (live && r[i] < off) {
            live = 0;
            if (push_trig(list, nlist, cap, sta, i_on, i, o1, d1) != 0) return -1;
        } else if (live && !armed) {
            armed = r[i] < on;
        } else if (live && i - ns >= i_on && s >= on * sh[i - ns]) {
            if (push_trig(list, nlist, cap, sta, i_on, i - 1, o1, d1) != 0) return -1;
            i_on  = i;
            armed = 0;
        }
    }
    if (live && push_trig(list, nlist, cap, sta, i_on, n - 1, o1, d1) != 0) return -1;
    return 0;
}

static int by_on(const void *pa, const void *pb)
{
    const trig_t *p = pa, *q = pb;

    if (p->ion < q->ion) return -1;
    if (p->ion > q->ion) return 1;
    return (p->sta > q->sta) - (p->sta < q->sta);
}

static int by_sample(const void *pa, const void *pb)
{
    int64_t p = *(const int64_t *)pa, q = *(const int64_t *)pb;

    return (p > q) - (p < q);
}

/* a double table of n1 columns and n2 rows, axes without label, with
 * the record's epoch1 as record_epoch1 and its mseed_ids as
 * record_mseed_ids when it has them: keys bound to no axis, since axis
 * 1 of a table is its columns and axis 2 its rows (sect. 2) */
static gb_file *open_table(const gb_args *a, const char *path, int named, int n1, int n2,
                           const char *cols, const char *epoch, const char *ids, int coin,
                           gb_error *e)
{
    gb_axis  ax = { 0, 1.0, 0.0, NULL, NULL };
    gb_error scratch;
    gb_file *f  = named ? gb_open_write(path, e) : gbcli_open_output(a, 1, e);

    if (f == NULL) return NULL;
    ax.n = n1;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) == 0 &&
        gb_format_set(f, GB_NATIVE_DOUBLE, e) == 0 &&
        gb_axis_set(f, 1, ax, e) == 0) {
        ax.n = n2;
        if (gb_axis_set(f, 2, ax, e) == 0 && gb_put_string(f, PROG "_columns", cols, e) == 0 &&
            (epoch == NULL || gb_put_string(f, "record_epoch1", epoch, e) == 0) &&
            (ids == NULL || gb_put_string(f, "record_mseed_ids", ids, e) == 0) &&
            (coin <= 0 || gb_put_int(f, PROG "_coin", coin, e) == 0))
            return f;
    }
    gb_error_clear(&scratch);
    gb_discard(f);
    gb_close(f, &scratch);
    return NULL;
}

int gb_tool_stalta(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *out = NULL, *tf = NULL, *rf = NULL;
    double     *x = NULL, *r = NULL, *sh = NULL, *evt = NULL, *trt = NULL;
    trig_t     *list = NULL;
    size_t      nlist = 0, cap = 0, i, j, nmem = 0, pm0 = 0;
    size_t     *mem = NULL;
    int64_t    *offs = NULL;
    int        *mev = NULL;
    char       *seen = NULL;
    const char *tpath = NULL, *rpath = NULL, *epoch = NULL, *ids = NULL, *tail;
    char        b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];
    gb_axis     ax1;
    double      sta, lta, on, off, win, wq, t0, sigmas = 0.0, chance = 0.0;
    int64_t     ntr = 1, tr, k64, nwin, pend = -1;
    int         n1, ns, nl, coin, coin0, nd, k, mode, nev = 0, most = 0, pcnt = 0;
    int         has_sig, empty, said = 0;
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

    sta  = gbcli_float(&a, "sta", 0.5);
    lta  = gbcli_float(&a, "lta", 10.0);
    on   = gbcli_float(&a, "on", 4.0);
    off  = gbcli_float(&a, "off", 1.5);
    win  = gbcli_float(&a, "win", 2.0);
    coin = gbcli_int  (&a, "coin", 4);
    coin0   = coin;
    empty   = strcmp(gbcli_str(&a, "none", "refuse"), "empty") == 0;
    has_sig = gbcli_has(&a, "sigmas");
    if (has_sig) sigmas = gbcli_float(&a, "sigmas", 0.0);
    if (!isfinite(sta) || !isfinite(lta) || !isfinite(on) || !isfinite(off) || !isfinite(win)) {
        rc = fail_msg("sta=, lta=, on=, off= and win= must be finite");
        goto done;
    }
    if (!(off > 0.0) || off > on) {
        fprintf(stderr, PROG ": off=%s must be positive and at most on=%s\n", num(b1, off),
                num(b2, on));
        rc = 1;
        goto done;
    }
    if (win < 0.0) {
        fprintf(stderr, PROG ": win=%s must not be negative\n", num(b1, win));
        rc = 1;
        goto done;
    }
    if (coin < 1) {
        fprintf(stderr, PROG ": coin=%d must be at least 1\n", coin);
        rc = 1;
        goto done;
    }
    if (has_sig && !(isfinite(sigmas) && sigmas > 0.0)) {
        fprintf(stderr, PROG ": sigmas=%s must be positive and finite: coin= is raised to the "
                "count of trigger starts chance gives within win= plus sigmas= of its standard "
                "deviations (docs/specs/phase-picking-v1.md sect. 3 item 3)\n", num(b1, sigmas));
        rc = 1;
        goto done;
    }
    if (gbcli_output_named(&a, "trigout", &tpath, &e) != 0 ||
        gbcli_output_named(&a, "ratioout", &rpath, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    /* the end of a no-event line: under none=empty, what is written */
    tail = !empty          ? ""
         : tpath != NULL   ? "; none=empty, so the events and trigout= are written with no rows"
                           : "; none=empty, so the events are written with no rows";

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
        fprintf(stderr, PROG ": axis 1 is in unit1=\"%s\", not seconds; the triggers and the "
                "picks need time in seconds, unit1=\"s\"\n", ax1.unit);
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
    if (!(sta >= ax1.d)) {
        fprintf(stderr, PROG ": sta=%s is shorter than one sample of %s\n", num(b1, sta),
                num(b2, ax1.d));
        rc = 1;
        goto done;
    }
    if (!(lta > sta)) {
        fprintf(stderr, PROG ": lta=%s must be longer than sta=%s\n", num(b1, lta),
                num(b2, sta));
        rc = 1;
        goto done;
    }
    if (!(lta / ax1.d < (double)n1)) {
        fprintf(stderr, PROG ": lta=%s is not shorter than the record, %d samples of %s\n",
                num(b1, lta), n1, num(b2, ax1.d));
        rc = 1;
        goto done;
    }
    ns = (int)lround(sta / ax1.d);
    nl = (int)lround(lta / ax1.d);
    if (nl <= ns) {
        fprintf(stderr, PROG ": lta=%s must be longer than sta=%s\n", num(b1, lta),
                num(b2, sta));
        rc = 1;
        goto done;
    }
    if (nl >= n1) {
        fprintf(stderr, PROG ": lta=%s rounds to %d samples of %s, the whole record, and no "
                "trigger begins within lta= of the start of a trace\n", num(b1, lta), nl,
                num(b2, ax1.d));
        rc = 1;
        goto done;
    }
    if ((int64_t)coin > ntr) {
        fprintf(stderr, PROG ": coin=%d is more than the %lld traces of the record\n", coin,
                (long long)ntr);
        rc = 1;
        goto done;
    }

    x = malloc((size_t)n1 * sizeof *x);
    r  = malloc((size_t)n1 * sizeof *r);
    sh = malloc((size_t)n1 * sizeof *sh);
    if (x == NULL || r == NULL || sh == NULL) { rc = fail_msg("out of memory"); goto done; }

    /* the ratio is a diagnostic: written as the traces are read, and
     * kept when the run then finds no event */
    if (rpath != NULL) {
        rf = gb_open_write(rpath, &e);
        if (rf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        if (gbcli_stamp(rf, gb_tool_find(PROG), &a, 1, &e) != 0 || gb_copy_meta(in, rf, &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }

    mode = a.verbose ? 1 : (isatty(2) ? 2 : 0);
    t0   = now_s();
    progress(mode, 0, ntr, t0);
    for (tr = 0; tr < ntr; tr++) {
        ssize_t got = gb_read_reals(in, x, (size_t)n1, &e);

        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (got < (ssize_t)n1) { rc = fail_msg("the input ended early"); goto done; }
        for (k = 0; k < n1; k++)
            if (!isfinite(x[k])) {
                fprintf(stderr, PROG ": trace %lld holds a sample that is nan or inf, at time %s\n",
                        (long long)tr, num(b1, ax1.o + (double)k * ax1.d));
                rc = 1;
                goto done;
            }
        if (trace_triggers(x, n1, ns, nl, on, off, ax1.o, ax1.d, (int)tr, r, sh, &list, &nlist,
                           &cap) != 0) {
            rc = fail_msg("out of memory");
            goto done;
        }
        if (rf != NULL && gb_write_reals(rf, r, (size_t)n1, &e) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
        if (mode == 1 || (tr + 1) % 64 == 0 || tr + 1 == ntr) progress(mode, tr + 1, ntr, t0);
    }
    if (rf != NULL) {
        int c = gb_close(rf, &e);

        rf = NULL;
        if (c != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    }

    /* ---- coin= above chance (sect. 3 item 3): the trigger starts of
     * every trace over the time a trigger may begin in, the n1 - nl
     * samples after the first lta= of each trace, give the count m that
     * chance puts within win=, a Poisson count; coin= becomes the larger
     * of itself and ceil(m + sigmas sqrt(m)), to a billionth ---- */
    if (has_sig) {
        double v;

        chance = (double)nlist / ((double)(n1 - nl) * ax1.d) * win;
        v      = ceil(chance + sigmas * sqrt(chance) - 1e-9);
        if (v > (double)coin) coin = v > (double)ntr ? (int)(ntr < INT_MAX ? ntr + 1 : INT_MAX) : (int)v;
        if ((int64_t)coin > ntr) {
            fprintf(stderr, PROG ": sigmas=%s raises coin= to %d, more than the %lld traces of "
                    "the record: %zu trigger starts give %s within win=%s by chance, so no event "
                    "could stand above it (docs/specs/phase-picking-v1.md sect. 3 item 3)%s\n",
                    num(b1, sigmas), (int)fmin(v, (double)INT_MAX), (long long)ntr, nlist,
                    num(b2, round(chance * 100.0) / 100.0), num(b3, win), tail);
            if (!empty) {
                rc = 1;
                goto done;
            }
            said = 1;
        }
    }

    /* ---- the coincidences (sect. 3 item 3) ---- */
    if (nlist > 0) qsort(list, nlist, sizeof *list, by_on);
    seen = calloc((size_t)ntr, 1);
    mem  = malloc((nlist ? nlist : 1) * sizeof *mem);
    mev  = malloc((nlist ? nlist : 1) * sizeof *mev);
    evt  = malloc(3 * (nlist ? nlist : 1) * sizeof *evt);
    offs = malloc((size_t)ntr * sizeof *offs);
    if (seen == NULL || mem == NULL || mev == NULL || evt == NULL || offs == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    /* the window in whole samples: a trigger k samples after the first
     * is within win= when k d1 <= win, a quotient within a millionth of a
     * sample of a whole number taken as it (sect. 3 item 3) */
    wq   = win / ax1.d;
    nwin = wq >= (double)n1 ? (int64_t)n1 : (int64_t)floor(wq + 1e-6);
    i    = 0;
    while (i < nlist) {
        int64_t first = list[i].ion, last = first + nwin, end, lead = first;
        size_t  m0    = nmem;
        int     cnt   = 0, q;

        for (j = i; j < nlist && list[j].ion <= last; j++)
            if (!seen[list[j].sta]) {
                seen[list[j].sta] = 1;
                cnt++;
            }
        for (j = i; j < nlist && list[j].ion <= last; j++) seen[list[j].sta] = 0;
        if (cnt > most) most = cnt;
        if (cnt < coin) {
            i++;
            continue;
        }
        for (j = i; j < nlist && list[j].ion <= last; j++)
            if (!seen[list[j].sta]) {
                seen[list[j].sta] = 1;
                offs[nmem - m0] = list[j].ioff;
                mem[nmem] = j;
                mev[nmem] = nev;
                nmem++;
                if (list[j].ion > lead) lead = list[j].ion;
            }
        for (j = i; j < nlist && list[j].ion <= last; j++) seen[list[j].sta] = 0;
        /* the window ends where fewer than coin= of its stations remain
         * triggered, at the coin-th latest end, and not before the last
         * of them begins; a trigger that outlasts it is cut there */
        qsort(offs, (size_t)cnt, sizeof *offs, by_sample);
        end = offs[cnt - coin];
        if (end < lead) end = lead;
        for (q = 0; q < cnt; q++) {
            trig_t *t = &list[mem[m0 + (size_t)q]];

            if (t->ioff > end) {
                t->ioff = end;
                t->off  = gb_snap(ax1.o + (double)end * ax1.d);
            }
        }
        /* an event that begins inside the window of the one before ends
         * that window on the sample before it, and cuts its triggers
         * there: the later event is not hidden, and events do not
         * overlap (sect. 3 item 3) */
        if (nev > 0 && pend >= first) {
            pend = first - 1;
            evt[3 * (size_t)(nev - 1) + 1] = gb_snap(ax1.o + (double)pend * ax1.d);
            for (q = 0; q < pcnt; q++) {
                trig_t *t = &list[mem[pm0 + (size_t)q]];

                if (t->ioff > pend) {
                    t->ioff = pend;
                    t->off  = gb_snap(ax1.o + (double)pend * ax1.d);
                }
            }
        }
        evt[3 * (size_t)nev]     = list[i].on;
        evt[3 * (size_t)nev + 1] = gb_snap(ax1.o + (double)end * ax1.d);
        evt[3 * (size_t)nev + 2] = (double)cnt;
        nev++;
        pend = end;
        pm0  = m0;
        pcnt = cnt;
        while (i < nlist && list[i].ion <= last) i++;
    }
    /* none=empty writes the tables with no rows, and says why, so a
     * flow over many records goes on past a quiet one (sect. 7, D4) */
    if (!said && (nlist == 0 || nev == 0)) {
        if (nlist == 0)
            fprintf(stderr, PROG ": no event: the ratio reached on=%s on no trace%s\n",
                    num(b1, on), tail);
        else if (has_sig && coin > coin0)
            fprintf(stderr, PROG ": no event: at most %d station%s began a trigger within win=%s, "
                    "fewer than coin=%d (raised from coin=%d by sigmas=%s)%s\n", most,
                    most == 1 ? "" : "s", num(b1, win), coin, coin0, num(b2, sigmas), tail);
        else
            fprintf(stderr, PROG ": no event: at most %d station%s began a trigger within win=%s, "
                    "fewer than coin=%d%s\n", most, most == 1 ? "" : "s", num(b1, win), coin,
                    tail);
        if (!empty) {
            rc = 1;
            goto done;
        }
        said = 1;
    }

    out = open_table(&a, NULL, 0, 3, nev, "start,end,stations", epoch, ids, has_sig ? coin : 0,
                     &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_write_doubles(out, evt, 3 * (size_t)nev, &e) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (tpath != NULL) {
        trt = malloc(4 * (nmem ? nmem : 1) * sizeof *trt);
        if (trt == NULL) { rc = fail_msg("out of memory"); goto done; }
        for (k64 = 0; k64 < (int64_t)nmem; k64++) {
            const trig_t *t = &list[mem[k64]];

            trt[4 * k64]     = (double)mev[k64];
            trt[4 * k64 + 1] = (double)t->sta;
            trt[4 * k64 + 2] = t->on;
            trt[4 * k64 + 3] = t->off;
        }
        tf = open_table(&a, tpath, 1, 4, (int)nmem, "event,station,on,off", epoch, ids,
                        has_sig ? coin : 0, &e);
        if (tf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        if (gb_write_doubles(tf, trt, 4 * nmem, &e) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    if (!said)
        fprintf(stderr, PROG ": %lld trace%s, %zu trigger%s, %d event%s of %d station%s or more "
                "within win=%s (%zu trigger%s in them), %.1f s\n", (long long)ntr,
                ntr == 1 ? "" : "s", nlist, nlist == 1 ? "" : "s", nev, nev == 1 ? "" : "s", coin,
                coin == 1 ? "" : "s", num(b1, win), nmem, nmem == 1 ? "" : "s", now_s() - t0);
    if (has_sig && !said)
        fprintf(stderr, PROG ": coin=%d of coin=%d and sigmas=%s: %zu trigger starts give %s "
                "within win=%s by chance\n", coin, coin0, num(b1, sigmas), nlist,
                num(b2, round(chance * 100.0) / 100.0), num(b3, win));

done:
    free(x);
    free(r);
    free(sh);
    free(evt);
    free(trt);
    free(list);
    free(mem);
    free(mev);
    free(offs);
    free(seen);
    gb_close(in, &e);
    if (rc != 0) {
        gb_discard(out);
        gb_discard(tf);
        gb_discard(rf);
    }
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(tf, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(rf, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
