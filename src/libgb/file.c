/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 * Decision:   docs/adr/0006-rsf-output-compatibility.md (payload byte
 *             identity and value equivalence; no history line).
 */
#include <ctype.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "dict.h"
#include "fmt.h"
#include "hdr.h"
#include "gb/file.h"

#define GB_CHUNK 4096           /* elements per scratch buffer */

struct gb_file {
    gb_dict   dict;

    FILE     *hdr_fp;
    FILE     *pay_fp;
    int       own_hdr;
    int       own_pay;

    int       writing;
    int       flushed;          /* write: header already emitted     */
    int       inlined;          /* payload shares the header stream  */

    gb_format fmt;

    char     *pay_path;         /* sidecar path, null when inline    */
    char     *in_val;           /* what the in= key will record      */
    int64_t   pay_off;          /* byte offset of the payload start  */

    int64_t   bpos;             /* payload bytes read or written     */
    int64_t   epos;             /* elements, tracked for ascii       */
    int       acol;             /* ascii write: tokens on this line  */

    unsigned char *push;        /* read: bytes taken past the header */
    size_t    push_len;
    size_t    push_pos;

    char    **hist;             /* inherited history lines, in order */
    int       nhist;
    int       hist_cap;
    char     *stamp;            /* this writer's own history line    */
};

/* ---- small helpers --------------------------------------------------- */

static char *dup_str(const char *s)
{
    size_t n;
    char  *p;

    if (s == NULL) return NULL;
    n = strlen(s) + 1;
    p = malloc(n);
    if (p != NULL) memcpy(p, s, n);
    return p;
}

static void axkey(char *buf, size_t cap, const char *stem, int i)
{
    snprintf(buf, cap, "%s%d", stem, i);
}

/* keys the writer emits from the shape, rather than from the free-key
 * block, so that they always appear last and therefore win. */
static int is_reserved(const char *k)
{
    static const char *stems[] = { "n", "d", "o", "label", "unit" };
    size_t s;

    if (strcmp(k, "esize") == 0 ||
        strcmp(k, "data_format") == 0 ||
        strcmp(k, "in") == 0) return 1;

    for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
        size_t n = strlen(stems[s]);
        if (strncmp(k, stems[s], n) == 0 &&
            k[n] >= '1' && k[n] <= '9' && k[n + 1] == '\0') return 1;
    }
    return 0;
}

static int host_is_le(void)
{
    const uint32_t one = 1;
    unsigned char  b;

    memcpy(&b, &one, 1);
    return b == 1;
}

static void swap32(void *p, size_t n)
{
    unsigned char *b = p;
    size_t         i;

    for (i = 0; i < n; i++) {
        unsigned char t = b[0];
        b[0] = b[3]; b[3] = t;
        t    = b[1];
        b[1] = b[2]; b[2] = t;
        b   += 4;
    }
}

static int seekable(FILE *fp)
{
    return fseeko(fp, 0, SEEK_CUR) == 0;
}

/* ---- format tables ---------------------------------------------------- */

const char *gb_format_name(gb_format fmt)
{
    switch (fmt) {
    case GB_NATIVE_FLOAT:   return "native_float";
    case GB_NATIVE_COMPLEX: return "native_complex";
    case GB_NATIVE_INT:     return "native_int";
    case GB_NATIVE_UCHAR:   return "native_uchar";
    case GB_ASCII_FLOAT:    return "ascii_float";
    case GB_XDR_FLOAT:      return "xdr_float";
    case GB_FORMAT_UNKNOWN: break;
    }
    return "unknown";
}

gb_format gb_format_parse(const char *name)
{
    if (name == NULL) return GB_FORMAT_UNKNOWN;
    if (strcmp(name, "native_float")   == 0) return GB_NATIVE_FLOAT;
    if (strcmp(name, "native_complex") == 0) return GB_NATIVE_COMPLEX;
    if (strcmp(name, "native_int")     == 0) return GB_NATIVE_INT;
    if (strcmp(name, "native_uchar")   == 0) return GB_NATIVE_UCHAR;
    if (strcmp(name, "ascii_float")    == 0) return GB_ASCII_FLOAT;
    if (strcmp(name, "xdr_float")      == 0) return GB_XDR_FLOAT;
    return GB_FORMAT_UNKNOWN;
}

size_t gb_format_esize(gb_format fmt)
{
    switch (fmt) {
    case GB_NATIVE_FLOAT:   return 4;
    case GB_NATIVE_COMPLEX: return 8;
    case GB_NATIVE_INT:     return 4;
    case GB_NATIVE_UCHAR:   return 1;
    case GB_ASCII_FLOAT:    return 4;
    case GB_XDR_FLOAT:      return 4;
    case GB_FORMAT_UNKNOWN: break;
    }
    return 0;
}

/* ---- shape ------------------------------------------------------------ */

int gb_ndim(const gb_file *f)
{
    int nd = 0;
    int i;

    if (f == NULL) return 0;
    for (i = 1; i <= GB_MAX_DIM; i++) {
        char        key[16];
        const char *v;
        int         n;

        axkey(key, sizeof key, "n", i);
        v = gb_dict_get(&f->dict, key);
        if (v != NULL && gb_parse_int(v, &n) && n >= 0) nd = i;
    }
    return nd;
}

gb_axis gb_axis_get(const gb_file *f, int i)
{
    gb_axis ax;
    char    key[16];
    const char *v;

    ax.n = 0; ax.d = 0.0; ax.o = 0.0; ax.label = NULL; ax.unit = NULL;
    if (f == NULL || i < 1 || i > gb_ndim(f)) return ax;

    ax.n = 1; ax.d = 1.0; ax.o = 0.0;

    axkey(key, sizeof key, "n", i);
    v = gb_dict_get(&f->dict, key);
    if (v != NULL) gb_parse_int(v, &ax.n);

    axkey(key, sizeof key, "d", i);
    v = gb_dict_get(&f->dict, key);
    if (v != NULL) gb_parse_double(v, &ax.d);

    axkey(key, sizeof key, "o", i);
    v = gb_dict_get(&f->dict, key);
    if (v != NULL) gb_parse_double(v, &ax.o);

    axkey(key, sizeof key, "label", i);
    ax.label = gb_dict_get(&f->dict, key);
    axkey(key, sizeof key, "unit", i);
    ax.unit  = gb_dict_get(&f->dict, key);

    return ax;
}

int gb_axis_set(gb_file *f, int i, gb_axis ax, gb_error *err)
{
    char key[16];
    char num[GB_NUM_MAX];

    if (f == NULL) return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (i < 1 || i > GB_MAX_DIM)
        return gb_error_set(err, GB_E_RANGE, "axis %d outside 1..%d",
                            i, GB_MAX_DIM);
    if (f->flushed)
        return gb_error_set(err, GB_E_USAGE,
                            "header already written; axis %d is frozen", i);
    if (ax.n < 0)
        return gb_error_set(err, GB_E_RANGE, "axis %d has negative n %d", i, ax.n);

    snprintf(num, sizeof num, "%d", ax.n);
    axkey(key, sizeof key, "n", i);
    if (gb_dict_set(&f->dict, key, num, 0, err) != 0) return -1;

    gb_fmt_double(num, sizeof num, ax.d);
    axkey(key, sizeof key, "d", i);
    if (gb_dict_set(&f->dict, key, num, 0, err) != 0) return -1;

    gb_fmt_double(num, sizeof num, ax.o);
    axkey(key, sizeof key, "o", i);
    if (gb_dict_set(&f->dict, key, num, 0, err) != 0) return -1;

    axkey(key, sizeof key, "label", i);
    if (ax.label != NULL) {
        if (gb_dict_set(&f->dict, key, ax.label, 1, err) != 0) return -1;
    } else {
        gb_dict_del(&f->dict, key);
    }

    axkey(key, sizeof key, "unit", i);
    if (ax.unit != NULL) {
        if (gb_dict_set(&f->dict, key, ax.unit, 1, err) != 0) return -1;
    } else {
        gb_dict_del(&f->dict, key);
    }
    return 0;
}

gb_format gb_format_get(const gb_file *f)
{
    return (f == NULL) ? GB_FORMAT_UNKNOWN : f->fmt;
}

int gb_format_set(gb_file *f, gb_format fmt, gb_error *err)
{
    char num[GB_NUM_MAX];

    if (f == NULL) return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (f->flushed)
        return gb_error_set(err, GB_E_USAGE,
                            "header already written; data_format is frozen");
    if (gb_format_esize(fmt) == 0)
        return gb_error_set(err, GB_E_UNSUPPORTED, "unknown data format");

    f->fmt = fmt;
    if (gb_dict_set(&f->dict, "data_format", gb_format_name(fmt), 1, err) != 0)
        return -1;
    snprintf(num, sizeof num, "%zu", gb_format_esize(fmt));
    return gb_dict_set(&f->dict, "esize", num, 0, err);
}

size_t gb_esize(const gb_file *f)
{
    const char *v;
    int         n;

    if (f == NULL) return 0;
    v = gb_dict_get(&f->dict, "esize");
    if (v != NULL && gb_parse_int(v, &n) && n > 0) return (size_t)n;
    return gb_format_esize(f->fmt);
}

static int64_t product(const gb_file *f, int from)
{
    int64_t p = 1;
    int     nd = gb_ndim(f);
    int     i;

    for (i = from; i <= nd; i++) {
        int64_t n = gb_axis_get(f, i).n;

        if (n == 0) return 0;
        if (p > INT64_MAX / n) return -1;
        p *= n;
    }
    return p;
}

int64_t gb_size(const gb_file *f)
{
    if (f == NULL) return -1;
    return product(f, 1);
}

int64_t gb_leftsize(const gb_file *f, int i)
{
    if (f == NULL) return -1;
    if (i < 0)     return -1;
    return product(f, i + 1);
}

/* ---- header keys ------------------------------------------------------ */

int gb_get_string(const gb_file *f, const char *key, const char **out)
{
    const char *v;

    if (f == NULL || key == NULL) return 0;
    v = gb_dict_get(&f->dict, key);
    if (v == NULL) return 0;
    *out = v;
    return 1;
}

int gb_get_int(const gb_file *f, const char *key, int *out)
{
    const char *v;

    if (f == NULL || key == NULL) return 0;
    v = gb_dict_get(&f->dict, key);
    return (v != NULL) && gb_parse_int(v, out);
}

int gb_get_int64(const gb_file *f, const char *key, int64_t *out)
{
    const char *v;

    if (f == NULL || key == NULL) return 0;
    v = gb_dict_get(&f->dict, key);
    return (v != NULL) && gb_parse_int64(v, out);
}

int gb_get_float(const gb_file *f, const char *key, double *out)
{
    const char *v;

    if (f == NULL || key == NULL) return 0;
    v = gb_dict_get(&f->dict, key);
    return (v != NULL) && gb_parse_double(v, out);
}

static int put_guard(const gb_file *f, const char *key, gb_error *err)
{
    if (f == NULL || key == NULL)
        return gb_error_set(err, GB_E_USAGE, "null file handle or key");
    if (f->flushed)
        return gb_error_set(err, GB_E_USAGE,
                            "header already written; key '%s' is frozen", key);
    return 0;
}

int gb_put_string(gb_file *f, const char *key, const char *val, gb_error *err)
{
    if (put_guard(f, key, err) != 0) return -1;
    return gb_dict_set(&f->dict, key, val, 1, err);
}

int gb_put_int(gb_file *f, const char *key, int val, gb_error *err)
{
    char num[GB_NUM_MAX];

    if (put_guard(f, key, err) != 0) return -1;
    snprintf(num, sizeof num, "%d", val);
    return gb_dict_set(&f->dict, key, num, 0, err);
}

int gb_put_int64(gb_file *f, const char *key, int64_t val, gb_error *err)
{
    char num[GB_NUM_MAX];

    if (put_guard(f, key, err) != 0) return -1;
    snprintf(num, sizeof num, "%lld", (long long)val);
    return gb_dict_set(&f->dict, key, num, 0, err);
}

int gb_put_float(gb_file *f, const char *key, double val, gb_error *err)
{
    char num[GB_NUM_MAX];

    if (put_guard(f, key, err) != 0) return -1;
    gb_fmt_double(num, sizeof num, val);
    return gb_dict_set(&f->dict, key, num, 0, err);
}

int gb_key_count(const gb_file *f)
{
    return (f == NULL) ? 0 : gb_dict_count(&f->dict);
}

const char *gb_key_at(const gb_file *f, int idx)
{
    return (f == NULL) ? NULL : gb_dict_key_at(&f->dict, idx);
}

const char *gb_payload_path(const gb_file *f)
{
    return (f == NULL) ? NULL : f->pay_path;
}

int64_t gb_payload_offset(const gb_file *f)
{
    return (f == NULL) ? -1 : f->pay_off;
}

int64_t gb_payload_bytes(const gb_file *f)
{
    struct stat st;
    off_t       here;
    off_t       end;

    if (f == NULL) return -1;

    /* a sidecar can be measured without being opened, which is what
     * lets a header-only handle still report whether the payload is
     * there and whether it is the size the header claims. */
    if (f->pay_path != NULL) {
        if (stat(f->pay_path, &st) != 0) return -1;
        return (int64_t)st.st_size;
    }

    if (f->pay_fp == NULL) return -1;

    /* inline payload: measure the stream and subtract the header. */
    here = ftello(f->pay_fp);
    if (here < 0)                                  return -1;
    if (fseeko(f->pay_fp, 0, SEEK_END) != 0)       return -1;
    end = ftello(f->pay_fp);
    if (fseeko(f->pay_fp, here, SEEK_SET) != 0)    return -1;
    if (end < f->pay_off)                          return -1;
    return (int64_t)end - f->pay_off;
}

/* ---- open for read ----------------------------------------------------- */

static gb_file *alloc_handle(gb_error *err)
{
    gb_file *f = calloc(1, sizeof *f);

    if (f == NULL) {
        gb_error_set(err, GB_E_NOMEM, "cannot allocate file handle");
        return NULL;
    }
    gb_dict_init(&f->dict);
    f->fmt     = GB_NATIVE_FLOAT;
    f->pay_off = 0;
    return f;
}

static void free_handle(gb_file *f)
{
    int i;

    if (f == NULL) return;
    gb_dict_free(&f->dict);
    if (f->own_hdr && f->hdr_fp != NULL) fclose(f->hdr_fp);
    if (f->own_pay && f->pay_fp != NULL) fclose(f->pay_fp);
    for (i = 0; i < f->nhist; i++) free(f->hist[i]);
    free(f->hist);
    free(f->stamp);
    free(f->pay_path);
    free(f->in_val);
    free(f->push);
    free(f);
}

/* ---- the history line ------------------------------------------------- */

/* a history line opens with "# " and renders every = as :, so no
 * token in it can parse as a key binding (docs/specs/rsf-v1.md, the
 * history-line section). the reader keeps such lines verbatim; the
 * writer re-emits them ahead of its own stamp, so lineage reads top
 * to bottom. */
#define GB_HIST_MARK     "# "
#define GB_HIST_MARK_LEN 2

static int hist_push(gb_file *f, const char *line, size_t len,
                     gb_error *err)
{
    char *copy;

    if (f->nhist == f->hist_cap) {
        int    cap = (f->hist_cap == 0) ? 4 : f->hist_cap * 2;
        char **p   = realloc(f->hist, (size_t)cap * sizeof *p);

        if (p == NULL)
            return gb_error_set(err, GB_E_NOMEM, "cannot keep history");
        f->hist     = p;
        f->hist_cap = cap;
    }
    copy = malloc(len + 1);
    if (copy == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot keep history");
    memcpy(copy, line, len);
    copy[len] = '\0';
    f->hist[f->nhist++] = copy;
    return 0;
}

static int collect_history(gb_file *f, const char *text, size_t len,
                           gb_error *err)
{
    size_t beg = 0;
    size_t i;

    for (i = 0; i <= len; i++) {
        if (i == len || text[i] == '\n') {
            if (i - beg > GB_HIST_MARK_LEN &&
                memcmp(text + beg, GB_HIST_MARK, GB_HIST_MARK_LEN) == 0 &&
                hist_push(f, text + beg, i - beg, err) != 0)
                return -1;
            beg = i + 1;
        }
    }
    return 0;
}

int gb_history_count(const gb_file *f)
{
    return (f == NULL) ? 0 : f->nhist;
}

const char *gb_history_at(const gb_file *f, int i)
{
    if (f == NULL || i < 0 || i >= f->nhist) return NULL;
    return f->hist[i];
}

int gb_history_add(gb_file *f, const char *line, gb_error *err)
{
    if (f == NULL || line == NULL)
        return gb_error_set(err, GB_E_USAGE, "null history line");
    if (f->writing && f->flushed)
        return gb_error_set(err, GB_E_USAGE,
                            "header already written; history is frozen");
    return hist_push(f, line, strlen(line), err);
}

int gb_history_stamp(gb_file *f, const char *line, gb_error *err)
{
    char *copy;

    if (f == NULL || line == NULL)
        return gb_error_set(err, GB_E_USAGE, "null history line");
    if (!f->writing)
        return gb_error_set(err, GB_E_USAGE, "handle is read-only");
    if (f->flushed)
        return gb_error_set(err, GB_E_USAGE,
                            "header already written; history is frozen");
    copy = dup_str(line);
    if (copy == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot keep history");
    free(f->stamp);
    f->stamp = copy;
    return 0;
}

/* locate the three-byte separator inside buf, scanning from `from`. */
static long find_sep(const unsigned char *buf, size_t len, size_t from)
{
    while (from + GB_SEP_LEN <= len) {
        const unsigned char *hit = memchr(buf + from, 0x0c, len - from);

        if (hit == NULL) return -1;
        from = (size_t)(hit - buf);
        if (from + GB_SEP_LEN > len) return -1;
        if (memcmp(buf + from, GB_SEP, GB_SEP_LEN) == 0) return (long)from;
        from++;
    }
    return -1;
}

/* read header text up to the separator, or to end of stream when the
 * payload lives in a sidecar. bytes taken past the separator become the
 * pushback buffer, which matters only for a non-seekable stream. */
static int slurp_header(gb_file *f, char **text, size_t *tlen, long *sep,
                        gb_error *err)
{
    size_t         cap = 8192;
    size_t         len = 0;
    unsigned char *buf = malloc(cap);

    if (buf == NULL) return gb_error_set(err, GB_E_NOMEM, "cannot buffer header");
    *sep = -1;

    for (;;) {
        size_t scan_from;
        size_t got;
        long   at;

        if (len == cap) {
            unsigned char *p;

            if (cap >= GB_HDR_MAX) break;
            cap = (cap * 2 > GB_HDR_MAX) ? GB_HDR_MAX : cap * 2;
            p   = realloc(buf, cap);
            if (p == NULL) {
                free(buf);
                return gb_error_set(err, GB_E_NOMEM, "cannot grow header buffer");
            }
            buf = p;
        }

        got = fread(buf + len, 1, cap - len, f->hdr_fp);
        if (got == 0) {
            if (ferror(f->hdr_fp)) {
                free(buf);
                return gb_error_set(err, GB_E_IO, "cannot read header");
            }
            break;
        }

        scan_from = (len >= GB_SEP_LEN - 1) ? len - (GB_SEP_LEN - 1) : 0;
        len      += got;
        at        = find_sep(buf, len, scan_from);
        if (at >= 0) { *sep = at; break; }
    }

    if (*sep >= 0) {
        size_t after = (size_t)*sep + GB_SEP_LEN;

        f->pay_off  = (int64_t)after;
        f->push_len = len - after;
        f->push_pos = 0;
        if (f->push_len > 0) {
            f->push = malloc(f->push_len);
            if (f->push == NULL) {
                free(buf);
                return gb_error_set(err, GB_E_NOMEM, "cannot buffer payload head");
            }
            memcpy(f->push, buf + after, f->push_len);
        }
        *tlen = (size_t)*sep;
    } else {
        *tlen = len;
    }

    *text = (char *)buf;
    return 0;
}

#ifndef GB_PATH_MAX
#define GB_PATH_MAX 4096
#endif

/* recover the path behind an open descriptor, when it names a regular
 * file. a header arriving on a redirected stream still has a file
 * behind it, and knowing which one lets a relative in= resolve against
 * that file's own directory, which is what it means, instead of
 * against whatever directory the reader happens to be sitting in.
 *
 * a pipe has no such path, which the S_ISREG test rejects. anything
 * this cannot answer falls back to the working directory, so a wrong
 * guess here costs nothing that was not already lost. */
static int fd_path(int fd, char *buf, size_t cap)
{
    struct stat st;

    if (fd < 0)                                  return -1;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) return -1;

#if defined(__APPLE__)
    if (cap < PATH_MAX)                          return -1;
    return (fcntl(fd, F_GETPATH, buf) == -1) ? -1 : 0;
#elif defined(__linux__)
    {
        char    link[64];
        ssize_t n;

        snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
        n = readlink(link, buf, cap - 1);
        if (n < 0) return -1;
        buf[n] = '\0';
        /* a since-deleted file reads back with a suffix; the open that
         * follows would fail anyway, and the caller falls back. */
        return 0;
    }
#else
    (void)buf;
    (void)cap;
    return -1;
#endif
}

/* join the directory of the header path with a relative in= value. */
static char *resolve_sidecar(const char *hdr_path, const char *in_val)
{
    const char *slash;
    size_t      dlen;
    char       *out;

    if (in_val[0] == '/' || hdr_path == NULL) return dup_str(in_val);

    slash = strrchr(hdr_path, '/');
    if (slash == NULL) return dup_str(in_val);

    dlen = (size_t)(slash - hdr_path) + 1;
    out  = malloc(dlen + strlen(in_val) + 1);
    if (out == NULL) return NULL;
    memcpy(out, hdr_path, dlen);
    strcpy(out + dlen, in_val);
    return out;
}

/* a payload whose size can be measured must hold exactly the bytes the
 * header declares, or the open fails. before this guard, a truncated
 * file was refused by `in` but silently accepted by every tool that
 * reads data, so `dd` and `cp` would propagate a payload shorter than
 * its own header claims and exit 0. checked here, once, so a tool
 * cannot forget it. ascii has no fixed element size, and a pipe cannot
 * be measured before it is read; both are skipped, and a short pipe
 * still surfaces as a short read. header-only opens skip it on
 * purpose: their point is that a broken file can be described. */
static int payload_bytes_guard(gb_file *f, gb_error *err)
{
    int64_t have;
    int64_t want;

    if (f->fmt == GB_ASCII_FLOAT) return 0;
    have = gb_payload_bytes(f);
    if (have < 0) return 0;
    want = gb_size(f) * (int64_t)gb_esize(f);
    if (have != want) {
        gb_error_set(err, GB_E_FORMAT,
                     "payload '%s' holds %lld bytes, header declares %lld",
                     (f->pay_path != NULL) ? f->pay_path : "(inline)",
                     (long long)have, (long long)want);
        return -1;
    }
    return 0;
}

static gb_file *open_read_impl(const char *path, int want_payload, gb_error *err)
{
    gb_file    *f;
    char       *text = NULL;
    size_t      tlen = 0;
    long        sep  = -1;
    const char *fmt_name;
    const char *in_val;
    const char *resolve_from;
    char        stream_path[GB_PATH_MAX];

    gb_error_clear(err);
    f = alloc_handle(err);
    if (f == NULL) return NULL;

    if (path == NULL) {
        f->hdr_fp  = stdin;
        f->own_hdr = 0;
    } else {
        f->hdr_fp = fopen(path, "rb");
        if (f->hdr_fp == NULL) {
            gb_error_set(err, GB_E_IO, "cannot open '%s'", path);
            free_handle(f);
            return NULL;
        }
        f->own_hdr = 1;
    }

    if (slurp_header(f, &text, &tlen, &sep, err) != 0) {
        free_handle(f);
        return NULL;
    }
    if (gb_hdr_parse(&f->dict, text, tlen, err) != 0) {
        free(text);
        free_handle(f);
        return NULL;
    }
    if (collect_history(f, text, tlen, err) != 0) {
        free(text);
        free_handle(f);
        return NULL;
    }
    free(text);

    fmt_name = gb_dict_get(&f->dict, "data_format");
    if (fmt_name == NULL) {
        f->fmt = GB_NATIVE_FLOAT;
    } else {
        f->fmt = gb_format_parse(fmt_name);
        if (f->fmt == GB_FORMAT_UNKNOWN) {
            gb_error_set(err, GB_E_UNSUPPORTED,
                         "unsupported data_format '%s'", fmt_name);
            free_handle(f);
            return NULL;
        }
    }

    if (gb_ndim(f) == 0) {
        gb_error_set(err, GB_E_FORMAT, "header declares no axes");
        free_handle(f);
        return NULL;
    }

    if (sep >= 0) {
        f->inlined = 1;
        f->pay_fp  = f->hdr_fp;
        f->own_pay = 0;
        /* a seekable stream needs no pushback: rewind to the payload
         * start and let ordinary reads and gb_seek work from there. */
        if (seekable(f->pay_fp) &&
            fseeko(f->pay_fp, (off_t)f->pay_off, SEEK_SET) == 0) {
            free(f->push);
            f->push     = NULL;
            f->push_len = 0;
            f->push_pos = 0;
        }
        if (want_payload && payload_bytes_guard(f, err) != 0) {
            free_handle(f);
            return NULL;
        }
        return f;
    }

    in_val = gb_dict_get(&f->dict, "in");
    if (in_val == NULL) {
        gb_error_set(err, GB_E_FORMAT, "header has no in= key");
        free_handle(f);
        return NULL;
    }
    if (strcmp(in_val, "stdin") == 0) {
        gb_error_set(err, GB_E_FORMAT,
                     "in=stdin but the stream holds no payload separator");
        free_handle(f);
        return NULL;
    }

    /* prefer the header's own directory. when the header came in on a
     * redirected stream there is no path argument, but the descriptor
     * still knows which file it is reading. */
    resolve_from = path;
    if (resolve_from == NULL &&
        fd_path(fileno(f->hdr_fp), stream_path, sizeof stream_path) == 0)
        resolve_from = stream_path;

    f->pay_path = resolve_sidecar(resolve_from, in_val);
    if (f->pay_path == NULL) {
        gb_error_set(err, GB_E_NOMEM, "cannot resolve payload path");
        free_handle(f);
        return NULL;
    }

    /* a header-only open stops here: the caller wanted the metadata and
     * gets to decide for itself what a missing payload means. */
    if (!want_payload) return f;

    f->pay_fp = fopen(f->pay_path, "rb");

    /* the recovered directory is a better guess, not a promise. if the
     * sidecar is not there, fall back to the working directory. */
    if (f->pay_fp == NULL && resolve_from == stream_path) {
        free(f->pay_path);
        f->pay_path = dup_str(in_val);
        if (f->pay_path == NULL) {
            gb_error_set(err, GB_E_NOMEM, "cannot resolve payload path");
            free_handle(f);
            return NULL;
        }
        f->pay_fp = fopen(f->pay_path, "rb");
    }

    if (f->pay_fp == NULL) {
        gb_error_set(err, GB_E_IO, "cannot open payload '%s'", f->pay_path);
        free_handle(f);
        return NULL;
    }
    f->own_pay = 1;
    f->pay_off = 0;
    if (payload_bytes_guard(f, err) != 0) {
        free_handle(f);
        return NULL;
    }
    return f;
}

gb_file *gb_open_read(const char *path, gb_error *err)
{
    return open_read_impl(path, 1, err);
}

gb_file *gb_open_header(const char *path, gb_error *err)
{
    return open_read_impl(path, 0, err);
}

/* ---- open for write ---------------------------------------------------- */

static const char *base_of(const char *path)
{
    const char *slash = strrchr(path, '/');

    return (slash == NULL) ? path : slash + 1;
}

/* the sidecar goes under $DATAPATH when that is set, and beside the
 * header when it is not. a sibling is recorded as a bare relative name
 * so that moving the pair together keeps it readable.
 *
 * a $DATAPATH sidecar is recorded as an absolute path instead. it has
 * to be: a relative in= is resolved against the header's directory on
 * read, but a relative $DATAPATH is relative to the writer's working
 * directory, and those are not the same place. absolutizing here is
 * also what the reference writer does (docs/specs/rsf-v1.md, second
 * pass). */
static int plan_sidecar(gb_file *f, const char *path, gb_error *err)
{
    const char *datapath = getenv("DATAPATH");
    const char *base     = base_of(path);
    char        abs[2048];
    size_t      dlen;
    int         need_slash;

    if (datapath == NULL || datapath[0] == '\0') {
        size_t n = strlen(path);

        f->pay_path = malloc(n + 2);
        if (f->pay_path == NULL)
            return gb_error_set(err, GB_E_NOMEM, "cannot plan sidecar path");
        memcpy(f->pay_path, path, n);
        f->pay_path[n]     = '@';
        f->pay_path[n + 1] = '\0';

        n = strlen(base);
        f->in_val = malloc(n + 2);
        if (f->in_val == NULL)
            return gb_error_set(err, GB_E_NOMEM, "cannot plan sidecar path");
        memcpy(f->in_val, base, n);
        f->in_val[n]     = '@';
        f->in_val[n + 1] = '\0';
        return 0;
    }

    if (datapath[0] != '/') {
        char cwd[1024];

        if (getcwd(cwd, sizeof cwd) == NULL)
            return gb_error_set(err, GB_E_IO,
                                "cannot resolve a relative DATAPATH");
        if ((size_t)snprintf(abs, sizeof abs, "%s/%s", cwd, datapath)
                >= sizeof abs)
            return gb_error_set(err, GB_E_RANGE, "DATAPATH is too long");
        datapath = abs;
    }

    dlen       = strlen(datapath);
    need_slash = (datapath[dlen - 1] != '/');
    f->pay_path = malloc(dlen + (size_t)need_slash + strlen(base) + 2);
    if (f->pay_path == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot plan sidecar path");
    memcpy(f->pay_path, datapath, dlen);
    if (need_slash) f->pay_path[dlen++] = '/';
    strcpy(f->pay_path + dlen, base);
    strcat(f->pay_path, "@");

    f->in_val = dup_str(f->pay_path);
    if (f->in_val == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot plan sidecar path");
    return 0;
}

gb_file *gb_open_write(const char *path, gb_error *err)
{
    gb_file *f;

    gb_error_clear(err);
    f = alloc_handle(err);
    if (f == NULL) return NULL;

    f->writing = 1;
    if (gb_format_set(f, GB_NATIVE_FLOAT, err) != 0) {
        free_handle(f);
        return NULL;
    }

    if (path == NULL) {
        f->hdr_fp  = stdout;
        f->own_hdr = 0;
        f->inlined = 1;
        f->in_val  = dup_str("stdin");
        if (f->in_val == NULL) {
            gb_error_set(err, GB_E_NOMEM, "cannot record in= value");
            free_handle(f);
            return NULL;
        }
        return f;
    }

    if (plan_sidecar(f, path, err) != 0) {
        free_handle(f);
        return NULL;
    }
    f->hdr_fp = fopen(path, "wb");
    if (f->hdr_fp == NULL) {
        gb_error_set(err, GB_E_IO, "cannot create '%s'", path);
        free_handle(f);
        return NULL;
    }
    f->own_hdr = 1;
    return f;
}

static int emit_kv(FILE *fp, const char *key, const char *val, int quoted)
{
    if (fprintf(fp, "%s=", key) < 0) return -1;
    if (quoted) return gb_hdr_fput_quoted(fp, val);
    return (fputs(val, fp) == EOF) ? -1 : 0;
}

static int emit_key(gb_file *f, const char *key)
{
    const char *v = gb_dict_get(&f->dict, key);

    if (v == NULL) return 0;
    if (emit_kv(f->hdr_fp, key, v, gb_dict_quoted(&f->dict, key)) != 0) return -1;
    return (fputc('\n', f->hdr_fp) == EOF) ? -1 : 0;
}

int gb_flush_header(gb_file *f, gb_error *err)
{
    int nd;
    int i;
    int k;

    if (f == NULL)   return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (!f->writing) return gb_error_set(err, GB_E_USAGE, "handle is read-only");
    if (f->flushed)  return 0;

    if (gb_dict_set(&f->dict, "in", f->in_val, 1, err) != 0) return -1;

    nd = gb_ndim(f);
    if (nd == 0) return gb_error_set(err, GB_E_FORMAT, "no axes set");

    /* history first: inherited lines in order, then this writer's own
     * stamp, so lineage reads top to bottom. all of it is prose to
     * every parser. */
    for (k = 0; k < f->nhist; k++) {
        if (fputs(f->hist[k], f->hdr_fp) == EOF ||
            fputc('\n', f->hdr_fp) == EOF)
            return gb_error_set(err, GB_E_IO, "cannot write header");
    }
    if (f->stamp != NULL &&
        (fputs(f->stamp, f->hdr_fp) == EOF ||
         fputc('\n', f->hdr_fp) == EOF))
        return gb_error_set(err, GB_E_IO, "cannot write header");

    /* free keys first, shape keys last: the last binding wins, so the
     * shape a caller declared cannot be shadowed by a stray key. */
    for (k = 0; k < gb_dict_count(&f->dict); k++) {
        const char *key = gb_dict_key_at(&f->dict, k);

        if (is_reserved(key)) continue;
        if (emit_kv(f->hdr_fp, key, gb_dict_val_at(&f->dict, k),
                    gb_dict_quoted(&f->dict, key)) != 0 ||
            fputc('\n', f->hdr_fp) == EOF)
            return gb_error_set(err, GB_E_IO, "cannot write header");
    }

    for (i = 1; i <= nd; i++) {
        static const char *stems[] = { "n", "d", "o", "label", "unit" };
        size_t s;

        for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
            char key[16];

            axkey(key, sizeof key, stems[s], i);
            if (emit_key(f, key) != 0)
                return gb_error_set(err, GB_E_IO, "cannot write header");
        }
    }

    if (emit_key(f, "esize")       != 0 ||
        emit_key(f, "data_format") != 0 ||
        emit_key(f, "in")          != 0)
        return gb_error_set(err, GB_E_IO, "cannot write header");

    if (f->inlined) {
        /* a blank line closes the header text, then the separator, then
         * the payload, all in the one stream. */
        if (fputc('\n', f->hdr_fp) == EOF ||
            fwrite(GB_SEP, 1, GB_SEP_LEN, f->hdr_fp) != GB_SEP_LEN)
            return gb_error_set(err, GB_E_IO, "cannot write payload separator");
        f->pay_fp  = f->hdr_fp;
        f->own_pay = 0;
        f->pay_off = ftello(f->hdr_fp);
        if (f->pay_off < 0) f->pay_off = 0;
    } else {
        if (fflush(f->hdr_fp) != 0)
            return gb_error_set(err, GB_E_IO, "cannot write header");
        f->pay_fp = fopen(f->pay_path, "wb");
        if (f->pay_fp == NULL)
            return gb_error_set(err, GB_E_IO,
                                "cannot create payload '%s'", f->pay_path);
        f->own_pay = 1;
        f->pay_off = 0;
    }

    f->flushed = 1;
    return 0;
}

/* ---- byte plumbing ----------------------------------------------------- */

static size_t src_read(gb_file *f, void *buf, size_t nbytes)
{
    unsigned char *out = buf;
    size_t         got = 0;

    if (f->push != NULL && f->push_pos < f->push_len) {
        size_t avail = f->push_len - f->push_pos;
        size_t take  = (avail < nbytes) ? avail : nbytes;

        memcpy(out, f->push + f->push_pos, take);
        f->push_pos += take;
        got          = take;
    }
    if (got < nbytes) got += fread(out + got, 1, nbytes - got, f->pay_fp);
    return got;
}

static int src_getc(gb_file *f)
{
    if (f->push != NULL && f->push_pos < f->push_len)
        return f->push[f->push_pos++];
    return fgetc(f->pay_fp);
}

/* every read entry point funnels through here: it validates the mode,
 * the element type, and the multiplication that turns elements into
 * bytes. */
static int io_guard(gb_file *f, int writing, gb_format want_a, gb_format want_b,
                    gb_format want_c, size_t nelem, gb_error *err)
{
    if (f == NULL) return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (writing && !f->writing)
        return gb_error_set(err, GB_E_USAGE, "handle is read-only");
    if (!writing && f->writing)
        return gb_error_set(err, GB_E_USAGE, "handle is write-only");
    if (f->fmt != want_a && f->fmt != want_b && f->fmt != want_c)
        return gb_error_set(err, GB_E_FORMAT,
                            "data_format is %s; convert explicitly",
                            gb_format_name(f->fmt));
    if (nelem > (size_t)INT64_MAX / 8)
        return gb_error_set(err, GB_E_RANGE, "element count too large");
    if (writing && !f->flushed && gb_flush_header(f, err) != 0) return -1;
    if (!writing && f->pay_fp == NULL)
        return gb_error_set(err, GB_E_IO, "no payload stream");
    return 0;
}

static ssize_t read_fixed(gb_file *f, void *buf, size_t nelem, size_t width,
                          gb_error *err)
{
    size_t want = nelem * width;
    size_t got  = src_read(f, buf, want);

    if (got < want && ferror(f->pay_fp))
        return gb_error_set(err, GB_E_IO, "cannot read payload");
    f->bpos += (int64_t)got;
    return (ssize_t)(got / width);
}

static ssize_t write_fixed(gb_file *f, const void *buf, size_t nelem,
                           size_t width, gb_error *err)
{
    size_t put = fwrite(buf, 1, nelem * width, f->pay_fp);

    if (put != nelem * width)
        return gb_error_set(err, GB_E_IO, "cannot write payload");
    f->bpos += (int64_t)put;
    return (ssize_t)nelem;
}

/* ---- ascii payload ------------------------------------------------------ */

static ssize_t read_ascii(gb_file *f, float *buf, size_t n, gb_error *err)
{
    size_t i;

    for (i = 0; i < n; i++) {
        char   tok[64];
        size_t k = 0;
        int    c;

        do { c = src_getc(f); } while (c != EOF && isspace(c));
        if (c == EOF) break;

        while (c != EOF && !isspace(c)) {
            if (k + 1 < sizeof tok) tok[k++] = (char)c;
            c = src_getc(f);
        }
        tok[k] = '\0';

        if (!gb_parse_float(tok, &buf[i])) {
            f->epos += (int64_t)i;
            return gb_error_set(err, GB_E_PARSE,
                                "bad ascii token '%s' at element %lld",
                                tok, (long long)f->epos);
        }
    }
    f->epos += (int64_t)i;
    return (ssize_t)i;
}

/* eight tokens per line, each followed by a space, matching the layout
 * the reference writer uses so that diffs between the two line up. */
static ssize_t write_ascii(gb_file *f, const float *buf, size_t n, gb_error *err)
{
    size_t i;

    for (i = 0; i < n; i++) {
        char tok[GB_NUM_MAX];

        if (gb_fmt_float(tok, sizeof tok, buf[i]) < 0)
            return gb_error_set(err, GB_E_RANGE, "cannot format element %zu", i);
        if (fprintf(f->pay_fp, "%s ", tok) < 0)
            return gb_error_set(err, GB_E_IO, "cannot write payload");
        if (++f->acol == 8) {
            if (fputc('\n', f->pay_fp) == EOF)
                return gb_error_set(err, GB_E_IO, "cannot write payload");
            f->acol = 0;
        }
    }
    f->epos += (int64_t)n;
    return (ssize_t)n;
}

/* ---- typed bulk io ------------------------------------------------------ */

ssize_t gb_read_floats(gb_file *f, float *buf, size_t n, gb_error *err)
{
    ssize_t got;

    if (io_guard(f, 0, GB_NATIVE_FLOAT, GB_XDR_FLOAT, GB_ASCII_FLOAT, n, err) != 0)
        return -1;
    if (f->fmt == GB_ASCII_FLOAT) return read_ascii(f, buf, n, err);

    got = read_fixed(f, buf, n, 4, err);
    if (got > 0 && f->fmt == GB_XDR_FLOAT && host_is_le())
        swap32(buf, (size_t)got);
    return got;
}

ssize_t gb_write_floats(gb_file *f, const float *buf, size_t n, gb_error *err)
{
    size_t done = 0;

    if (io_guard(f, 1, GB_NATIVE_FLOAT, GB_XDR_FLOAT, GB_ASCII_FLOAT, n, err) != 0)
        return -1;
    if (f->fmt == GB_ASCII_FLOAT)  return write_ascii(f, buf, n, err);
    if (f->fmt == GB_NATIVE_FLOAT) return write_fixed(f, buf, n, 4, err);

    while (done < n) {
        float  chunk[GB_CHUNK];
        size_t take = n - done;

        if (take > GB_CHUNK) take = GB_CHUNK;
        memcpy(chunk, buf + done, take * 4);
        if (host_is_le()) swap32(chunk, take);
        if (write_fixed(f, chunk, take, 4, err) < 0) return -1;
        done += take;
    }
    return (ssize_t)n;
}

ssize_t gb_read_ints(gb_file *f, int32_t *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 0, GB_NATIVE_INT, GB_NATIVE_INT, GB_NATIVE_INT, n, err) != 0)
        return -1;
    return read_fixed(f, buf, n, 4, err);
}

ssize_t gb_write_ints(gb_file *f, const int32_t *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 1, GB_NATIVE_INT, GB_NATIVE_INT, GB_NATIVE_INT, n, err) != 0)
        return -1;
    return write_fixed(f, buf, n, 4, err);
}

ssize_t gb_read_uchars(gb_file *f, uint8_t *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 0, GB_NATIVE_UCHAR, GB_NATIVE_UCHAR, GB_NATIVE_UCHAR, n, err) != 0)
        return -1;
    return read_fixed(f, buf, n, 1, err);
}

ssize_t gb_write_uchars(gb_file *f, const uint8_t *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 1, GB_NATIVE_UCHAR, GB_NATIVE_UCHAR, GB_NATIVE_UCHAR, n, err) != 0)
        return -1;
    return write_fixed(f, buf, n, 1, err);
}

ssize_t gb_read_complex(gb_file *f, gb_complex *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 0, GB_NATIVE_COMPLEX, GB_NATIVE_COMPLEX, GB_NATIVE_COMPLEX,
                 n, err) != 0)
        return -1;
    return read_fixed(f, buf, n, 8, err);
}

ssize_t gb_write_complex(gb_file *f, const gb_complex *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 1, GB_NATIVE_COMPLEX, GB_NATIVE_COMPLEX, GB_NATIVE_COMPLEX,
                 n, err) != 0)
        return -1;
    return write_fixed(f, buf, n, 8, err);
}

ssize_t gb_read_raw(gb_file *f, void *buf, size_t nbytes, gb_error *err)
{
    size_t got;

    if (f == NULL)   return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (f->writing)  return gb_error_set(err, GB_E_USAGE, "handle is write-only");
    if (f->fmt == GB_ASCII_FLOAT)
        return gb_error_set(err, GB_E_FORMAT,
                            "ascii_float has no fixed-width payload");
    if (f->pay_fp == NULL) return gb_error_set(err, GB_E_IO, "no payload stream");

    got = src_read(f, buf, nbytes);
    if (got < nbytes && ferror(f->pay_fp))
        return gb_error_set(err, GB_E_IO, "cannot read payload");
    f->bpos += (int64_t)got;
    return (ssize_t)got;
}

ssize_t gb_write_raw(gb_file *f, const void *buf, size_t nbytes, gb_error *err)
{
    size_t put;

    if (f == NULL)   return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (!f->writing) return gb_error_set(err, GB_E_USAGE, "handle is read-only");
    if (f->fmt == GB_ASCII_FLOAT)
        return gb_error_set(err, GB_E_FORMAT,
                            "ascii_float has no fixed-width payload");
    if (!f->flushed && gb_flush_header(f, err) != 0) return -1;

    put = fwrite(buf, 1, nbytes, f->pay_fp);
    if (put != nbytes) return gb_error_set(err, GB_E_IO, "cannot write payload");
    f->bpos += (int64_t)put;
    return (ssize_t)put;
}

/* ---- positioning --------------------------------------------------------- */

int gb_seek(gb_file *f, int64_t element_offset, gb_whence whence, gb_error *err)
{
    size_t  esize;
    int64_t target;
    int64_t total;

    if (f == NULL) return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (f->fmt == GB_ASCII_FLOAT)
        return gb_error_set(err, GB_E_UNSUPPORTED,
                            "ascii_float elements are not fixed-width");
    if (f->writing && !f->flushed && gb_flush_header(f, err) != 0) return -1;
    if (f->pay_fp == NULL) return gb_error_set(err, GB_E_IO, "no payload stream");

    esize = gb_esize(f);
    if (esize == 0) return gb_error_set(err, GB_E_FORMAT, "element size is zero");

    switch (whence) {
    case GB_SEEK_SET: target = element_offset; break;
    case GB_SEEK_CUR: target = f->bpos / (int64_t)esize + element_offset; break;
    case GB_SEEK_END:
        total = gb_size(f);
        if (total < 0) return gb_error_set(err, GB_E_RANGE, "shape overflows");
        target = total + element_offset;
        break;
    default:
        return gb_error_set(err, GB_E_USAGE, "bad whence %d", (int)whence);
    }
    if (target < 0) return gb_error_set(err, GB_E_RANGE, "seek before start");

    if (fseeko(f->pay_fp, (off_t)(f->pay_off + target * (int64_t)esize),
               SEEK_SET) != 0)
        return gb_error_set(err, GB_E_IO, "stream does not support seeking");

    f->push_pos = f->push_len;
    f->bpos     = target * (int64_t)esize;
    return 0;
}

int64_t gb_tell(const gb_file *f)
{
    size_t esize;

    if (f == NULL) return -1;
    if (f->fmt == GB_ASCII_FLOAT) return f->epos;
    esize = gb_esize(f);
    return (esize == 0) ? -1 : f->bpos / (int64_t)esize;
}

/* ---- close ---------------------------------------------------------------- */

int gb_close(gb_file *f, gb_error *err)
{
    int rc = 0;

    if (f == NULL) return 0;

    if (f->writing) {
        if (!f->flushed && gb_flush_header(f, err) != 0) rc = -1;
        if (f->fmt == GB_ASCII_FLOAT && f->acol != 0 && f->pay_fp != NULL &&
            fputc('\n', f->pay_fp) == EOF)
            rc = gb_error_set(err, GB_E_IO, "cannot terminate ascii payload");
        if (f->pay_fp != NULL && fflush(f->pay_fp) != 0)
            rc = gb_error_set(err, GB_E_IO, "cannot flush payload");
        if (f->hdr_fp != NULL && f->hdr_fp != f->pay_fp &&
            fflush(f->hdr_fp) != 0)
            rc = gb_error_set(err, GB_E_IO, "cannot flush header");
    }

    free_handle(f);
    return rc;
}
