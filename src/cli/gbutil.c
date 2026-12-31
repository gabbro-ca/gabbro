/* what every tool does between parsing and streaming: copying shape, format, and free keys from one handle to another.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <inttypes.h>
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "carry.h"
#include "fmt.h"
#include "gbcli.h"
#include "hdr.h"
#include "gbreal.h"
#include "gbutil.h"

/* keys the destination handle derives for itself. copying them across
 * would either be ignored or, worse, point the new header at the old
 * file's binary. */
int gb_is_own_key(const char *k)
{
    static const char *stems[] = { "n", "d", "o", "label", "unit" };
    size_t s;

    if (strcmp(k, "in") == 0 || strcmp(k, "esize") == 0 ||
        strcmp(k, "data_format") == 0) return 1;

    for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
        size_t n = strlen(stems[s]);

        if (strncmp(k, stems[s], n) == 0 &&
            k[n] >= '1' && k[n] <= '9' && k[n + 1] == '\0') return 1;
    }
    return 0;
}

/* the free keys named for the axis they describe (rsf-v1.md,
 * interchange conventions). */
static const char *const bound_stems[] = { "epoch", "coord" };

/* the axis a value names, 1..nto, or 0 when it names none of them. */
static int axis_value(const char *val, int nto)
{
    int ax;

    return (gb_parse_int(val, &ax) && ax >= 1 && ax <= nto) ? ax : 0;
}

/* where a free key goes when the axes move as to says: 0 to leave it
 * behind, else 1 with *key and *val what the output binds, renamed
 * into kbuf or renumbered into vbuf when it follows a moved axis. */
static int moved_key(const gb_file *in, const int *to, int nto,
                     const char **key, const char **val,
                     char *kbuf, size_t kcap, char *vbuf, size_t vcap)
{
    const char *k = *key;
    const char *v;
    size_t      n = strlen(k);
    size_t      s;
    int         ax;

    for (s = 0; s < sizeof bound_stems / sizeof bound_stems[0]; s++) {
        size_t m = strlen(bound_stems[s]);

        if (n != m + 1 || strncmp(k, bound_stems[s], m) != 0 ||
            k[m] < '1' || k[m] > '9') continue;
        ax = k[m] - '0';
        if (ax > nto)          return 1;
        if (to[ax - 1] == 0)   return 0;
        snprintf(kbuf, kcap, "%s%d", bound_stems[s], to[ax - 1]);
        *key = kbuf;
        return 1;
    }
    if (strncmp(k, "coord_", 6) != 0 || n + 6 > kcap) return 1;
    if (n > 11 && strcmp(k + n - 5, "_axis") == 0) {
        ax = axis_value(*val, nto);
        if (ax == 0)           return 1;
        if (to[ax - 1] == 0)   return 0;
        if (to[ax - 1] == ax)  return 1;
        snprintf(vbuf, vcap, "%d", to[ax - 1]);
        *val = vbuf;
        return 1;
    }
    snprintf(kbuf, kcap, "%s_axis", k);
    if (!gb_get_string(in, kbuf, &v)) return 1;
    ax = axis_value(v, nto);
    return ax == 0 || to[ax - 1] != 0;
}

static int copy_shape_and_keys(const gb_file *in, gb_file *out,
                               const char *skip, const int *to, int nto,
                               gb_error *err)
{
    int    nd   = gb_ndim(in);
    size_t slen = skip ? strlen(skip) : 0;
    int    i;
    int    k;

    for (i = 1; i <= nd; i++) {
        if (gb_axis_set(out, i, gb_axis_get(in, i), err) != 0) return -1;
    }
    for (k = 0; k < gb_history_count(in); k++) {
        if (gb_history_add(out, gb_history_at(in, k), err) != 0) return -1;
    }
    /* each key is written as the input read it, bare or quoted, even
     * where it follows its axis; an axis number moved_key renumbers is
     * one the tool sets, written bare (issue #708). */
    for (k = 0; k < gb_key_count(in); k++) {
        const char *src = gb_key_at(in, k);
        const char *key = src;
        const char *val;
        char        kbuf[GB_HDR_KEY_MAX + 8];
        char        vbuf[16];
        int         rc;

        if (gb_is_own_key(key))                   continue;
        if (slen && strncmp(key, skip, slen) == 0) continue;
        if (!gb_get_string(in, key, &val))     continue;
        if (to != NULL && !moved_key(in, to, nto, &key, &val, kbuf,
                                     sizeof kbuf, vbuf, sizeof vbuf))
            continue;
        rc = val == vbuf ? gb_put_text(out, key, val, err)
                         : gb_put_carried(out, key, val, in, src, err);
        if (rc != 0) return -1;
    }
    return 0;
}

int gb_copy_meta(const gb_file *in, gb_file *out, gb_error *err)
{
    if (gb_format_set(out, gb_format_get(in), err) != 0) return -1;
    return copy_shape_and_keys(in, out, NULL, NULL, 0, err);
}

int gb_copy_meta_except_format(const gb_file *in, gb_file *out, gb_error *err)
{
    return copy_shape_and_keys(in, out, NULL, NULL, 0, err);
}

int gb_copy_meta_skip(const gb_file *in, gb_file *out, const char *prefix,
                      gb_error *err)
{
    return copy_shape_and_keys(in, out, prefix, NULL, 0, err);
}

int gb_copy_meta_moved(const gb_file *in, gb_file *out, const int *to,
                       int nto, const char *skip, gb_error *err)
{
    if (gb_format_set(out, gb_format_get(in), err) != 0) return -1;
    return copy_shape_and_keys(in, out, skip, to, nto, err);
}

int gb_row_key(const char *key)
{
    int k;

    if (strncmp(key, "key", 3) != 0 || key[3] < '1' || key[3] > '9')
        return 0;
    return gb_parse_int(key + 3, &k) ? k : 0;
}

int gb_has_row_names(const gb_file *f)
{
    int k;

    for (k = 0; k < gb_key_count(f); k++)
        if (gb_row_key(gb_key_at(f, k)) > 0) return 1;
    return 0;
}

/* a name a tool that moves rows writes: its output row, the text, and
 * the input and key it came from, whose form it keeps. */
typedef struct {
    int            row;
    const char    *name;
    const gb_file *from;
    const char    *src;
} row_name;

static int by_row(const void *pa, const void *pb)
{
    int a = ((const row_name *)pa)->row;
    int b = ((const row_name *)pb)->row;

    return (a > b) - (a < b);
}

static int by_name(const void *pa, const void *pb)
{
    return strcmp(((const row_name *)pa)->name, ((const row_name *)pb)->name);
}

/* the names of the rows map keeps, each with the output row it goes
 * to, in *rn (to be freed) and their count in *count; -1 when memory
 * ran out. */
static int collect_rows(gb_file *const *in, int nin, gb_row_map map,
                        const void *ctx, row_name **rn, size_t *count)
{
    size_t n = 0;
    int    i, k;

    *rn    = NULL;
    *count = 0;
    for (i = 0; i < nin; i++)
        for (k = 0; k < gb_key_count(in[i]); k++)
            if (gb_row_key(gb_key_at(in[i], k)) > 0) n++;
    if (n == 0) return 0;
    *rn = malloc(n * sizeof **rn);
    if (*rn == NULL) return -1;
    for (i = 0; i < nin; i++)
        for (k = 0; k < gb_key_count(in[i]); k++) {
            const char *key = gb_key_at(in[i], k);
            const char *val;
            int         r   = gb_row_key(key);

            if (r < 1 || !gb_get_string(in[i], key, &val)) continue;
            r = map(i, r, ctx);
            if (r < 1) continue;
            (*rn)[*count].row  = r;
            (*rn)[*count].name = val;
            (*rn)[*count].from = in[i];
            (*rn)[*count].src  = key;
            (*count)++;
        }
    return 0;
}

int gb_row_names_repeat(gb_file *const *in, int nin, gb_row_map map,
                        const void *ctx, const char **name)
{
    row_name *rn;
    size_t    count, m;
    int       rc = 0;

    if (collect_rows(in, nin, map, ctx, &rn, &count) != 0) return -1;
    if (count > 1) qsort(rn, count, sizeof *rn, by_name);
    for (m = 1; m < count && rc == 0; m++)
        if (strcmp(rn[m - 1].name, rn[m].name) == 0) {
            *name = rn[m].name;
            rc    = 1;
        }
    free(rn);
    return rc;
}

int gb_copy_meta_rows(gb_file *const *in, int nin, gb_file *out,
                      gb_row_map map, const void *ctx, gb_error *err)
{
    row_name *rn;
    size_t    count, m;
    int       i, k, named = 0, rc = 0;

    for (i = 0; i < nin && !named; i++) named = gb_has_row_names(in[i]);
    if (!named) return gb_copy_meta(in[0], out, err);

    if (gb_copy_meta_moved(in[0], out, NULL, 0, "key", err) != 0) return -1;
    for (k = 0; k < gb_key_count(in[0]); k++) {
        const char *key = gb_key_at(in[0], k);
        const char *val;

        if (strncmp(key, "key", 3) != 0 || gb_row_key(key) > 0) continue;
        if (gb_get_string(in[0], key, &val) &&
            gb_put_carried(out, key, val, in[0], key, err) != 0) return -1;
    }

    if (collect_rows(in, nin, map, ctx, &rn, &count) != 0)
        return gb_error_set(err, GB_E_NOMEM, "no memory for the row names");
    if (count > 1) qsort(rn, count, sizeof *rn, by_row);
    for (m = 0; m < count && rc == 0; m++) {
        char key[32];

        snprintf(key, sizeof key, "key%d", rn[m].row);
        rc = gb_put_carried(out, key, rn[m].name, rn[m].from, rn[m].src, err);
    }
    free(rn);
    return rc;
}

void gb_unravel(const gb_file *f, int64_t pos, int *idx, int nd)
{
    int i;

    /* axis 1 is the fastest-varying, so it peels off first. */
    for (i = 1; i <= nd; i++) {
        int64_t n = gb_axis_get(f, i).n;

        if (n <= 0) n = 1;
        idx[i - 1] = (int)(pos % n) + 1;
        pos       /= n;
    }
}

void gbcli_warn_trace_axis(const gb_file *f, const char *prog)
{
    gb_axis ax = gb_axis_get(f, 2);

    if (ax.label == NULL || strcmp(ax.label, "Trace") != 0 ||
        (ax.unit != NULL && ax.unit[0] != '\0'))
        return;
    fprintf(stderr, "%s: axis 2 of the input is a trace number "
            "(label2=\"Trace\", no unit2), and its o2 and d2 are taken "
            "for the offsets as they are; put the offsets on it first: "
            "%sput o2= d2= label2=Offset unit2=\n", prog, GB_CLI_PREFIX);
}

int gbcli_read_offsets(const char *prog, const char *path, int n,
                       double *x, char *unit, size_t nunit)
{
    gb_error e;
    gb_file *f = NULL;
    gb_axis  ax;
    ssize_t  got;
    int      j, rc = 1;

    gb_error_clear(&e);
    f = gb_open_read(path, &e);
    if (f == NULL) return gbcli_fail(prog, &e);
    if (gb_real_kind(f) == GB_REAL_NONE) {
        gb_refuse_type(prog, f, NULL, "x= must be float or double");
        goto done;
    }
    if (gb_size(f) != (int64_t)n) {
        fprintf(stderr, "%s: x= holds %" PRId64 " offsets for %d traces\n",
                prog, gb_size(f), n);
        goto done;
    }
    got = gb_read_reals(f, x, (size_t)n, &e);
    if (got < 0) {
        gbcli_fail(prog, &e);
        goto done;
    }
    if (got < (ssize_t)n) {
        fprintf(stderr, "%s: x= ended early\n", prog);
        goto done;
    }
    for (j = 0; j < n; j++) {
        char b[GB_NUM_MAX];

        if (isfinite(x[j])) continue;
        if (gb_fmt_double(b, GB_NUM_MAX, x[j]) < 0)
            snprintf(b, GB_NUM_MAX, "?");
        fprintf(stderr, "%s: x= holds %s at trace %d, not an offset\n",
                prog, b, j + 1);
        goto done;
    }
    ax = gb_axis_get(f, 1);
    if (unit != NULL)
        snprintf(unit, nunit, "%s", ax.unit != NULL ? ax.unit : "");
    rc = 0;

done:
    gb_close(f, &e);
    return rc;
}

/* the days from the civil date by the proleptic gregorian count of
 * whole years, months and days. */
int gb_parse_epoch(const char *v, long long *sec, long *nsec)
{
    int       y, mo, d, h, mi, se, k = 0, nd = 0;
    long      ns = 0;
    long long yy, era, doe, days;
    unsigned  yoe, doy;

    if (sscanf(v, "%4d-%2d-%2dT%2d:%2d:%2d%n",
               &y, &mo, &d, &h, &mi, &se, &k) != 6 || k != 19)
        return -1;
    v += k;
    if (*v == '.')
        for (v++; *v >= '0' && *v <= '9'; v++, nd++) {
            if (nd >= 9) return -1;
            ns = 10 * ns + (*v - '0');
        }
    if (strcmp(v, "Z") != 0 || mo < 1 || mo > 12 || d < 1 || d > 31 ||
        h > 23 || mi > 59 || se > 60)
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

int gb_same_epoch(const char *a, const char *b)
{
    long long sa, sb;
    long      na, nb;

    if (gb_parse_epoch(a, &sa, &na) != 0 || gb_parse_epoch(b, &sb, &nb) != 0)
        return strcmp(a, b) == 0;
    return sa == sb && na == nb;
}

int gb_ids_differ(const char *a, const char *b, char *ia, char *ib,
                  size_t len)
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

int32_t gb_sat_int32(double v)
{
    if (v != v)                 return 0;
    if (v >= 2147483647.0)      return INT32_MAX;
    if (v <= -2147483648.0)     return INT32_MIN;
    return (int32_t)v;
}

int16_t gb_sat_int16(double v)
{
    if (v != v)              return 0;
    if (v >= 32767.0)        return INT16_MAX;
    if (v <= -32768.0)       return INT16_MIN;
    return (int16_t)v;
}

uint8_t gb_sat_uchar(double v)
{
    if (v != v)      return 0;
    if (v >= 255.0)  return 255;
    if (v <= 0.0)    return 0;
    return (uint8_t)v;
}

/* ---- the python seam ------------------------------------------------ */

static const char *g_argv0 = "";

/* one limit file: a byte count, or "max" and the huge sentinels the
 * cgroup controllers use for no limit, which read as none. */
static int64_t limit_file(const char *path)
{
    FILE   *fp = fopen(path, "r");
    char    buf[64];
    int64_t v;

    if (fp == NULL) return -1;
    if (fgets(buf, sizeof buf, fp) == NULL) buf[0] = '\0';
    fclose(fp);
    if (sscanf(buf, "%" SCNd64, &v) != 1) return -1;
    return (v <= 0 || v >= ((int64_t)1 << 62)) ? -1 : v;
}

/* the cgroup's memory limit, walking from the process's own group
 * to the root so a limit set on a parent (the SLURM job's, over the
 * step's) is found. v2 names the group on a "0::" line of
 * /proc/self/cgroup, v1 on a "memory" line. */
static int64_t cgroup_limit(void)
{
    FILE   *fp = fopen("/proc/self/cgroup", "r");
    char    line[512], group[512] = "", path[1024];
    int     v2 = 0;
    int64_t lim = -1;

    if (fp == NULL) return -1;
    while (fgets(line, sizeof line, fp) != NULL) {
        char *p = strchr(line, '\n');

        if (p) *p = '\0';
        if (strncmp(line, "0::", 3) == 0) {
            snprintf(group, sizeof group, "%s", line + 3);
            v2 = 1;
            break;
        }
        p = strstr(line, ":memory:");
        if (p == NULL) p = strstr(line, ",memory:");
        if (p != NULL) {
            snprintf(group, sizeof group, "%s", strchr(p + 1, ':') + 1);
            break;
        }
    }
    fclose(fp);
    if (group[0] == '\0') return -1;
    for (;;) {
        char *slash;

        snprintf(path, sizeof path, v2 ? "/sys/fs/cgroup%s/memory.max"
                                       : "/sys/fs/cgroup/memory%s/memory.limit_in_bytes",
                 group);
        lim = limit_file(path);
        if (lim > 0 || group[0] == '\0') break;
        slash = strrchr(group, '/');
        if (slash == NULL) break;
        *slash = '\0';
    }
    return lim;
}

/* megabytes, read with strtod: atof is undefined for a value past a
 * double, strtod gives inf. 2^43 MB (2^63 bytes) and past, inf
 * included, reads as no limit, as 0 and an unset variable do, so it
 * never raises the budget; the cast is undefined there (issue #174). */
static int64_t slurm_limit(void)
{
    const char *node = getenv("SLURM_MEM_PER_NODE");
    const char *cpu  = getenv("SLURM_MEM_PER_CPU");
    const char *ncpu = getenv("SLURM_CPUS_ON_NODE");
    double      mb   = 0.0;

    if (node != NULL && node[0] != '\0') {
        mb = strtod(node, NULL);
    } else if (cpu != NULL && cpu[0] != '\0' &&
               ncpu != NULL && ncpu[0] != '\0') {
        mb = strtod(cpu, NULL) * strtod(ncpu, NULL);
    }
    return (mb > 0.0 && mb < 8796093022208.0)
               ? (int64_t)(mb * 1048576.0) : -1;
}

static int64_t physical_limit(void)
{
    long pages = sysconf(_SC_PHYS_PAGES);
    long psize = sysconf(_SC_PAGESIZE);

    if (pages <= 0 || psize <= 0) return -1;
    return (int64_t)pages * (int64_t)psize;
}

int64_t gbcli_mem_budget(const gb_args *a, const char *prog)
{
    const int64_t floor_bytes = (int64_t)64 << 20;
    int64_t       lim, l;

    if (gbcli_has(a, "mem")) {
        double gb = gbcli_float(a, "mem", 0.0);
        double bytes;

        if (!(gb > 0.0)) {
            char num[GB_NUM_MAX];

            fprintf(stderr, "%s: mem=%s must be positive, in gigabytes\n",
                    prog, gb_fmt_double(num, sizeof num, gb) < 0
                              ? gbcli_str(a, "mem", "") : num);
            return -1;
        }
        /* 2^63 bytes and past (2^33 GB, inf) is no limit, the largest
         * count: the cast is undefined there (issue #174). */
        bytes = gb * 1073741824.0;
        return bytes < 9223372036854775808.0 ? (int64_t)bytes : INT64_MAX;
    }
    lim = physical_limit();
    l   = cgroup_limit();
    if (l > 0 && (lim < 0 || l < lim)) lim = l;
    l   = slurm_limit();
    if (l > 0 && (lim < 0 || l < lim)) lim = l;
    if (lim < 0) lim = (int64_t)8 << 30;
    lim = (int64_t)((double)lim * 0.7);
    return lim < floor_bytes ? floor_bytes : lim;
}

void gbcli_set_argv0(const char *argv0)
{
    g_argv0 = (argv0 != NULL) ? argv0 : "";
}

/* the file argv[0] named: itself when it carries a slash, else the
 * first executable match on PATH, which is what execvp resolved. */
static const char *find_self(const char *argv0, char *buf, size_t n)
{
    const char *p    = getenv("PATH");
    size_t      alen = strlen(argv0);

    if (strchr(argv0, '/') != NULL || p == NULL) return argv0;
    for (;;) {
        const char *colon = strchr(p, ':');
        size_t      len   = (colon != NULL) ? (size_t)(colon - p)
                                            : strlen(p);

        /* explicit copies rather than snprintf: the length guard is
         * ours, and gcc's truncation analysis cannot see it. */
        if (len > 0 && len + alen + 2 <= n) {
            memcpy(buf, p, len);
            buf[len] = '/';
            memcpy(buf + len + 1, argv0, alen + 1);
            if (access(buf, X_OK) == 0) return buf;
        }
        if (colon == NULL) break;
        p = colon + 1;
    }
    return argv0;
}

const char *gbcli_python_package = GB_NAME;

void gbcli_python_module(const char *tail, char *buf, size_t n)
{
    snprintf(buf, n, "%s.%s", gbcli_python_package, tail);
}

/* a directory on PYTHONPATH cannot hold the ':' python splits the
 * list at: the package there is never imported, and the tool ends in
 * a traceback or runs another copy (issue #668). says so in one line,
 * naming the tool as PY_BOOT does, and returns -1. */
static int refuse_split(const char *what, const char *dir)
{
    const char *tool = getenv("GB_TOOL");

    if (tool == NULL || tool[0] == '\0') tool = GB_CLI_PREFIX;
    fprintf(stderr, "%s: %s %s, whose path holds ':'; PYTHONPATH is "
            "split at ':', so python cannot import the package from "
            "there: move it to a path without ':' (docs/install.md)\n",
            tool, what, dir);
    return -1;
}

/* the directory $GB_PYTHONPATH means when its colons are a path's
 * and not separators: a run of two or more of its entries, joined
 * back, that holds the core's package. NULL when one entry holds it
 * or none of the runs does, as for any ordinary list. */
static const char *split_package(const char *pkg, char *buf, size_t n)
{
    static const char tail[] = "/" GB_NAME "/__init__.py";
    const char       *st     = pkg;

    for (;;) {
        const char *en = strchr(st, ':');

        if (en == NULL) break;
        for (;;) {
            const char *nx  = strchr(en + 1, ':');
            size_t      len = nx != NULL ? (size_t)(nx - st) : strlen(st);

            if (len + sizeof tail <= n) {
                memcpy(buf, st, len);
                memcpy(buf + len, tail, sizeof tail);
                if (access(buf, R_OK) == 0) {
                    buf[len] = '\0';
                    return buf;
                }
            }
            if (nx == NULL) break;
            en = nx;
        }
        st = strchr(st, ':') + 1;
    }
    return NULL;
}

/* whether one entry of $GB_PYTHONPATH holds the core's package */
static int entry_has_package(const char *pkg, char *buf, size_t n)
{
    static const char tail[] = "/" GB_NAME "/__init__.py";
    const char       *st     = pkg;

    for (;;) {
        const char *en  = strchr(st, ':');
        size_t      len = en != NULL ? (size_t)(en - st) : strlen(st);

        if (len > 0 && len + sizeof tail <= n) {
            memcpy(buf, st, len);
            memcpy(buf + len, tail, sizeof tail);
            if (access(buf, R_OK) == 0) return 1;
        }
        if (en == NULL) return 0;
        st = en + 1;
    }
}

/* prepend the package directory to PYTHONPATH so a clean checkout
 * works with nothing installed: $GB_PYTHONPATH wins, else walk up
 * from the binary's real location looking for the package in either
 * layout, <root>/python (a checkout) or <prefix>/lib/<name>/python
 * (make install, cmake --install). quietly does nothing when neither
 * is found; a pip-installed package serves. a sibling's launcher
 * (gbcli_python_package set) is read below. a directory whose path
 * holds ':' is refused (refuse_split): -1, else 0. */
static int pkg_pythonpath(void)
{
    static char self[4096];
    static char root[4096];
    static char probe[4400];
    static char sibdir[4400];
    static char merged[13300];
    const char *pkg = getenv("GB_PYTHONPATH");
    const char *old = getenv("PYTHONPATH");
    const char *own = gbcli_python_package;
    int         depth;

    if (pkg != NULL && strchr(pkg, ':') != NULL
        && !entry_has_package(pkg, probe, sizeof probe)
        && split_package(pkg, probe, sizeof probe) != NULL)
        return refuse_split("GB_PYTHONPATH names", probe);

    /* a sibling's launcher puts its own package first, found in a
     * checkout of the sibling above its binary, and GB_PYTHONPATH
     * after it, which names the core's package as it does for the
     * core's tools; an installed sibling and core need neither. */
    if (strcmp(own, GB_NAME) != 0) {
        const char *sib = NULL;

        if (realpath(find_self(g_argv0, self, sizeof self), root) != NULL) {
            for (depth = 0; depth < 4; depth++) {
                char *slash = strrchr(root, '/');

                if (slash == NULL || slash == root) break;
                *slash = '\0';
                snprintf(probe, sizeof probe, "%s/python/%s/__init__.py",
                         root, own);
                if (access(probe, R_OK) == 0) {
                    snprintf(sibdir, sizeof sibdir, "%s/python", root);
                    if (strchr(sibdir, ':') != NULL)
                        return refuse_split("the tool's package is in",
                                            sibdir);
                    sib = sibdir;
                    break;
                }
            }
        }
        if (pkg != NULL && pkg[0] == '\0') pkg = NULL;
        if (old != NULL && old[0] == '\0') old = NULL;
        if (sib == NULL && pkg == NULL) return 0;
        snprintf(merged, sizeof merged, "%s%s%s%s%s",
                 sib != NULL ? sib : "",
                 sib != NULL && pkg != NULL ? ":" : "",
                 pkg != NULL ? pkg : "",
                 old != NULL ? ":" : "",
                 old != NULL ? old : "");
        setenv("PYTHONPATH", merged, 1);
        return 0;
    }
    if (pkg == NULL || pkg[0] == '\0') {
        pkg = NULL;
        if (realpath(find_self(g_argv0, self, sizeof self), root) != NULL) {
            for (depth = 0; depth < 4; depth++) {
                char *slash = strrchr(root, '/');

                if (slash == NULL || slash == root) break;
                *slash = '\0';
                snprintf(probe, sizeof probe,
                         "%s/python/%s/flow/cli.py", root, GB_NAME);
                if (access(probe, R_OK) == 0) {
                    snprintf(probe, sizeof probe, "%s/python", root);
                    pkg = probe;
                    break;
                }
                snprintf(probe, sizeof probe,
                         "%s/lib/%s/python/%s/flow/cli.py",
                         root, GB_NAME, GB_NAME);
                if (access(probe, R_OK) == 0) {
                    snprintf(probe, sizeof probe, "%s/lib/%s/python",
                             root, GB_NAME);
                    pkg = probe;
                    break;
                }
            }
        }
        if (pkg == NULL) return 0;
        if (strchr(pkg, ':') != NULL)
            return refuse_split("the package is in", pkg);
    }
    if (old != NULL && old[0] != '\0')
        snprintf(merged, sizeof merged, "%s:%s", pkg, old);
    else
        snprintf(merged, sizeof merged, "%s", pkg);
    setenv("PYTHONPATH", merged, 1);
    return 0;
}

/* what the interpreter is handed in place of `-m <module>`: the same
 * module run the same way (runpy is what -m calls), with the working
 * directory taken off the front of sys.path first. under -m python
 * puts that directory ahead of the standard library and of everything
 * installed, so a directory named for the package or a numpy.py lying
 * in a data directory was imported and run by any python-backed tool
 * or flow verb used there.
 * -c puts it there as the empty string, which one line removes on
 * every python 3; -P and PYTHONSAFEPATH do the same from 3.11 only
 * (an older interpreter dies on the option and ignores the variable),
 * and the variable would also reach every program a flow starts. the
 * flow cli puts the flow file's own directory back itself, last
 * (load_flow), so a flow's helper modules still import.
 * an exception that escapes the module is turned into one line that
 * names the tool (GB_TOOL, set by gbcli_python_tool and taken out of
 * the environment here, so no child inherits it): a python older than
 * the package needs, a missing package such as numpy (issue #255), or
 * a file that does not exist (issue #262). anything else is raised as
 * it is, so a defect still shows where it happened. the text is kept
 * to what every python 3 parses, since an old one must reach it. */
static const char PY_BOOT[] =
    "import sys, os\n"
    "if sys.path and sys.path[0] == '':\n"
    "    del sys.path[0]\n"
    "mod = sys.argv.pop(1)\n"
    "tool = os.environ.pop('GB_TOOL', '') or os.environ.get('GB_PREFIX', 'gb')\n"
    "here = '%s (python %d.%d.%d)' % ((sys.executable,) + tuple(sys.version_info[:3]))\n"
    "def say(msg):\n"
    "    print('%s: %s' % (tool, msg), file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "try:\n"
    "    import runpy\n"
    "    runpy.run_module(mod, run_name='__main__', alter_sys=True)\n"
    "except (SystemExit, KeyboardInterrupt):\n"
    "    raise\n"
    "except Exception as exc:\n"
    "    if sys.version_info < (3, 11):\n"
    "        say('needs python 3.11 or newer, and the python3 found is ' + here +"
    " '; set GB_PYTHON to a newer one (docs/install.md)')\n"
    "    if isinstance(exc, ImportError) and getattr(exc, 'name', None):\n"
    "        pkg = exc.name.split('.')[0]\n"
    "        say('needs the python package %s, which ' % pkg + here +"
    " ' lacks: python3 -m pip install %s (docs/install.md),"
    " or set GB_PYTHON to a python3 that has it' % pkg)\n"
    "    if isinstance(exc, FileNotFoundError):\n"
    "        say('%s: no such file' % (exc.filename or exc))\n"
    "    raise\n";

int gbcli_exec_python(const char *tail, int argc, char **argv)
{
    const char *py = getenv("GB_PYTHON");
    char        module[128];
    char      **pargs;
    int         i;

    if (py == NULL || py[0] == '\0') py = "python3";
    gbcli_python_module(tail, module, sizeof module);

    pargs = malloc(((size_t)argc + 6) * sizeof *pargs);
    if (pargs == NULL) {
        fprintf(stderr, "%s: out of memory\n", GB_CLI_PREFIX);
        return 127;
    }
    pargs[0] = (char *)py;
    pargs[1] = (char *)"-B";
    pargs[2] = (char *)"-c";
    pargs[3] = (char *)PY_BOOT;
    pargs[4] = module;
    for (i = 0; i < argc; i++) pargs[5 + i] = argv[i];
    pargs[5 + argc] = NULL;

    /* the python side resolves tool names to binaries and stamps
     * histories; the launcher knows where its tools live, what they
     * are called, and which version it is, so it says so. */
    {
        static char self[4096];
        static char bin[4096];

        if (realpath(find_self(g_argv0, self, sizeof self), bin) != NULL) {
            char *slash = strrchr(bin, '/');

            if (slash != NULL && slash != bin) {
                *slash = '\0';
                setenv("GB_BIN", bin, 1);
            }
        }
        setenv("GB_PREFIX", GB_CLI_PREFIX, 1);
        setenv("GB_TOOL_VERSION", GB_VERSION, 1);
    }

    if (pkg_pythonpath() != 0) {
        free(pargs);
        return 1;
    }
    execvp(py, pargs);
    fprintf(stderr, "%s: cannot exec %s: this needs a python3 on PATH "
            "(or $GB_PYTHON)\n", GB_CLI_PREFIX, py);
    free(pargs);
    return 127;
}

int gbcli_run_python(const char *tail, int argc, char **argv)
{
    pid_t pid = fork();
    int   status;

    if (pid < 0) {
        fprintf(stderr, "%s: fork failed\n", GB_CLI_PREFIX);
        return 127;
    }
    if (pid == 0) _exit(gbcli_exec_python(tail, argc, argv));
    if (waitpid(pid, &status, 0) < 0) return 127;
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    return 127;
}

const char *gb_dd_advice(const gb_file *f)
{
    if (gb_format_get(f) == GB_NATIVE_COMPLEX)
        return "complex data is not taken, and " GB_CLI_PREFIX "dd "
               "type=float would keep only the real part";
    return "run dd first";
}

int gb_refuse_type(const char *prog, const gb_file *f, const char *hint,
                   const char *takes, ...)
{
    va_list ap;

    fprintf(stderr, "%s: ", prog);
    va_start(ap, takes);
    vfprintf(stderr, takes, ap);
    va_end(ap);
    fprintf(stderr, "; %s", gb_dd_advice(f));
    if (hint != NULL && gb_format_get(f) == GB_NATIVE_COMPLEX)
        fprintf(stderr, " (%s)", hint);
    fputc('\n', stderr);
    return 1;
}

void gb_block_sums(const double *x, int64_t n, int64_t w, double *head,
                   double *tail)
{
    int64_t b, e, i;

    for (b = 0; b < n; b = e) {
        e       = b + w < n ? b + w : n;
        head[b] = x[b];
        for (i = b + 1; i < e; i++)      head[i] = head[i - 1] + x[i];
        tail[e - 1] = x[e - 1];
        for (i = e - 2; i >= b; i--)     tail[i] = tail[i + 1] + x[i];
    }
}
