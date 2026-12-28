/* the rsf container: open, read, write, the binary layout rule, and the history line.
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
 * Decision:   docs/adr/0006-rsf-output-compatibility.md (binary byte
 *             identity and value equivalence; no history line).
 */
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <math.h>
#include <pwd.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "carry.h"
#include "dict.h"
#include "fmt.h"
#include "hdr.h"
#include "mirror.h"
#include "note.h"
#include "gb/file.h"

#define GB_CHUNK 4096           /* elements per scratch buffer */

/* the mirror's spelling of the user's home, and the caution a header
 * written under the root earns, with the header's path spliced in.
 * both stated once more in the python datapath module. */
#define GB_HOME_TAG     "myhome"
#define GB_SCRATCH_NOTE "note: '%s' is under GB_DATAPATH, where binaries " \
                        "live and work does not; keep headers and scripts " \
                        "in a backed-up directory"

/* what the reader says of a d<i> or o<i> that is not a number, which
 * it reads as its default all the same (docs/specs/rsf-v1.md, the two
 * readers on hostile headers): the file, the key, its raw token, the
 * key again and its default. the python reader says the same
 * (_num in the package's io/rsf.py). */
#define GB_NUMBER_NOTE  "note: '%s' has %s=%s, which is not a number, so " \
                        "it reads as the default, %s=%s; a number is "     \
                        "written like 0.004 or 4e-3, with no comma and "   \
                        "no unit"

struct gb_file {
    gb_dict   dict;

    FILE     *hdr_fp;
    FILE     *bin_fp;
    int       own_hdr;
    int       own_bin;
    char     *note;             /* what the open has to say, or null */

    int       writing;
    int       flushed;          /* write: header already emitted     */
    int       discarded;        /* write: abandoned, close writes nothing */
    int       inlined;          /* binary shares the header stream  */
    int64_t  *held;             /* write: the stream is a terminal and the
                                 * caller counts here what is held back */
    int       holding;          /* write: the binary is counted, not written */

    gb_format fmt;

    char     *hdr_path;         /* write: the header file, or null  */
    char     *bin_path;         /* binary path, null when inline    */
    int       hdr_made;         /* write: this handle made the file */
    int64_t   hdr_keep;         /* write: bytes of a redirected stdout that
                                 * are not this run's and a discard keeps;
                                 * -1 none, -2 not to be cut back at all */
    int       bin_made;         /* write: this handle made the binary */
    char     *mirror_root;      /* write: the resolved GB_DATAPATH, or null */
    char     *in_val;           /* what the in= key will record      */
    int64_t   bin_off;          /* byte offset of the binary start  */

    int64_t   bpos;             /* binary bytes read or written     */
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

/* path names the file behind descriptor fd: one device, one inode. a
 * descriptor on a pipe or a terminal names no file. */
static int names_fd(const char *path, int fd)
{
    struct stat sp, sf;

    if (fstat(fd, &sf) != 0 || !S_ISREG(sf.st_mode)) return 0;
    if (stat(path, &sp) != 0)                         return 0;
    return sp.st_dev == sf.st_dev && sp.st_ino == sf.st_ino;
}

/* the refusal an output that is the file on standard input earns:
 * fopen("wb") on it would empty the input under the reader, and the
 * discard that follows would take what was left. */
static int refuse_stdin_clash(const char *path, gb_error *err)
{
    return gb_error_set(err, GB_E_USAGE, "'%s' is the file on standard "
                        "input; a tool cannot read and overwrite one "
                        "file. write to another name, then mv", path);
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
    case GB_NATIVE_DOUBLE:  return "native_double";
    case GB_NATIVE_SHORT:   return "native_short";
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
    if (strcmp(name, "native_double")  == 0) return GB_NATIVE_DOUBLE;
    if (strcmp(name, "native_short")   == 0) return GB_NATIVE_SHORT;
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
    case GB_NATIVE_DOUBLE:  return 8;
    case GB_NATIVE_SHORT:   return 2;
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
    if ((ax.label != NULL && !gb_hdr_value_ok(ax.label)) ||
        (ax.unit  != NULL && !gb_hdr_value_ok(ax.unit)))
        return gb_error_set(err, GB_E_USAGE, "the label or unit of axis %d "
                            "holds a newline or the binary separator; a "
                            "header value is one line", i);

    snprintf(num, sizeof num, "%d", ax.n);
    axkey(key, sizeof key, "n", i);
    if (gb_dict_set(&f->dict, key, num, 0, err) != 0) return -1;

    if (gb_fmt_double(num, sizeof num, ax.d) < 0)
        return gb_error_set(err, GB_E_RANGE, "cannot format d%d", i);
    axkey(key, sizeof key, "d", i);
    if (gb_dict_set(&f->dict, key, num, 0, err) != 0) return -1;

    if (gb_fmt_double(num, sizeof num, ax.o) < 0)
        return gb_error_set(err, GB_E_RANGE, "cannot format o%d", i);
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

int64_t gb_shape_size(const int *n, int nd)
{
    int64_t p = 1;
    int     i;

    if (n == NULL && nd > 0) return -1;
    for (i = 0; i < nd; i++) {
        if (n[i] < 0)  return -1;
        if (n[i] == 0) return 0;
        if (p > INT64_MAX / n[i]) return -1;
        p *= n[i];
    }
    return p;
}

static int64_t product(const gb_file *f, int from)
{
    int n[GB_MAX_DIM];
    int nd = gb_ndim(f);
    int i;

    if (from < 1) from = 1;
    for (i = from; i <= nd; i++) n[i - from] = gb_axis_get(f, i).n;
    return gb_shape_size(n, nd - from + 1 > 0 ? nd - from + 1 : 0);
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
    /* a key the reader would not bind as that one key is never
     * written: with a newline, a blank or a quote in it the line
     * binds something else (gb_hdr_key_ok). */
    if (!gb_hdr_key_ok(key))
        return gb_error_set(err, GB_E_USAGE, "not a header key: a key is "
                            "letters, digits and underscores, not opening "
                            "with a digit, under %d characters",
                            GB_HDR_KEY_MAX);
    return 0;
}

int gb_put_string(gb_file *f, const char *key, const char *val, gb_error *err)
{
    if (put_guard(f, key, err) != 0) return -1;
    if (!gb_hdr_value_ok(val))
        return gb_error_set(err, GB_E_USAGE, "the value of '%s' holds a "
                            "newline or the binary separator; a header "
                            "value is one line", key);
    return gb_dict_set(&f->dict, key, val, 1, err);
}

int gb_put_text(gb_file *f, const char *key, const char *val, gb_error *err)
{
    const char *c;

    if (put_guard(f, key, err) != 0) return -1;
    if (val == NULL || val[0] == '\0' || !gb_hdr_value_ok(val))
        return gb_error_set(err, GB_E_USAGE, "the value of '%s' is not one "
                            "bare token", key);
    for (c = val; *c != '\0'; c++) {
        if (isspace((unsigned char)*c) || *c == '"' || *c == '\'' || *c == '=')
            return gb_error_set(err, GB_E_USAGE, "the value of '%s' is not "
                                "one bare token", key);
    }
    return gb_dict_set(&f->dict, key, val, 0, err);
}

int gb_put_carried(gb_file *f, const char *key, const char *val,
                   const gb_file *from, const char *src, gb_error *err)
{
    const char *had = (from == NULL || src == NULL)
                    ? NULL : gb_dict_get(&from->dict, src);

    if (had == NULL || !gb_hdr_value_bare(val) || strcmp(had, val) != 0 ||
        gb_dict_quoted(&from->dict, src))
        return gb_put_string(f, key, val, err);
    if (put_guard(f, key, err) != 0) return -1;
    return gb_dict_set(&f->dict, key, val, 0, err);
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
    if (gb_fmt_double(num, sizeof num, val) < 0)
        return gb_error_set(err, GB_E_RANGE, "cannot format the value of "
                            "'%s'", key);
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

const char *gb_open_note(const gb_file *f)
{
    return (f == NULL) ? NULL : f->note;
}

const char *gb_binary_path(const gb_file *f)
{
    return (f == NULL) ? NULL : f->bin_path;
}

int64_t gb_binary_offset(const gb_file *f)
{
    return (f == NULL) ? -1 : f->bin_off;
}

int64_t gb_binary_bytes(const gb_file *f)
{
    struct stat st;
    off_t       here;
    off_t       end;

    if (f == NULL) return -1;

    /* a binary can be measured without being opened, which is what
     * lets a header-only handle still report whether the binary is
     * there and whether it is the size the header claims. */
    if (f->bin_path != NULL) {
        if (stat(f->bin_path, &st) != 0) return -1;
        return (int64_t)st.st_size;
    }

    if (f->bin_fp == NULL) return -1;

    /* inline binary: measure the stream and subtract the header. */
    here = ftello(f->bin_fp);
    if (here < 0)                                  return -1;
    if (fseeko(f->bin_fp, 0, SEEK_END) != 0)       return -1;
    end = ftello(f->bin_fp);
    if (fseeko(f->bin_fp, here, SEEK_SET) != 0)    return -1;
    if (end < f->bin_off)                          return -1;
    return (int64_t)end - f->bin_off;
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
    f->fmt      = GB_NATIVE_FLOAT;
    f->bin_off  = 0;
    f->hdr_keep = -1;
    return f;
}

static void free_handle(gb_file *f)
{
    int i;

    if (f == NULL) return;
    gb_dict_free(&f->dict);
    if (f->own_hdr && f->hdr_fp != NULL) fclose(f->hdr_fp);
    if (f->own_bin && f->bin_fp != NULL) fclose(f->bin_fp);
    for (i = 0; i < f->nhist; i++) free(f->hist[i]);
    free(f->hist);
    free(f->stamp);
    free(f->note);
    free(f->mirror_root);
    free(f->hdr_path);
    free(f->bin_path);
    free(f->in_val);
    free(f->push);
    free(f);
}

/* ---- the history line ------------------------------------------------- */

/* a history line opens with "# " and renders every = as :, so no
 * token in it can parse as a key binding (docs/specs/rsf-v1.md, the
 * history-line section); another program's command line, prose that
 * carries key=value tokens, is a history line too, and binds nothing
 * (gb_hdr_line_kind). the reader keeps such lines verbatim; the
 * writer re-emits them ahead of its own stamp, so lineage reads top
 * to bottom. */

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
            if (i > beg &&
                gb_hdr_line_kind(text + beg, i - beg) == GB_LINE_HISTORY &&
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
    if (!gb_hdr_value_ok(line))
        return gb_error_set(err, GB_E_USAGE, "a history line is one line, "
                            "without the binary separator");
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
    if (!gb_hdr_value_ok(line))
        return gb_error_set(err, GB_E_USAGE, "a history line is one line, "
                            "without the binary separator");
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
 * binary lives in a binary. bytes taken past the separator become the
 * pushback buffer, which matters only for a non-seekable stream. */
static int slurp_header(gb_file *f, char **text, size_t *tlen, long *sep,
                        gb_error *err)
{
    size_t         cap   = 8192;
    size_t         len   = 0;
    unsigned char *buf   = malloc(cap);
    off_t          start = ftello(f->hdr_fp);

    if (buf == NULL) return gb_error_set(err, GB_E_NOMEM, "cannot buffer header");
    *sep = -1;

    for (;;) {
        size_t scan_from;
        size_t got;
        long   at;

        if (len == cap) {
            unsigned char *p;

            /* the cap: past it the text would be cut and the shape
             * misread, so a longer header is refused by name. a
             * stream that ends exactly here is whole and is kept. */
            if (cap >= GB_HDR_MAX) {
                if (fgetc(f->hdr_fp) != EOF) {
                    free(buf);
                    return gb_error_set(err, GB_E_FORMAT,
                                        "header exceeds 1 MiB, the cap, "
                                        "before any binary separator");
                }
                break;
            }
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
                return gb_error_set(err, GB_E_IO, "cannot read header: %s",
                                    strerror(errno));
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

        /* an offset in the stream, as gb_seek and the writer have it,
         * not in what this read took: a stream entered partway (a
         * shell that read a line of it first) has its binary that
         * much further on. a pipe has no offset and starts at 0. */
        f->bin_off  = (int64_t)(start > 0 ? start : 0) + (int64_t)after;
        f->push_len = len - after;
        f->push_pos = 0;
        if (f->push_len > 0) {
            f->push = malloc(f->push_len);
            if (f->push == NULL) {
                free(buf);
                return gb_error_set(err, GB_E_NOMEM, "cannot buffer binary head");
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

/* a binary whose size can be measured must hold exactly the bytes the
 * header declares, or the open fails. before this guard, a truncated
 * file was refused by `in` but silently accepted by every tool that
 * reads data, so `dd` and `cp` would propagate a binary shorter than
 * its own header claims and exit 0. checked here, once, so a tool
 * cannot forget it. ascii has no fixed element size, and a pipe cannot
 * be measured before it is read; both are skipped, and a short pipe
 * still surfaces as a short read. header-only opens skip it on
 * purpose: their point is that a broken file can be described. */
static int binary_bytes_guard(gb_file *f, const char *path,
                              gb_error *err)
{
    const char *name = (path != NULL) ? path : "stdin";
    int64_t     have;
    int64_t     want;

    if (f->fmt == GB_ASCII_FLOAT) return 0;
    have = gb_binary_bytes(f);
    if (have < 0) return 0;
    want = gb_size(f) * (int64_t)gb_esize(f);
    /* the header is named first, as in names it, so the refusal says
     * which file of several is short; the binary's path comes last,
     * where a message cut at its cap loses only the end of a path. */
    if (have != want && f->bin_path != NULL) {
        gb_error_set(err, GB_E_FORMAT,
                     "%s: binary holds %lld bytes, header declares %lld "
                     "(%s)", name, (long long)have, (long long)want,
                     f->bin_path);
        return -1;
    }
    if (have != want) {
        gb_error_set(err, GB_E_FORMAT,
                     "%s: packed binary holds %lld bytes, header declares "
                     "%lld", name, (long long)have, (long long)want);
        return -1;
    }
    return 0;
}

/* what the binary in= names is, in the words of a refusal, when it is
 * there and can never be read as this header's binary; null for a
 * regular file and for a name nothing holds. a directory is no
 * binary whatever its size and the format: it was measured like a
 * file ("binary holds 64 bytes, header declares 24"), and one of the
 * size declared opened and failed at its first read. a device has no
 * size to hold to the header and was refused as holding 0 bytes of
 * the bytes declared, so it is refused where the header declares
 * any, and read as before where it declares none, or where the
 * format is ascii, which no size is held to. a named pipe is as a
 * device there, with one thing more: opening it waits for a writer,
 * so a tool waited without a word, only to refuse the pipe for its
 * size once a writer came. it is refused from its stat, never
 * opened. */
static const char *binary_misfit(const gb_file *f)
{
    struct stat st;

    if (f->bin_path == NULL || stat(f->bin_path, &st) != 0) return NULL;
    if (S_ISREG(st.st_mode))                                return NULL;
    if (S_ISDIR(st.st_mode))                                return "a directory";
    if (f->fmt == GB_ASCII_FLOAT || gb_size(f) == 0)        return NULL;
    if (S_ISCHR(st.st_mode) || S_ISBLK(st.st_mode))         return "a device";
    if (S_ISFIFO(st.st_mode))                               return "a named pipe";
    return NULL;
}

/* a number-shaped token whose magnitude is past a double: what strtod
 * reports as a range error landing on infinity. */
static int overflows_double(const char *v)
{
    char  *end;
    double x;

    errno = 0;
    x     = strtod(v, &end);
    if (end == v) return 0;
    while (*end == ' ' || *end == '\t') end++;
    return *end == '\0' && errno == ERANGE && isinf(x);
}

/* a token that is an integer whatever its length: an optional minus
 * and digits, the grammar gb_parse_int holds to the range of an int. */
static int is_integer(const char *v)
{
    const char *p = v + (v[0] == '-' ? 1 : 0);

    if (*p == '\0') return 0;
    for (; *p != '\0'; p++) {
        if (*p < '0' || *p > '9') return 0;
    }
    return 1;
}

/* the shape and the element width are checked once, here, so that no
 * tool has to: a negative n, a token that is not a count, or a product
 * past int64, in elements or in bytes, would make gb_size() meaningless
 * and every buffer sized from it wrong; an esize that disagrees with
 * the format's own width would let a raw copy move one width under a
 * header naming another. ascii has no width on disk, so its esize is
 * not held to anything and its bytes are not counted. */
static int shape_guard(gb_file *f, gb_error *err)
{
    int i;

    for (i = 1; i <= GB_MAX_DIM; i++) {
        char        key[16];
        const char *v;
        int         n;

        axkey(key, sizeof key, "n", i);
        v = gb_dict_get(&f->dict, key);
        if (v == NULL) continue;
        if (!gb_parse_int(v, &n))
            return gb_error_set(err, GB_E_FORMAT,
                                "axis %d has n=%s, not a count", i, v);
        if (n < 0)
            return gb_error_set(err, GB_E_FORMAT, "axis %d has n=%d", i, n);
    }
    /* a d or o past the range of a double (d1=1e999) would otherwise
     * read as inf, or as the default now that the parser refuses it,
     * and say nothing; a token that is not a number at all stays as
     * it was, so that `in` can still describe the file that holds it. */
    for (i = 1; i <= gb_ndim(f); i++) {
        static const char *stems[] = { "d", "o" };
        size_t s;

        for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
            char        key[16];
            const char *v;

            axkey(key, sizeof key, stems[s], i);
            v = gb_dict_get(&f->dict, key);
            if (v != NULL && overflows_double(v))
                return gb_error_set(err, GB_E_FORMAT,
                                    "axis %d has %s=%s, outside the range "
                                    "of a double", i, key, v);
        }
    }
    if (product(f, 1) < 0)
        return gb_error_set(err, GB_E_FORMAT,
                            "the product of n1..n%d overflows int64",
                            gb_ndim(f));
    if (f->fmt != GB_ASCII_FLOAT) {
        const char *v = gb_dict_get(&f->dict, "esize");
        int         n;

        if (v != NULL && gb_parse_int(v, &n) &&
            n != (int)gb_format_esize(f->fmt))
            return gb_error_set(err, GB_E_FORMAT,
                                "esize=%d disagrees with %s", n,
                                gb_format_name(f->fmt));
        /* an integer past an int is an integer still, and the width
         * of no format: it read as "not an integer" and was ignored
         * (esize=99999999999). a long one is shown by its start. */
        if (v != NULL && !gb_parse_int(v, &n) && is_integer(v)) {
            const size_t len = strlen(v);

            if (len <= 24)
                return gb_error_set(err, GB_E_FORMAT,
                                    "esize=%s disagrees with %s", v,
                                    gb_format_name(f->fmt));
            return gb_error_set(err, GB_E_FORMAT,
                                "esize=%.20s... (%zu digits) disagrees "
                                "with %s", v, len - (v[0] == '-' ? 1U : 0U),
                                gb_format_name(f->fmt));
        }
        if (product(f, 1) > INT64_MAX / (int64_t)gb_esize(f))
            return gb_error_set(err, GB_E_FORMAT,
                                "the byte count of n1..n%d at %zu bytes "
                                "per element overflows int64", gb_ndim(f),
                                gb_esize(f));
    }
    return 0;
}

static gb_file *open_read_impl(const char *path, int want_binary, gb_error *err)
{
    gb_file    *f;
    char       *text = NULL;
    size_t      tlen = 0;
    long        sep  = -1;
    const char *fmt_name;
    const char *in_val;
    const char *resolve_from;
    const char *misfit;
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
            gb_error_set(err, GB_E_IO, "cannot open '%s': %s", path,
                         strerror(errno));
            free_handle(f);
            return NULL;
        }
        f->own_hdr = 1;
    }

    if (slurp_header(f, &text, &tlen, &sep, err) != 0) {
        free_handle(f);
        return NULL;
    }
    /* a NUL would end every value at the byte before it, so n1=3<NUL>9
     * would read as 3; the header is text and holds none. */
    {
        const char *nul = memchr(text, '\0', tlen);

        if (nul != NULL) {
            gb_error_set(err, GB_E_FORMAT, "header holds a NUL byte at "
                         "offset %lld", (long long)(nul - text));
            free(text);
            free_handle(f);
            return NULL;
        }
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

    if (shape_guard(f, err) != 0) {
        free_handle(f);
        return NULL;
    }
    if (gb_ndim(f) == 0) {
        /* the two usual causes named apart: an output redirected onto
         * its input leaves an empty file; a text file given as input
         * has lines but none of them binds an axis. */
        if (tlen == 0 && sep < 0)
            gb_error_set(err, GB_E_FORMAT, "'%s' is empty (0 bytes); an "
                         "output redirected onto its input is the usual "
                         "cause", path != NULL ? path : "stdin");
        else
            gb_error_set(err, GB_E_FORMAT, "'%s' is not an RSF header "
                         "(no n1= line)", path != NULL ? path : "stdin");
        free_handle(f);
        return NULL;
    }

    if (sep >= 0) {
        f->inlined = 1;
        f->bin_fp  = f->hdr_fp;
        f->own_bin = 0;
        /* a seekable stream needs no pushback: rewind to the binary
         * start and let ordinary reads and gb_seek work from there. */
        if (seekable(f->bin_fp) &&
            fseeko(f->bin_fp, (off_t)f->bin_off, SEEK_SET) == 0) {
            free(f->push);
            f->push     = NULL;
            f->push_len = 0;
            f->push_pos = 0;
        }
        if (want_binary && binary_bytes_guard(f, path, err) != 0) {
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
                     "in=stdin but the stream holds no binary separator");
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

    f->bin_path = resolve_sidecar(resolve_from, in_val);
    if (f->bin_path == NULL) {
        gb_error_set(err, GB_E_NOMEM, "cannot resolve binary path");
        free_handle(f);
        return NULL;
    }

    /* a header-only open stops here: the caller wanted the metadata and
     * gets to decide for itself what a missing binary means. */
    if (!want_binary) return f;

    /* a name that holds no file is said to be what it is, before it
     * is opened. */
    misfit = binary_misfit(f);
    if (misfit == NULL) f->bin_fp = fopen(f->bin_path, "rb");

    /* the recovered directory is a better guess, not a promise. if the
     * binary is not there, fall back to the working directory. */
    if (misfit == NULL && f->bin_fp == NULL && resolve_from == stream_path) {
        free(f->bin_path);
        f->bin_path = dup_str(in_val);
        if (f->bin_path == NULL) {
            gb_error_set(err, GB_E_NOMEM, "cannot resolve binary path");
            free_handle(f);
            return NULL;
        }
        misfit = binary_misfit(f);
        if (misfit == NULL) f->bin_fp = fopen(f->bin_path, "rb");
    }

    if (misfit != NULL) {
        gb_error_set(err, GB_E_FORMAT, "%s: in= names %s, not a file (%s)",
                     path != NULL ? path : "stdin", misfit, f->bin_path);
        free_handle(f);
        return NULL;
    }
    if (f->bin_fp == NULL) {
        gb_error_set(err, GB_E_IO, "cannot open binary '%s': %s", f->bin_path,
                     strerror(errno));
        free_handle(f);
        return NULL;
    }
    f->own_bin = 1;
    f->bin_off = 0;
    if (binary_bytes_guard(f, path, err) != 0) {
        free_handle(f);
        return NULL;
    }
    return f;
}

/* who is told what an open has to say, beside the handle that keeps
 * it: note.h. null, the default, tells nobody. */
static void (*g_note_sink)(const char *line) = NULL;

void gb_note_sink_set(void (*fn)(const char *line))
{
    g_note_sink = fn;
}

/* a d or o inside the dimension count whose token is not a number
 * reads as its default (gb_axis_get), and a handle that opened says
 * so: one line per key, kept on the handle (gb_open_note) and handed
 * to the sink. the file behind a redirected stdin is named as the
 * descriptor knows it. a line that cannot be allocated is dropped,
 * never a reason to refuse the open. */
static gb_file *number_notes(gb_file *f, const char *path)
{
    static const char *stems[] = { "d", "o" };
    static const char *deflt[] = { "1", "0" };
    char   name[GB_PATH_MAX];
    int    nd;
    int    i;
    size_t s;

    if (f == NULL) return NULL;
    nd = gb_ndim(f);
    for (i = 1; i <= nd; i++) {
        for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
            char        key[16];
            const char *v;
            double      x;
            size_t      at;
            size_t      n;
            char       *p;

            axkey(key, sizeof key, stems[s], i);
            v = gb_dict_get(&f->dict, key);
            if (v == NULL || gb_parse_double(v, &x)) continue;

            if (path == NULL)
                path = fd_path(fileno(f->hdr_fp), name, sizeof name) == 0
                     ? name : "stdin";
            at = (f->note != NULL) ? strlen(f->note) + 1 : 0;
            n  = strlen(GB_NUMBER_NOTE) + strlen(path) + strlen(v) +
                 2 * strlen(key) + strlen(deflt[s]) + 1;
            p  = realloc(f->note, at + n);
            if (p == NULL) continue;
            f->note = p;
            if (at > 0) p[at - 1] = '\n';
            snprintf(p + at, n, GB_NUMBER_NOTE, path, key, v, key, deflt[s]);
            if (g_note_sink != NULL) g_note_sink(p + at);
        }
    }
    return f;
}

gb_file *gb_open_read(const char *path, gb_error *err)
{
    return number_notes(open_read_impl(path, 1, err), path);
}

gb_file *gb_open_header(const char *path, gb_error *err)
{
    return number_notes(open_read_impl(path, 0, err), path);
}

/* ---- open for write ---------------------------------------------------- */

static const char *base_of(const char *path)
{
    const char *slash = strrchr(path, '/');

    return (slash == NULL) ? path : slash + 1;
}

/* where a named output's binary goes: gb_layout in gb/file.h. the cli
 * sets it from pack= and binary=; the default is AUTO. */
static gb_layout g_layout = GB_LAYOUT_AUTO;

void gb_layout_set(gb_layout l)
{
    g_layout = l;
}

gb_layout gb_layout_get(void)
{
    return g_layout;
}

/* beside the header: <path>@, recorded as a bare relative name so that
 * moving the pair together keeps it readable. the rare case
 * (binary=beside); a packed file is the answer whenever the two are
 * meant to travel together. */
static int plan_beside(gb_file *f, const char *path, gb_error *err)
{
    const char *base = base_of(path);
    size_t      n    = strlen(path);

    f->bin_path = malloc(n + 2);
    if (f->bin_path == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot plan binary path");
    memcpy(f->bin_path, path, n);
    f->bin_path[n]     = '@';
    f->bin_path[n + 1] = '\0';

    n = strlen(base);
    f->in_val = malloc(n + 2);
    if (f->in_val == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot plan binary path");
    memcpy(f->in_val, base, n);
    f->in_val[n]     = '@';
    f->in_val[n + 1] = '\0';
    return 0;
}

/* the refusal when a directory GB_DATAPATH asks for cannot be made
 * (issue #249): the directory alone names a path the user may never
 * have typed, so the variable, its value and the output are named
 * too, with what to do. where is "of" for the root's own directories
 * and "under" for the mirror below it. */
static int datapath_dir_fail(gb_error *err, const char *dir,
                             const char *where, const char *root,
                             const char *hdr, int eno)
{
    return gb_error_set(err, GB_E_IO,
                        "cannot create directory '%s' %s GB_DATAPATH=%s "
                        "for the binary of '%s': %s; point GB_DATAPATH at "
                        "a directory you can write, or pack=y", dir, where,
                        root, hdr, strerror(eno));
}

/* create every directory above the final component of an absolute
 * path, the root GB_DATAPATH names for the binary of hdr; an
 * existing one is fine. */
static int mkdir_p(char *path, const char *root, const char *hdr,
                   gb_error *err)
{
    char *p;

    for (p = path + 1; *p != '\0'; p++) {
        if (*p != '/') continue;
        *p = '\0';
        if (mkdir(path, 0777) != 0 && errno != EEXIST) {
            int rc = datapath_dir_fail(err, path, "of", root, hdr, errno);
            *p = '/';
            return rc;
        }
        *p = '/';
    }
    return 0;
}

/* create every directory of a mirrored binary's path below the root
 * (the first rlen bytes of path), and hold each to being a directory
 * and not a symbolic link. the path mirrors a realpath, so no link
 * belongs in it: one planted under a root that someone else can write
 * to would send the binary, and whatever is written after it, to
 * wherever the link points. root and hdr, as given, name GB_DATAPATH
 * and the output in a refusal. */
static int mirror_dirs(char *path, size_t rlen, const char *root,
                       const char *hdr, gb_error *err)
{
    char *p;

    if (strlen(path) <= rlen) return 0;
    for (p = path + rlen + 1; *p != '\0'; p++) {
        struct stat st;
        int         rc = 0;

        if (*p != '/') continue;
        *p = '\0';
        if (mkdir(path, 0777) != 0 && errno != EEXIST)
            rc = datapath_dir_fail(err, path, "under", root, hdr, errno);
        else if (lstat(path, &st) != 0)
            rc = gb_error_set(err, GB_E_IO, "cannot read '%s': %s", path,
                              strerror(errno));
        else if (S_ISLNK(st.st_mode))
            rc = gb_error_set(err, GB_E_IO,
                              "'%s' under GB_DATAPATH is a symbolic link, "
                              "and a binary is never written through one",
                              path);
        else if (!S_ISDIR(st.st_mode))
            rc = gb_error_set(err, GB_E_IO,
                              "'%s' under GB_DATAPATH is not a directory",
                              path);
        *p = '/';
        if (rc != 0) return rc;
    }
    return 0;
}

/* the length of an absolute directory's first component with its
 * slash ("/myhome" of "/myhome/x") when that component is the home
 * tag alone or followed by underscores, else 0. */
static size_t tag_lead(const char *rel)
{
    size_t tlen = strlen(GB_HOME_TAG);
    size_t n;

    if (rel[0] != '/' || strncmp(rel + 1, GB_HOME_TAG, tlen) != 0) return 0;
    for (n = 1 + tlen; rel[n] == '_'; n++) continue;
    return (rel[n] == '\0' || rel[n] == '/') ? n : 0;
}

char *gb_mirror_path(const char *root, size_t rlen, const char *home,
                     const char *dir, const char *base)
{
    size_t      hlen = (home != NULL) ? strlen(home) : 0;
    const char *tag  = "";
    const char *rel;
    size_t      lead = 0, need;
    char       *out;

    if (home != NULL && strncmp(dir, home, hlen) == 0 &&
        (dir[hlen] == '\0' || dir[hlen] == '/')) {
        tag = "/" GB_HOME_TAG;
        rel = dir + hlen;                             /* "" or "/rest" */
    } else {
        rel  = (strcmp(dir, "/") == 0) ? "" : dir;   /* "/abs/dir" */
        lead = tag_lead(rel);
    }
    need = rlen + strlen(tag) + strlen(rel) + (lead != 0 ? 1u : 0u) + 1 +
           strlen(base) + 2;
    out  = malloc(need);
    if (out == NULL) return NULL;
    snprintf(out, need, "%.*s%s%.*s%s%s/%s@", (int)rlen, root, tag,
             (int)lead, rel, lead != 0 ? "_" : "", rel + lead, base);
    return out;
}

/* the mirror under $GB_DATAPATH (ADR 0013): <root>/myhome/<rest> for
 * a header under the user's home, <root>/<real absolute dir> for
 * anything else, then the header's own name plus @. invertible by
 * construction: from a binary's path under the root the header's
 * path follows exactly, which is what lets gb orphans walk the root
 * and name what is stale instead of guessing. the header's directory
 * is realpath'd so two spellings of one place land together and the
 * mirror says where the header really is; home comes from the passwd
 * entry. in= records the absolute result. no random names, ever.
 *
 * gb_mirror_path states the rule: outside the home, a first component
 * of myhome, alone or followed by underscores, takes one underscore
 * more, so a real /myhome/x has a place of its own and never meets
 * $HOME/x (issue #174, ADR 0013 amended 2026-12-02).
 *
 * a header that itself sits under the root is written by the same
 * rule and earns a note: binaries live there, work does not. */
static int plan_mirror(gb_file *f, const char *path, const char *root,
                       gb_error *err)
{
    const char    *base  = base_of(path);
    const char    *slash = strrchr(path, '/');
    struct passwd *pw    = getpwuid(getuid());
    char           dir[GB_PATH_MAX];
    char          *rdir  = NULL;
    char          *rhome = NULL;
    char          *rroot = NULL;
    char          *out   = NULL;
    size_t         rlen;
    int            rc = -1;

    /* the root itself: created if missing, then resolved, so that a
     * `..` or a symlink in GB_DATAPATH never reaches in=. */
    {
        size_t n   = strlen(root);
        char  *tmp = malloc(n + 2);

        if (tmp == NULL)
            return gb_error_set(err, GB_E_NOMEM, "cannot plan binary path");
        memcpy(tmp, root, n);
        tmp[n]     = '/';
        tmp[n + 1] = '\0';
        rc = mkdir_p(tmp, root, path, err);
        free(tmp);
        if (rc != 0) return rc;
        rc = -1;
    }
    rroot = realpath(root, NULL);
    if (rroot == NULL)
        return gb_error_set(err, GB_E_IO, "cannot resolve GB_DATAPATH '%s': %s",
                            root, strerror(errno));

    if (slash == NULL) {
        if (getcwd(dir, sizeof dir) == NULL) {
            rc = gb_error_set(err, GB_E_IO,
                              "cannot resolve the working directory: %s",
                              strerror(errno));
            goto done;
        }
    } else if (path[0] == '/') {
        size_t n = (size_t)(slash - path);

        if (n == 0) n = 1;
        if (n >= sizeof dir) {
            rc = gb_error_set(err, GB_E_RANGE, "'%s' is too long", path);
            goto done;
        }
        memcpy(dir, path, n);
        dir[n] = '\0';
    } else {
        char cwd[GB_PATH_MAX];

        if (getcwd(cwd, sizeof cwd) == NULL) {
            rc = gb_error_set(err, GB_E_IO,
                              "cannot resolve the working directory: %s",
                              strerror(errno));
            goto done;
        }
        if ((size_t)snprintf(dir, sizeof dir, "%s/%.*s", cwd,
                             (int)(slash - path), path) >= sizeof dir) {
            rc = gb_error_set(err, GB_E_RANGE, "'%s' is too long", path);
            goto done;
        }
    }

    rdir = realpath(dir, NULL);
    if (rdir == NULL) {
        rc = gb_error_set(err, GB_E_IO,
                          "cannot resolve directory '%s' of '%s': %s", dir,
                          path, strerror(errno));
        goto done;
    }

    rlen = strlen(rroot);
    while (rlen > 1 && rroot[rlen - 1] == '/') rlen--;
    if (strncmp(rdir, rroot, rlen) == 0 &&
        (rdir[rlen] == '\0' || rdir[rlen] == '/')) {
        size_t n = strlen(GB_SCRATCH_NOTE) + strlen(path) + 1;

        /* a caution that cannot be allocated is dropped, never a
         * reason to refuse the open. */
        free(f->note);
        f->note = malloc(n);
        if (f->note != NULL) snprintf(f->note, n, GB_SCRATCH_NOTE, path);
    }

    if (pw != NULL && pw->pw_dir != NULL) rhome = realpath(pw->pw_dir, NULL);
    out = gb_mirror_path(rroot, rlen, rhome, rdir, base);
    if (out == NULL) {
        rc = gb_error_set(err, GB_E_NOMEM, "cannot plan binary path");
        goto done;
    }

    if (mirror_dirs(out, rlen, root, path, err) != 0) goto done;
    f->in_val = dup_str(out);
    if (f->in_val == NULL) {
        rc = gb_error_set(err, GB_E_NOMEM, "cannot plan binary path");
        goto done;
    }
    /* the root, kept so a refusal or a discard can take back the
     * empty directories the plan made under it (a missing root is
     * only a prune that does nothing). */
    free(f->mirror_root);
    f->mirror_root = malloc(rlen + 1);
    if (f->mirror_root != NULL) {
        memcpy(f->mirror_root, rroot, rlen);
        f->mirror_root[rlen] = '\0';
    }
    f->bin_path = out;
    out = NULL;
    rc  = 0;
done:
    free(out);
    free(rdir);
    free(rhome);
    free(rroot);
    return rc;
}

/* the named-output rule, in one place. */
static int plan_binary(gb_file *f, const char *path, gb_error *err)
{
    const char *root;

    if (g_layout == GB_LAYOUT_BESIDE) return plan_beside(f, path, err);
    root = getenv("GB_DATAPATH");
    /* the output's path comes last, as in the short-binary refusal: a
     * message cut at its cap loses only the end of a path, never the
     * advice a newcomer needs. */
    if (root == NULL || root[0] == '\0')
        return gb_error_set(err, GB_E_USAGE,
                            "no GB_DATAPATH for the binary: set GB_DATAPATH "
                            "to a scratch directory, or pack=y for one "
                            "self-contained file (binary=beside puts it "
                            "beside '%s')", path);
    if (root[0] != '/')
        return gb_error_set(err, GB_E_USAGE,
                            "GB_DATAPATH must be an absolute path, not '%s'",
                            root);
    return plan_mirror(f, path, root, err);
}

static int plan_packed(gb_file *f, gb_error *err)
{
    f->inlined = 1;
    f->in_val  = dup_str("stdin");
    if (f->in_val == NULL)
        return gb_error_set(err, GB_E_NOMEM, "cannot record in= value");
    return 0;
}

/* take back the directories the mirror plan made for bin_path and
 * nothing else uses: rmdir up from the binary's directory, stopping
 * at the root, and at the first directory that is not empty. */
static void prune_mirror(const char *bin_path, const char *root)
{
    size_t rlen;
    char  *p;

    if (bin_path == NULL || root == NULL) return;
    rlen = strlen(root);
    if (strncmp(bin_path, root, rlen) != 0 || bin_path[rlen] != '/') return;
    p = dup_str(bin_path);
    if (p == NULL) return;
    for (;;) {
        char *slash = strrchr(p, '/');

        if (slash == NULL || (size_t)(slash - p) <= rlen) break;
        *slash = '\0';
        if (rmdir(p) != 0) break;
    }
    free(p);
}

/* a redirected stdout that was opened to append (`>>`), or that
 * already holds bytes when the tool first looks, is the user's file
 * and not this run's: `>` emptied the file for this run, `>>` did
 * not. it is never removed, and a discard cuts it back to the length
 * it had, so a failed run leaves it exactly as it was. where this
 * run's bytes do not go to its end (a descriptor opened over old
 * bytes without append) there is no length to cut back to, and a
 * discard leaves it as it stands. */
static void keep_theirs(gb_file *f, int fd)
{
    struct stat st;
    int         fl  = fcntl(fd, F_GETFL);
    int         app = fl != -1 && (fl & O_APPEND) != 0;

    if (fstat(fd, &st) != 0) return;
    if (!app && st.st_size == 0) return;
    f->hdr_made = 0;
    f->hdr_keep = (app || lseek(fd, 0, SEEK_CUR) == st.st_size)
                      ? (int64_t)st.st_size : -2;
}

gb_file *gb_open_write(const char *path, gb_error *err)
{
    gb_file    *f;
    char        redir[GB_PATH_MAX];
    struct stat st;
    struct stat lst;
    int         there;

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
        /* a redirect has a file behind it, so the named-output rule
         * applies to that file, and a discard can remove it whatever
         * the layout; a pipe or a terminal has none and packs, which
         * is the only thing a stream can do. */
        if (fd_path(fileno(stdout), redir, sizeof redir) == 0) {
            /* the shell emptied the file for this run before the
             * tool read a byte, so a redirect onto the input holds
             * nothing to save; named so the user knows what happened. */
            if (names_fd(redir, STDIN_FILENO)) {
                gb_error_set(err, GB_E_USAGE, "standard output is "
                             "redirected onto '%s', the file on standard "
                             "input, which the shell emptied before the "
                             "tool ran; write to another name, then mv",
                             redir);
                free_handle(f);
                return NULL;
            }
            /* `>>` onto a file that already holds data: a header
             * cannot follow other bytes and be read back, so the
             * append is refused before a byte is written and the
             * file is left as it was. `>>` onto a new or an empty
             * file is an ordinary output. */
            {
                struct stat ast;
                int         afl = fcntl(fileno(stdout), F_GETFL);

                if (afl != -1 && (afl & O_APPEND) != 0 &&
                    fstat(fileno(stdout), &ast) == 0 &&
                    S_ISREG(ast.st_mode) && ast.st_size > 0) {
                    gb_error_set(err, GB_E_USAGE, "standard output is "
                                 "appended (>>) to '%s', which already "
                                 "holds data; a header cannot follow it: "
                                 "write to a new name", redir);
                    free_handle(f);
                    return NULL;
                }
            }
            f->hdr_path = dup_str(redir);
            if (f->hdr_path == NULL) {
                gb_error_set(err, GB_E_NOMEM, "cannot keep the output path");
                free_handle(f);
                return NULL;
            }
            f->hdr_made = 1;
            keep_theirs(f, fileno(stdout));
            if (g_layout != GB_LAYOUT_PACKED) {
                if (plan_binary(f, redir, err) != 0) {
                    free_handle(f);
                    return NULL;
                }
                return f;
            }
        }
        if (g_layout == GB_LAYOUT_SPLIT) {
            gb_error_set(err, GB_E_USAGE,
                         "pack=n: a pipe has no name to place a binary "
                         "by; name the output, or drop pack=n");
            free_handle(f);
            return NULL;
        }
        if (plan_packed(f, err) != 0) {
            free_handle(f);
            return NULL;
        }
        return f;
    }

    /* the output is the file on standard input (`tool out=x.rsf <
     * x.rsf`): refused before anything is planned or created. the
     * named-parameter form is refused by the cli; the redirect form
     * has no name the cli can see, only the descriptor. */
    if (names_fd(path, STDIN_FILENO)) {
        refuse_stdin_clash(path, err);
        free_handle(f);
        return NULL;
    }

    /* a device or a named pipe given as the output (out=/dev/null)
     * has no place for a binary of its own: it packs, whatever the
     * layout, rather than leaving a real binary mirrored under the
     * root for a header that was never kept. a link to nothing is a
     * name that was there: the write makes a file through it, and a
     * discard keeps the link and empties that file. */
    there       = stat(path, &st) == 0;
    f->hdr_made = !there && lstat(path, &lst) != 0;
    if (g_layout == GB_LAYOUT_PACKED ||
        (there && !S_ISREG(st.st_mode))) {
        if (plan_packed(f, err) != 0) {
            free_handle(f);
            return NULL;
        }
    } else if (plan_binary(f, path, err) != 0) {
        free_handle(f);
        return NULL;
    }
    f->hdr_path = dup_str(path);
    if (f->hdr_path == NULL) {
        gb_error_set(err, GB_E_NOMEM, "cannot keep the output path");
        free_handle(f);
        return NULL;
    }
    f->hdr_fp = fopen(path, "wb");
    if (f->hdr_fp == NULL) {
        gb_error_set(err, GB_E_IO, "cannot create '%s': %s", path,
                     strerror(errno));
        prune_mirror(f->bin_path, f->mirror_root);
        free_handle(f);
        return NULL;
    }
    f->own_hdr = 1;
    return f;
}

int gb_hold_terminal(gb_file *f, int64_t *held)
{
    if (f == NULL || held == NULL || !f->writing || f->flushed) return 0;
    if (f->hdr_fp == NULL || !isatty(fileno(f->hdr_fp)))        return 0;
    f->held = held;
    return 1;
}

/* remove what a write left at path. a file this handle made is
 * unlinked, and where it cannot be (a directory that allows no unlink)
 * its bytes go instead; a file that was there before the open is
 * emptied and keeps its name, since the handle never deletes what it
 * did not create. a redirected stdout counts as made when the shell
 * emptied it for this run (`>`); one that held bytes of its own, or
 * was opened to append (`>>`), is cut back to those bytes (keep, from
 * keep_theirs) and nothing else is done to it. a binary the handle
 * never opened is left alone. */
static void remove_output(FILE *fp, const char *path, int made,
                          int64_t keep)
{
    struct stat st;

    if (path == NULL) return;
    if (fp != NULL) fflush(fp);
    if (keep != -1) {
        /* a cut that fails leaves this run's bytes after the user's;
         * nothing more can be done from here. */
        if (keep >= 0 && fp != NULL) {
            int rc = ftruncate(fileno(fp), (off_t)keep);

            (void)rc;
        }
        return;
    }
    /* only a file the name holds is removed: a named pipe or a device
     * given as the output (out=/dev/null) is not the tool's, and
     * unlinking it, as root, removes the node itself. */
    if (lstat(path, &st) != 0 || !(S_ISREG(st.st_mode) || S_ISLNK(st.st_mode)))
        return;
    if (made && unlink(path) == 0) return;
    if (fp != NULL && ftruncate(fileno(fp), 0) == 0) return;
}

void gb_discard(gb_file *f)
{
    if (f == NULL || !f->writing || f->discarded) return;
    f->discarded = 1;
    remove_output(f->hdr_fp, f->hdr_path, f->hdr_made, f->hdr_keep);
    if (f->bin_path != NULL) {
        remove_output(f->bin_fp, f->bin_path, f->bin_made, -1);
        /* the binary's own stream is closed before its directories
         * are taken back. on NFS a file unlinked while a process
         * holds it open is not removed: the client keeps it in the
         * same directory under another name until the last close, so
         * the directory is not empty yet and the rmdir of
         * prune_mirror fails at its first step, leaving the mirror
         * directories behind (issue #234). a discarded handle writes
         * nothing more, and a write tried on it is refused for want
         * of a stream. */
        if (f->own_bin && f->bin_fp != NULL && f->bin_fp != f->hdr_fp) {
            fclose(f->bin_fp);
            f->bin_fp = NULL;
        }
        prune_mirror(f->bin_path, f->mirror_root);
    }
}

/* the header text is composed whole before a byte of it is written:
 * its length decides whether it can be written at all, and one write
 * of the finished text is what makes a failed binary creation leave
 * one header behind rather than two. */
typedef struct {
    char  *s;
    size_t len;
    size_t cap;
    int    oom;
} hbuf;

/* room for n more bytes and a terminator; an allocation that fails
 * marks the buffer and every later put is a no-op. */
static int hb_reserve(hbuf *b, size_t n)
{
    size_t cap = (b->cap == 0) ? 1024 : b->cap;
    char  *p;

    if (b->oom) return -1;
    if (b->len + n + 1 <= b->cap) return 0;
    while (cap < b->len + n + 1) cap *= 2;
    p = realloc(b->s, cap);
    if (p == NULL) { b->oom = 1; return -1; }
    b->s   = p;
    b->cap = cap;
    return 0;
}

static void hb_put(hbuf *b, const char *s, size_t n)
{
    if (hb_reserve(b, n) != 0) return;
    memcpy(b->s + b->len, s, n);
    b->len      += n;
    b->s[b->len] = '\0';
}

static void hb_puts(hbuf *b, const char *s)
{
    hb_put(b, s, strlen(s));
}

/* a history line; in a "# " line every double quote is written as a
 * single quote: the reference reader tokenises such a line as it does
 * a line of keys, and an odd count of double quotes leaves it a
 * string it never closes (docs/specs/rsf-v1.md, the history line).
 * another program's command line is written as it was read. */
static void hb_hist(hbuf *b, const char *s)
{
    size_t i = b->len;

    hb_puts(b, s);
    if (strncmp(s, "# ", 2) == 0)
        for (; i < b->len; i++) if (b->s[i] == '"') b->s[i] = '\'';
    hb_put(b, "\n", 1);
}

static void hb_kv(hbuf *b, const char *key, const char *val, int quoted)
{
    hb_puts(b, key);
    hb_put(b, "=", 1);
    if (quoted) {
        size_t n = gb_hdr_quoted_len(val);

        if (hb_reserve(b, n) != 0) return;
        gb_hdr_quote(b->s + b->len, val);
        b->len += n;
    } else {
        hb_puts(b, val);
    }
    hb_put(b, "\n", 1);
}

static void hb_key(hbuf *b, const gb_file *f, const char *key)
{
    const char *v = gb_dict_get(&f->dict, key);

    if (v != NULL) hb_kv(b, key, v, gb_dict_quoted(&f->dict, key));
}

int gb_flush_header(gb_file *f, gb_error *err)
{
    hbuf   b = { NULL, 0, 0, 0 };
    size_t hist_bytes = 0;
    size_t need;
    int    nd;
    int    i;
    int    k;

    if (f == NULL)   return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (!f->writing) return gb_error_set(err, GB_E_USAGE, "handle is read-only");
    if (f->flushed)  return 0;

    if (gb_dict_set(&f->dict, "in", f->in_val, 1, err) != 0) return -1;

    nd = gb_ndim(f);
    if (nd == 0) return gb_error_set(err, GB_E_FORMAT, "no axes set");

    /* history first: inherited lines in order, then this writer's own
     * stamp, so lineage reads top to bottom. all of it is prose to
     * every parser. */
    for (k = 0; k < f->nhist; k++) hb_hist(&b, f->hist[k]);
    if (f->stamp != NULL)           hb_hist(&b, f->stamp);
    hist_bytes = b.len;

    /* free keys first, shape keys last: the last binding wins, so the
     * shape a caller declared cannot be shadowed by a stray key. */
    for (k = 0; k < gb_dict_count(&f->dict); k++) {
        const char *key = gb_dict_key_at(&f->dict, k);

        if (is_reserved(key)) continue;
        hb_kv(&b, key, gb_dict_val_at(&f->dict, k),
              gb_dict_quoted(&f->dict, key));
    }

    for (i = 1; i <= nd; i++) {
        static const char *stems[] = { "n", "d", "o", "label", "unit" };
        size_t s;

        for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
            char key[16];

            axkey(key, sizeof key, stems[s], i);
            hb_key(&b, f, key);
        }
    }

    hb_key(&b, f, "esize");
    hb_key(&b, f, "data_format");
    hb_key(&b, f, "in");

    if (b.oom) {
        free(b.s);
        return gb_error_set(err, GB_E_NOMEM, "cannot compose header");
    }

    /* the cap the reader holds a header to (GB_HDR_MAX): a split header
     * must end inside it, and a packed one must fit its blank line and
     * the separator inside it too, or the reader cuts the text and
     * misreads the shape. refused here, before any byte is written,
     * naming the history that took the room. */
    need = b.len + (f->inlined ? 1 + GB_SEP_LEN : 1);
    if (need > GB_HDR_MAX) {
        size_t len = b.len;

        free(b.s);
        return gb_error_set(err, GB_E_RANGE,
                            "header would be %zu bytes, past the 1 MiB "
                            "cap: its %d history lines take %zu bytes",
                            len, f->nhist + (f->stamp != NULL ? 1 : 0),
                            hist_bytes);
    }

    /* a terminal whose caller counts what is held back gets the text
     * alone: no blank line and no separator, which are not text, and
     * no binary after them. ascii_float is text and is written whole. */
    f->holding = f->held != NULL && f->inlined && f->fmt != GB_ASCII_FLOAT;

    if (f->inlined && !f->holding) {
        /* a blank line closes the header text, then the separator, then
         * the binary, all in the one stream. */
        hb_put(&b, "\n", 1);
        hb_put(&b, GB_SEP, GB_SEP_LEN);
        if (b.oom) {
            free(b.s);
            return gb_error_set(err, GB_E_NOMEM, "cannot compose header");
        }
    }

    if (fwrite(b.s, 1, b.len, f->hdr_fp) != b.len) {
        free(b.s);
        return gb_error_set(err, GB_E_IO, "cannot write header: %s",
                            strerror(errno));
    }
    free(b.s);
    /* the text is out, once: whatever fails below must not emit it
     * again through gb_close. */
    f->flushed = 1;

    if (f->inlined) {
        f->bin_fp  = f->hdr_fp;
        f->own_bin = 0;
        f->bin_off = ftello(f->hdr_fp);
        if (f->bin_off < 0) f->bin_off = 0;
    } else {
        if (fflush(f->hdr_fp) != 0)
            return gb_error_set(err, GB_E_IO, "cannot write header: %s",
                                strerror(errno));
        {
            struct stat st;
            int         fd;

            /* lstat here and O_NOFOLLOW below: the binary's name is
             * the writer's own (the mirror's, or the header's name
             * plus @), so a symbolic link at it was put there by
             * someone else, and writing through it would overwrite
             * whatever it points at. it is refused, and it is not
             * counted as made, so a discard leaves it alone too. */
            f->bin_made = lstat(f->bin_path, &st) != 0;
            fd = open(f->bin_path,
                      O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0666);
            if (fd < 0 && !f->bin_made && S_ISLNK(st.st_mode))
                return gb_error_set(err, GB_E_IO,
                                    "cannot create binary '%s': it is a "
                                    "symbolic link, and a binary is never "
                                    "written through one", f->bin_path);
            if (fd >= 0) {
                f->bin_fp = fdopen(fd, "wb");
                if (f->bin_fp == NULL) close(fd);
            }
        }
        if (f->bin_fp == NULL)
            return gb_error_set(err, GB_E_IO,
                                "cannot create binary '%s': %s", f->bin_path,
                                strerror(errno));
        f->own_bin = 1;
        f->bin_off = 0;
    }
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
    if (got < nbytes) got += fread(out + got, 1, nbytes - got, f->bin_fp);
    return got;
}

static int src_getc(gb_file *f)
{
    if (f->push != NULL && f->push_pos < f->push_len)
        return f->push[f->push_pos++];
    return fgetc(f->bin_fp);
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
    if (f->bin_fp == NULL)
        return gb_error_set(err, GB_E_IO, "no binary stream");
    return 0;
}

static ssize_t read_fixed(gb_file *f, void *buf, size_t nelem, size_t width,
                          gb_error *err)
{
    size_t want = nelem * width;
    size_t got  = src_read(f, buf, want);

    if (got < want && ferror(f->bin_fp))
        return gb_error_set(err, GB_E_IO, "cannot read binary: %s",
                            strerror(errno));
    f->bpos += (int64_t)got;
    return (ssize_t)(got / width);
}

static ssize_t write_fixed(gb_file *f, const void *buf, size_t nelem,
                           size_t width, gb_error *err)
{
    size_t put;

    /* a terminal: the bytes are counted for the caller, not written. */
    if (f->holding) {
        f->bpos  += (int64_t)(nelem * width);
        *f->held += (int64_t)(nelem * width);
        return (ssize_t)nelem;
    }
    put = fwrite(buf, 1, nelem * width, f->bin_fp);
    if (put != nelem * width)
        return gb_error_set(err, GB_E_IO, "cannot write binary: %s",
                            strerror(errno));
    f->bpos += (int64_t)put;
    return (ssize_t)nelem;
}

/* ---- ascii binary ------------------------------------------------------ */

static ssize_t read_ascii(gb_file *f, float *buf, size_t n, gb_error *err)
{
    size_t i;

    for (i = 0; i < n; i++) {
        char   tok[GB_NUM_MAX];
        size_t k = 0;
        int    c;

        do { c = src_getc(f); } while (c != EOF && isspace(c));
        if (c == EOF) {
            /* the size guard cannot measure an ascii binary at open,
             * so the count is held here: a body that ends before the
             * header's element count is a truncated file, not a
             * short read. */
            int64_t want = gb_size(f);

            if (f->epos + (int64_t)i < want) {
                f->epos += (int64_t)i;
                return gb_error_set(err, GB_E_FORMAT,
                                    "ascii binary holds %lld elements, "
                                    "header declares %lld",
                                    (long long)f->epos, (long long)want);
            }
            break;
        }

        /* a token is read whole, with room for the longest the
         * formatter writes (GB_NUM_MAX); a longer one is refused,
         * never cut, since the head of a cut token reads as another
         * number (0.000...05 cut before its 5 reads as 0). */
        while (c != EOF && !isspace(c)) {
            if (k + 1 == sizeof tok) {
                f->epos += (int64_t)i;
                return gb_error_set(err, GB_E_PARSE,
                                    "ascii token at element %lld exceeds "
                                    "%d characters, the cap",
                                    (long long)f->epos, GB_NUM_MAX - 1);
            }
            tok[k++] = (char)c;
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
        if (fprintf(f->bin_fp, "%s ", tok) < 0)
            return gb_error_set(err, GB_E_IO, "cannot write binary: %s",
                            strerror(errno));
        if (++f->acol == 8) {
            if (fputc('\n', f->bin_fp) == EOF)
                return gb_error_set(err, GB_E_IO, "cannot write binary: %s",
                            strerror(errno));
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

ssize_t gb_read_doubles(gb_file *f, double *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 0, GB_NATIVE_DOUBLE, GB_NATIVE_DOUBLE, GB_NATIVE_DOUBLE,
                 n, err) != 0)
        return -1;
    return read_fixed(f, buf, n, 8, err);
}

ssize_t gb_write_doubles(gb_file *f, const double *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 1, GB_NATIVE_DOUBLE, GB_NATIVE_DOUBLE, GB_NATIVE_DOUBLE,
                 n, err) != 0)
        return -1;
    return write_fixed(f, buf, n, 8, err);
}

ssize_t gb_read_shorts(gb_file *f, int16_t *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 0, GB_NATIVE_SHORT, GB_NATIVE_SHORT, GB_NATIVE_SHORT,
                 n, err) != 0)
        return -1;
    return read_fixed(f, buf, n, 2, err);
}

ssize_t gb_write_shorts(gb_file *f, const int16_t *buf, size_t n, gb_error *err)
{
    if (io_guard(f, 1, GB_NATIVE_SHORT, GB_NATIVE_SHORT, GB_NATIVE_SHORT,
                 n, err) != 0)
        return -1;
    return write_fixed(f, buf, n, 2, err);
}

ssize_t gb_read_raw(gb_file *f, void *buf, size_t nbytes, gb_error *err)
{
    size_t got;

    if (f == NULL)   return gb_error_set(err, GB_E_USAGE, "null file handle");
    if (f->writing)  return gb_error_set(err, GB_E_USAGE, "handle is write-only");
    if (f->fmt == GB_ASCII_FLOAT)
        return gb_error_set(err, GB_E_FORMAT,
                            "ascii_float has no fixed-width binary");
    if (f->bin_fp == NULL) return gb_error_set(err, GB_E_IO, "no binary stream");

    got = src_read(f, buf, nbytes);
    if (got < nbytes && ferror(f->bin_fp))
        return gb_error_set(err, GB_E_IO, "cannot read binary: %s",
                            strerror(errno));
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
                            "ascii_float has no fixed-width binary");
    if (!f->flushed && gb_flush_header(f, err) != 0) return -1;
    if (f->bin_fp == NULL) return gb_error_set(err, GB_E_IO, "no binary stream");

    /* a terminal: the bytes are counted for the caller, not written. */
    if (f->holding) {
        f->bpos  += (int64_t)nbytes;
        *f->held += (int64_t)nbytes;
        return (ssize_t)nbytes;
    }
    put = fwrite(buf, 1, nbytes, f->bin_fp);
    if (put != nbytes)
        return gb_error_set(err, GB_E_IO, "cannot write binary: %s",
                            strerror(errno));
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
    if (f->bin_fp == NULL) return gb_error_set(err, GB_E_IO, "no binary stream");

    esize = gb_esize(f);
    if (esize == 0) return gb_error_set(err, GB_E_FORMAT, "element size is zero");

    switch (whence) {
    case GB_SEEK_SET: target = element_offset; break;
    case GB_SEEK_CUR:
        total = f->bpos / (int64_t)esize;
        if (element_offset > INT64_MAX - total)
            return gb_error_set(err, GB_E_RANGE, "seek offset overflows");
        target = total + element_offset;
        break;
    case GB_SEEK_END:
        total = gb_size(f);
        if (total < 0) return gb_error_set(err, GB_E_RANGE, "shape overflows");
        if (element_offset > INT64_MAX - total)
            return gb_error_set(err, GB_E_RANGE, "seek offset overflows");
        target = total + element_offset;
        break;
    default:
        return gb_error_set(err, GB_E_USAGE, "bad whence %d", (int)whence);
    }
    if (target < 0) return gb_error_set(err, GB_E_RANGE, "seek before start");
    /* the byte offset is formed only once it is known to fit: a
     * library caller can ask for an element past what int64 bytes
     * hold, and the product would wrap to somewhere else in the file. */
    if (target > (INT64_MAX - f->bin_off) / (int64_t)esize)
        return gb_error_set(err, GB_E_RANGE, "seek to element %lld "
                            "overflows the byte offset", (long long)target);

    if (fseeko(f->bin_fp, (off_t)(f->bin_off + target * (int64_t)esize),
               SEEK_SET) != 0)
        return gb_error_set(err, GB_E_IO, "stream does not support seeking: %s",
                            strerror(errno));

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

    if (f->writing && !f->discarded) {
        if (!f->flushed && gb_flush_header(f, err) != 0) rc = -1;
        if (f->fmt == GB_ASCII_FLOAT && f->acol != 0 && f->bin_fp != NULL &&
            fputc('\n', f->bin_fp) == EOF)
            rc = gb_error_set(err, GB_E_IO, "cannot terminate ascii binary: %s",
                              strerror(errno));
        if (f->bin_fp != NULL && fflush(f->bin_fp) != 0)
            rc = gb_error_set(err, GB_E_IO, "cannot flush binary: %s",
                              strerror(errno));
        if (f->hdr_fp != NULL && f->hdr_fp != f->bin_fp &&
            fflush(f->hdr_fp) != 0)
            rc = gb_error_set(err, GB_E_IO, "cannot flush header: %s",
                              strerror(errno));
        /* the owned streams are closed here, where a failure can
         * still be reported: a close that fails after a clean flush
         * is a write the file system refused at the end. a packed
         * output is one stream, owned once. */
        if (f->own_bin && f->bin_fp != NULL) {
            if (fclose(f->bin_fp) != 0)
                rc = gb_error_set(err, GB_E_IO, "cannot close binary: %s",
                                  strerror(errno));
            f->bin_fp = NULL;
        }
        if (f->own_hdr && f->hdr_fp != NULL) {
            if (fclose(f->hdr_fp) != 0)
                rc = gb_error_set(err, GB_E_IO, "cannot close header: %s",
                                  strerror(errno));
            f->hdr_fp = NULL;
        }
    }

    free_handle(f);
    return rc;
}
