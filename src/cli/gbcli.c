/* argument handling shared by every tool: the grammar, the typed getters, the layout knobs, help, describe, and the history stamp.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <float.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "hdr.h"
#include "note.h"

#define GB_PATH_MAX_CLI 4096
#include "tools.h"

static int push_pos(gb_args *a, const char *v, gb_error *err)
{
    if (a->npos == a->pos_cap) {
        int          cap = (a->pos_cap == 0) ? 8 : a->pos_cap * 2;
        const char **p   = realloc(a->pos, (size_t)cap * sizeof *p);

        if (p == NULL)
            return gb_error_set(err, GB_E_NOMEM, "too many arguments");
        a->pos     = p;
        a->pos_cap = cap;
    }
    a->pos[a->npos++] = v;
    return 0;
}

static int is_long_opt(const char *s)
{
    return s[0] == '-' && s[1] == '-' && s[2] != '\0';
}

/* the spellings a bool takes, in any case. */
static int parse_bool(const char *v, int *out)
{
    static const char *const yes[] = { "y", "yes", "true",  "1" };
    static const char *const no[]  = { "n", "no",  "false", "0" };
    char   low[8];
    size_t i, n = strlen(v);

    if (n == 0 || n >= sizeof low) return 0;
    for (i = 0; i < n; i++)
        low[i] = (v[i] >= 'A' && v[i] <= 'Z') ? (char)(v[i] - 'A' + 'a') : v[i];
    low[n] = '\0';
    for (i = 0; i < sizeof yes / sizeof yes[0]; i++) {
        if (strcmp(low, yes[i]) == 0) { *out = 1; return 1; }
        if (strcmp(low, no[i])  == 0) { *out = 0; return 1; }
    }
    return 0;
}

/* help=, version=, describe= and verbose= are the flags in the older
 * spelling: bound to the flag, never to the dict, so a stamp never
 * carries them. 1 when key is one of them (val judged and applied,
 * or refused into err with -1), 0 when it is an ordinary key. */
static int flag_key(gb_args *a, const char *key, const char *val,
                    gb_error *err)
{
    int *flag;
    int  on;

    if (strcmp(key, "help") == 0)          flag = &a->help;
    else if (strcmp(key, "version") == 0)  flag = &a->version;
    else if (strcmp(key, "describe") == 0) flag = &a->describe;
    else if (strcmp(key, "verbose") == 0)  flag = &a->verbose;
    else                                   return 0;
    if (!parse_bool(val, &on))
        return gb_error_set(err, GB_E_USAGE, "%s=%s is not y or n", key, val);
    if (on) *flag = 1;
    return 1;
}

/* an alias row (type "alias") is another name for the parameter its
 * default slot names: it binds as that one, so the tool reads one key
 * and the stamp carries one name. anything else is itself. */
static const gb_param *resolve(const gb_tool *tool, const gb_param *p)
{
    if (p != NULL && strcmp(p->type, "alias") == 0)
        return gb_param_find(tool, p->def);
    return p;
}

/* the alias of key in the tool's table, when it has one. */
static const char *alias_of(const gb_tool *tool, const char *key)
{
    int i;

    for (i = 0; tool != NULL && i < tool->nparams; i++) {
        const gb_param *p = &tool->params[i];

        if (p->name != NULL && strcmp(p->type, "alias") == 0 &&
            strcmp(p->def, key) == 0)
            return p->name;
    }
    return NULL;
}

/* a bool parameter is a flag: it takes no value. anything else takes
 * the next argument. an unknown name is neither, and is refused. */
static int takes_no_value(const gb_tool *tool, const char *name)
{
    const gb_param *p = resolve(tool, gb_param_find(tool, name));

    return p != NULL && strcmp(p->type, "bool") == 0;
}

static int reject_unknown(const gb_tool *tool, const char *name,
                          gb_error *err)
{
    /* a tool with open parameters, which is put and nothing else,
     * takes any key: its business is exactly the keys nobody
     * declared. everything else is held to its table. */
    if (tool != NULL && tool->open_params) return 0;
    if (gb_param_find(tool, name) != NULL) return 0;
    return gb_error_set(err, GB_E_USAGE,
                        "no option named '%s'. try --help", name);
}

/* a key bound twice is refused, naming both values: a repeat is a
 * typo more often than an override (the 2026-09-26 review, U21). a
 * key and its alias are one key. */
static int set_once(gb_args *a, const gb_tool *tool, const char *key,
                    const char *val, gb_error *err)
{
    const char *had   = gb_dict_get(&a->opt, key);
    const char *alias = alias_of(tool, key);

    if (had != NULL && alias != NULL)
        return gb_error_set(err, GB_E_USAGE, "%s= is given twice, as %s "
                            "and as %s (%s= is another name for it); say "
                            "it once", key, had, val, alias);
    if (had != NULL)
        return gb_error_set(err, GB_E_USAGE, "%s= is given twice, as %s "
                            "and as %s; say it once", key, had, val);
    return gb_dict_set(&a->opt, key, val, 0, err);
}

/* one binding, whichever grammar spelled it: the name is held to the
 * table, the four flag keys go to their flags, the rest to the dict. */
static int bind(gb_args *a, const gb_tool *tool, const char *key,
                const char *val, gb_error *err)
{
    int rc;

    if (reject_unknown(tool, key, err) != 0) return -1;
    /* a name a tool with open parameters takes (put) is written to
     * the header as a key: one the reader would not bind as that one
     * key, with a newline, a blank, a quote or an equals sign in it,
     * would write a line that binds something else, n2= say, so it
     * is refused here, before anything is written. the registry's
     * own names all pass. */
    if (!gb_hdr_key_ok(key))
        return gb_error_set(err, GB_E_USAGE, "a parameter name is "
                            "letters, digits and underscores, not "
                            "starting with a digit; this one would be "
                            "read from a header as something else");
    /* a value lands in a header as one line: one holding a newline
     * or the separator would write a header the reader splits
     * elsewhere, so it is refused here, before anything is written. */
    if (!gb_hdr_value_ok(val))
        return gb_error_set(err, GB_E_USAGE, "%s= holds a newline or the "
                            "binary separator; a value is one line", key);
    /* nor a double quote, nor a backslash before another or at its
     * end: written to a header, the reference reader would refuse
     * such a value or read it altered (docs/specs/rsf-v1.md). */
    if (!gb_hdr_value_plain(val))
        return gb_error_set(err, GB_E_USAGE, "%s= holds a double quote, "
                            "or a backslash before another or at its "
                            "end; a value carries neither", key);
    rc = flag_key(a, key, val, err);
    if (rc != 0) return rc < 0 ? -1 : 0;
    {
        const gb_param *p = gb_param_find(tool, key);

        if (p != NULL && strcmp(p->type, "alias") == 0) key = p->def;
    }
    return set_once(a, tool, key, val, err);
}

/* an enum's choices are one comma-joined string in the registry: val
 * is one of them when it matches a whole item. */
static int choice_ok(const char *choices, const char *val)
{
    size_t n = strlen(val);

    for (;;) {
        const char *c   = strchr(choices, ',');
        size_t      len = (c != NULL) ? (size_t)(c - choices) : strlen(choices);

        if (len == n && memcmp(choices, val, n) == 0) return 1;
        if (c == NULL) return 0;
        choices = c + 1;
    }
}

/* the same list as prose, "a or b" and "a, b, or c", for a refusal. */
static void choice_list(const char *choices, char *buf, size_t cap)
{
    size_t len = 0;
    int    two = strchr(choices, ',') != NULL &&
                 strchr(strchr(choices, ',') + 1, ',') == NULL;

    buf[0] = '\0';
    for (;;) {
        const char *c    = strchr(choices, ',');
        size_t      n    = (c != NULL) ? (size_t)(c - choices) : strlen(choices);
        const char *join = (c != NULL) ? ", " : (two ? " or " : ", or ");

        if (len > 0)
            len += (size_t)snprintf(buf + len, cap > len ? cap - len : 0,
                                    "%s", join);
        len += (size_t)snprintf(buf + len, cap > len ? cap - len : 0,
                                "%.*s", (int)n, choices);
        if (c == NULL) return;
        choices = c + 1;
    }
}

/* one long option at argv[*i], with or without its value; *i is left
 * on the last argument taken. */
static int parse_long_opt(gb_args *a, const gb_tool *tool, int argc,
                          char **argv, int *i, gb_error *err)
{
    char *s  = argv[*i];
    char *eq = strchr(s, '=');
    int   bv;

    if (eq != NULL) {
        char key[128];
        size_t n = (size_t)(eq - s) - 2;

        if (n >= sizeof key)
            return gb_error_set(err, GB_E_USAGE, "option name too long");
        memcpy(key, s + 2, n);
        key[n] = '\0';
        return bind(a, tool, key, eq + 1, err);
    }
    if (reject_unknown(tool, s + 2, err) != 0) return -1;
    if (*i + 1 < argc && !is_long_opt(argv[*i + 1]) &&
        !takes_no_value(tool, s + 2))
        return bind(a, tool, s + 2, argv[++*i], err);
    /* a flag followed by a boolean takes it: --pack y is pack=y, not
     * a flag and a file named y. */
    if (*i + 1 < argc && takes_no_value(tool, s + 2) &&
        parse_bool(argv[*i + 1], &bv))
        return bind(a, tool, s + 2, argv[++*i], err);
    return bind(a, tool, s + 2, "y", err);
}

/* one argument at argv[*i], whichever grammar spelled it: a flag, a
 * routed file (-i, -o), a long option, an m8r-style key=value, or a
 * positional; a bare -- ends the options and takes the rest as
 * positionals. *i is left on the last argument taken. */
static int parse_one(gb_args *a, const gb_tool *tool, int argc,
                     char **argv, int *i, gb_error *err)
{
    char *s = argv[*i];

    /* a bare -- ends the options: a file whose name starts with two
     * dashes can be named after it. */
    if (strcmp(s, "--") == 0) {
        for (++*i; *i < argc; ++*i) {
            if (push_pos(a, argv[*i], err) != 0) return -1;
        }
        return 0;
    }
    if (strcmp(s, "--help") == 0 || strcmp(s, "-h") == 0) {
        a->help = 1;
        return 0;
    }
    if (strcmp(s, "--version") == 0 || strcmp(s, "-V") == 0) {
        a->version = 1;
        return 0;
    }
    if (strcmp(s, "--verbose") == 0 || strcmp(s, "-v") == 0) {
        a->verbose = 1;
        return 0;
    }
    if (strcmp(s, "--describe") == 0) {
        a->describe = 1;
        return 0;
    }
    if (strcmp(s, "-i") == 0 || strcmp(s, "-o") == 0) {
        const char *key = (s[1] == 'i') ? "input" : "output";

        if (*i + 1 >= argc)
            return gb_error_set(err, GB_E_USAGE, "%s needs a value", s);
        return set_once(a, tool, key, argv[++*i], err);
    }
    if (is_long_opt(s)) return parse_long_opt(a, tool, argc, argv, i, err);

    {
        char *eq = strchr(s, '=');

        /* m8r-style key=value, but only when the part before the
         * equals sign is a plausible key. a path can hold one. */
        if (eq != NULL && eq != s) {
            char   key[128];
            size_t n = (size_t)(eq - s);
            size_t k;
            int    ok = n < sizeof key;

            for (k = 0; ok && k < n; k++) {
                char c = s[k];

                ok = (c == '_') || (c >= 'a' && c <= 'z') ||
                     (c >= 'A' && c <= 'Z') ||
                     (k > 0 && c >= '0' && c <= '9');
            }
            if (ok) {
                memcpy(key, s, n);
                key[n] = '\0';
                /* the older grammar is held to the same standard: a
                 * typo here is a mistake, not a filename. */
                return bind(a, tool, key, eq + 1, err);
            }
        }
    }

    /* a positional that is exactly a parameter name is `n1 = 10` with
     * spaces, or a forgotten value; never a file. */
    if (tool != NULL && !tool->open_params &&
        gb_param_find(tool, s) != NULL)
        return gb_error_set(err, GB_E_USAGE,
                            "'%s' is a parameter, not a file: write "
                            "%s=value, no spaces", s, s);
    return push_pos(a, s, err);
}

/* every bound value must parse as its declared type, here and not at
 * first use: a tool that quietly took a default for n1=10.5 or
 * n1=2147483648 would compute the wrong thing and say nothing about
 * it. */
static int check_types(const gb_args *a, const gb_tool *tool, gb_error *err)
{
    int k;

    if (tool == NULL) return 0;
    for (k = 0; k < gb_dict_count(&a->opt); k++) {
        const char     *key = gb_dict_key_at(&a->opt, k);
        const char     *val = gb_dict_val_at(&a->opt, k);
        const gb_param *p   = gb_param_find(tool, key);
        int             iv;
        double          dv;

        if (p == NULL) continue;
        if (strcmp(p->type, "int") == 0 && !gb_parse_int(val, &iv))
            return gb_error_set(err, GB_E_USAGE,
                                "%s=%s is not an integer%s", key, val,
                                strchr(val, '.') != NULL || strchr(val, 'e') != NULL
                                    ? ": an int parameter takes digits only"
                                    : " (or is out of range)");
        if (strcmp(p->type, "float") == 0 && !gb_parse_double(val, &dv)) {
            char *end;

            /* a number-shaped token the parser refused is one past
             * the range of a double; anything else is not a number. */
            errno = 0;
            strtod(val, &end);
            if (end != val && *end == '\0' && errno == ERANGE)
                return gb_error_set(err, GB_E_USAGE, "%s=%s is outside "
                                    "the range of a double", key, val);
            return gb_error_set(err, GB_E_USAGE,
                                "%s=%s is not a number", key, val);
        }
        if (strcmp(p->type, "bool") == 0 && !parse_bool(val, &iv))
            return gb_error_set(err, GB_E_USAGE,
                                "%s=%s is not y or n", key, val);
        if (strcmp(p->type, "enum") == 0 && p->choices != NULL &&
            !choice_ok(p->choices, val)) {
            char list[256];

            choice_list(p->choices, list, sizeof list);
            return gb_error_set(err, GB_E_USAGE,
                                "%s=%s is not one of %s", key, val, list);
        }
    }
    return 0;
}

/* the layout rule, from the two universal options: binary=beside is
 * the rare escape and says so; pack= is the one knob; unset, the
 * library decides from GB_DATAPATH. the one process-global effect of
 * parsing, kept here so that no tool can forget it; a tool that wants
 * to place its own outputs calls gb_layout_set after parsing. */
static int apply_layout(const gb_args *a, gb_error *err)
{
    const char *b = gb_dict_get(&a->opt, "binary");
    const char *p = gb_dict_get(&a->opt, "pack");

    if (b != NULL) {
        if (strcmp(b, "beside") != 0)
            return gb_error_set(err, GB_E_USAGE,
                                "binary= takes 'beside' and nothing "
                                "else; a packed file is pack=y");
        gb_layout_set(GB_LAYOUT_BESIDE);
        fprintf(stderr, "%s: binary=beside: the binary will be written next "
                        "to the header as a second file; a packed "
                        "file (pack=y) is one file and cannot be "
                        "orphaned\n", a->prog);
    } else if (p != NULL) {
        gb_layout_set(gbcli_bool(a, "pack", 0) ? GB_LAYOUT_PACKED
                                               : GB_LAYOUT_SPLIT);
    } else {
        gb_layout_set(GB_LAYOUT_AUTO);
    }
    return 0;
}

/* what the reader has to say about an input it read all the same (a
 * d<i> or o<i> that is not a number, read as its default), printed
 * under the tool's name as the note of an output is (gbcli_stamp).
 * the tools open their inputs themselves, so the library hands each
 * line here (note.h) and no tool prints it. */
static const char *note_prog = "tool";

static void input_note(const char *line)
{
    fprintf(stderr, "%s: %s\n", note_prog, line);
}

static int check_files(const gb_args *a, const gb_tool *tool, gb_error *err);

int gbcli_parse(gb_args *a, const gb_tool *tool, int argc, char **argv,
                gb_error *err)
{
    int i;

    memset(a, 0, sizeof *a);
    gb_dict_init(&a->opt);
    a->prog = (tool != NULL) ? tool->name : "tool";

    note_prog = a->prog;
    gb_note_sink_set(input_note);

    for (i = 1; i < argc; i++) {
        if (parse_one(a, tool, argc, argv, &i, err) != 0) return -1;
    }
    if (check_types(a, tool, err) != 0) return -1;
    if (apply_layout(a, err) != 0)      return -1;
    return check_files(a, tool, err);
}

void gbcli_free(gb_args *a)
{
    gb_dict_free(&a->opt);
    free(a->pos);
    a->pos     = NULL;
    a->npos    = 0;
    a->pos_cap = 0;
}

int gbcli_has(const gb_args *a, const char *key)
{
    return gb_dict_get(&a->opt, key) != NULL;
}

int gbcli_int(const gb_args *a, const char *key, int def)
{
    const char *v = gb_dict_get(&a->opt, key);
    int         out;

    return (v != NULL && gb_parse_int(v, &out)) ? out : def;
}

double gbcli_float(const gb_args *a, const char *key, double def)
{
    const char *v = gb_dict_get(&a->opt, key);
    double      out;

    return (v != NULL && gb_parse_double(v, &out)) ? out : def;
}

const char *gbcli_str(const gb_args *a, const char *key, const char *def)
{
    const char *v = gb_dict_get(&a->opt, key);

    return (v != NULL) ? v : def;
}

int gbcli_bool(const gb_args *a, const char *key, int def)
{
    const char *v = gb_dict_get(&a->opt, key);
    int         out;

    if (v == NULL) return def;
    return parse_bool(v, &out) ? out : def;
}

/* the default probe says what this build can say. a cuda build
 * installs its own at startup (a wrapper over cudaGetDeviceCount);
 * reaching this default from one is a build wiring bug and reads as
 * a fallback, never as a card. the tests install fakes. */
static int gbcli_probe_default(const char **reason)
{
#ifdef GB_WITH_CUDA
    *reason = "cuda build without a probe";
#else
    *reason = "not a cuda build";
#endif
    return 0;
}

gb_device_probe gbcli_device_probe = gbcli_probe_default;

int gbcli_device_select(const gb_args *a, gb_device *dev)
{
    const char *want   = gbcli_str(a, "device", "auto");
    const char *reason = NULL;

    if (strcmp(want, "cpu") == 0) {
        /* forcing the fallback on purpose is not a fallback: silent. */
        *dev = GB_DEVICE_CPU;
        return 0;
    }
    if (strcmp(want, "auto") != 0 && strcmp(want, "cuda") != 0) {
        fprintf(stderr, "%s: device=%s is not one of auto, cpu, cuda\n",
                a->prog, want);
        return -1;
    }
    if (gbcli_device_probe(&reason) > 0) {
        *dev = GB_DEVICE_CUDA;
        return 0;
    }
    if (reason == NULL) reason = "no cuda device found";
    if (strcmp(want, "cuda") == 0) {
        /* a hard requirement refuses before any output exists. */
        fprintf(stderr, "%s: device=cuda but %s\n", a->prog, reason);
        return -1;
    }
    /* the one notice the local-gpu directive requires: once per run,
     * on stderr, with the reason. a silent fallback is a bug. */
    fprintf(stderr, "%s: device=cpu (%s)\n", a->prog, reason);
    *dev = GB_DEVICE_CPU;
    return 0;
}

/* tolerance for turning a coordinate into an index: a coordinate that
 * misses a sample by less than this fraction of a sampling interval
 * still selects it. (c - o) / d carries the rounding of doubles as
 * large as c and o, about COORD_ULPS epsilons of the larger over |d|
 * in samples, which passes COORD_EPS once that ratio passes about
 * 1e6, late in a day of 250 Hz samples (issue #480); the tolerance is
 * then that rounding, never more than COORD_TOL_MAX of a sample. */
#define COORD_EPS     1e-9
#define COORD_ULPS    4.0
#define COORD_TOL_MAX 1e-2

/* the sample index a coordinate bound names on an axis, rounded up
 * (a lower bound) or down (an upper one), saturated to int so that a
 * bound far past the axis reads as its end on every architecture. -1
 * with a message when the bound is not a number or the axis has no
 * coordinate to place it by. */
static int coord_index(const gb_args *a, const char *prog, int ax,
                       const char *key, gb_axis in, int up, int *idx)
{
    const char *tok = gbcli_str(a, key, "");
    double      c   = gbcli_float(a, key, 0.0);
    double      t, tol;

    if (in.d == 0.0) {
        fprintf(stderr, "%s: %s= on axis %d, whose d%d=0 gives no "
                "coordinate to select by; use f%d= and n%d=\n",
                prog, key, ax, ax, ax, ax);
        return -1;
    }
    if (!(c == c)) {
        fprintf(stderr, "%s: %s=%s is not a coordinate\n", prog, key, tok);
        return -1;
    }
    t = (c - in.o) / in.d;
    if (!(t == t)) {
        fprintf(stderr, "%s: %s=%s cannot be placed on axis %d\n",
                prog, key, tok, ax);
        return -1;
    }
    tol = COORD_ULPS * DBL_EPSILON * fmax(fabs(c), fabs(in.o)) / fabs(in.d);
    if (!(tol <= COORD_TOL_MAX)) tol = COORD_TOL_MAX;
    if (tol < COORD_EPS)         tol = COORD_EPS;
    t = up ? ceil(t - tol) : floor(t + tol);
    if (t >= 2147483647.0)       *idx = INT_MAX;
    else if (t <= -2147483648.0) *idx = INT_MIN;
    else                         *idx = (int)t;
    return 0;
}

int gbcli_axis_window(const gb_args *a, const char *prog, int ax,
                      gb_axis in, gb_win *w)
{
    char fkey[16], nkey[16], jkey[16], minkey[16], maxkey[16];
    int  last = in.n - 1;
    int  has_f, has_n;

    snprintf(fkey,   sizeof fkey,   "f%d",   ax);
    snprintf(nkey,   sizeof nkey,   "n%d",   ax);
    snprintf(jkey,   sizeof jkey,   "j%d",   ax);
    snprintf(minkey, sizeof minkey, "min%d", ax);
    snprintf(maxkey, sizeof maxkey, "max%d", ax);

    w->j = gbcli_int(a, jkey, 1);
    if (w->j < 1) {
        fprintf(stderr, "%s: %s=%d must be positive\n", prog, jkey, w->j);
        return -1;
    }

    /* the coordinate bounds turn into indices; which bound sets the
     * start depends on the sign of d. an explicit f or n wins over
     * min or max whatever that sign (issue #484): f leaves min unread
     * and n leaves max unread, so on d < 0, where max sets the start
     * and min the end, either leaves both unread. an axis with d = 0
     * has no coordinates, so a bound on it is refused rather than
     * ignored. */
    has_f = gbcli_has(a, fkey);
    has_n = gbcli_has(a, nkey);
    w->f  = 0;
    if (has_f) {
        w->f = gbcli_int(a, fkey, 0);
        if (w->f < 0) w->f += in.n;
        if (w->f < 0 || w->f >= in.n) {
            fprintf(stderr, "%s: f%d=%d outside the axis of %d\n",
                prog, ax, gbcli_int(a, fkey, 0), in.n);
            return -1;
        }
    } else {
        const char *key = in.d >= 0.0 ? minkey : maxkey;

        if (gbcli_has(a, key) && !(in.d < 0.0 && has_n)) {
            int lo;

            if (coord_index(a, prog, ax, key, in, 1, &lo) != 0) return -1;
            if (lo > last) {
                fprintf(stderr, "%s: %s selects nothing on axis %d\n",
                        prog, key, ax);
                return -1;
            }
            if (lo > 0) w->f = lo;
        }
    }

    if (has_n) {
        w->n = gbcli_int(a, nkey, 0);
        if (w->n < 1) {
            fprintf(stderr, "%s: %s=%d must be positive\n",
                prog, nkey, w->n);
            return -1;
        }
        if (w->f + (int64_t)(w->n - 1) * w->j > last) {
            fprintf(stderr,
                    "%s: n%d=%d wants more than the axis holds\n",
                    prog, ax, w->n);
            return -1;
        }
    } else {
        const char *key = in.d >= 0.0 ? maxkey : minkey;

        if (gbcli_has(a, key) && !(in.d < 0.0 && has_f)) {
            int hi;

            if (coord_index(a, prog, ax, key, in, 0, &hi) != 0) return -1;
            if (hi < w->f) {
                fprintf(stderr,
                        "%s: %s selects nothing on axis %d\n",
                        prog, key, ax);
                return -1;
            }
            if (hi < last) last = hi;
        }
        w->n = last < w->f ? 0 : (last - w->f) / w->j + 1;
    }
    return 0;
}


int gbcli_list(const char *prog, const char *what, const char *str,
               int n, double *out)
{
    const char *p = str;
    int         got = 0;

    for (;;) {
        char  *end;
        double v = strtod(p, &end);

        if (end == p) {
            fprintf(stderr, "%s: %s: cannot parse '%s'\n",
                    prog, what, str);
            return -1;
        }
        if (got == n) {
            fprintf(stderr, "%s: %s lists more than %d entr%s\n",
                    prog, what, n, n == 1 ? "y" : "ies");
            return -1;
        }
        out[got++] = v;
        p = end;
        if (*p == '\0') break;
        if (*p != ',') {
            fprintf(stderr, "%s: %s: cannot parse '%s'\n",
                    prog, what, str);
            return -1;
        }
        p++;
    }
    while (got < n) { out[got] = out[got - 1]; got++; }
    return 0;
}

int gbcli_npos(const gb_args *a)
{
    return a->npos;
}

const char *gbcli_pos(const gb_args *a, int i)
{
    if (i < 0 || i >= a->npos) return NULL;
    return a->pos[i];
}

/* whether every positional of the tool is an input, by the registry:
 * it declares an input read by position whose count has no upper
 * end, "one or more" (cat, add, in) or "two or more" (interleave),
 * the rule by which the flow engine names such a tool's output
 * output= (issue #416). a row with an = in its name is a parameter's
 * file. a tool the registry does not hold is not one. */
static int pos_all_inputs(const gb_args *a)
{
    const gb_tool *tool = gb_tool_find(a->prog);
    int            i;

    if (tool == NULL) return 0;
    for (i = 0; i < tool->ninputs; i++) {
        const gb_input *in = &tool->inputs[i];

        if (strchr(in->name, '=') != NULL) continue;
        if (strcmp(in->count, "none")        != 0 &&
            strcmp(in->count, "one")         != 0 &&
            strcmp(in->count, "one or none") != 0) return 1;
    }
    return 0;
}

/* with -i or input= a tool has that one input, and a tool whose
 * positionals are all inputs has them too, after it: they went
 * unread without a word, at exit 0 (found with issue #282). */
int gbcli_ninput(const gb_args *a)
{
    if (gbcli_has(a, "input")) return pos_all_inputs(a) ? 1 + a->npos : 1;
    return (a->npos > 0) ? a->npos : 1;
}

const char *gbcli_input(const gb_args *a, int idx)
{
    const char *v;

    if (!gbcli_has(a, "input")) {
        v = gbcli_pos(a, idx);
    } else if (idx == 0) {
        v = gb_dict_get(&a->opt, "input");
    } else {
        v = pos_all_inputs(a) ? gbcli_pos(a, idx - 1) : NULL;
    }
    if (v == NULL || strcmp(v, "-") == 0) return NULL;
    return v;
}

/* a byte's ASCII lower case, whatever the locale. */
static int ascii_lower(int c)
{
    return (c >= 'A' && c <= 'Z') ? c - 'A' + 'a' : c;
}

/* s with the case of its ASCII letters swapped, into t of size n: 0
 * when s has no such letter or t is too small. */
static int swap_case(const char *s, char *t, size_t n)
{
    size_t i, k = strlen(s);
    int    any = 0;

    if (k + 1 > n) return 0;
    for (i = 0; i <= k; i++) {
        int c = (unsigned char)s[i];

        if (c >= 'a' && c <= 'z')      { c = c - 'a' + 'A'; any = 1; }
        else if (c >= 'A' && c <= 'Z') { c = c - 'A' + 'a'; any = 1; }
        t[i] = (char)c;
    }
    return any;
}

/* whether the entry name of the directory dir is found by its name
 * with the case of its letters swapped, as one file: 1, 0, or -1 when
 * it cannot tell (a name with no letter, a name that is not there). */
static int folds_by(const char *dir, const char *name)
{
    char        sw[GB_PATH_MAX_CLI], p[GB_PATH_MAX_CLI], q[GB_PATH_MAX_CLI];
    const char *sep;
    struct stat a, b;
    int         k;

    if (!swap_case(name, sw, sizeof sw)) return -1;
    sep = (dir[0] != '\0' && dir[strlen(dir) - 1] == '/') ? "" : "/";
    k   = snprintf(p, sizeof p, "%s%s%s", dir, sep, name);
    if (k < 0 || k >= (int)sizeof p) return -1;
    k   = snprintf(q, sizeof q, "%s%s%s", dir, sep, sw);
    if (k < 0 || k >= (int)sizeof q) return -1;
    if (lstat(p, &a) != 0) return -1;
    if (lstat(q, &b) != 0) return errno == ENOENT ? 0 : -1;
    return a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}

/* whether the directory dir looks names up without regard to case, as
 * macOS formats its disks and as Windows, FAT and a casefolded ext4
 * directory do. asked of the first of its entries whose name has an
 * ASCII letter, and when none has, of dir by its own name in its
 * parent: nothing is written to find out, and 0 when nothing tells.
 * _folds_case of cliargs.py asks the same, in the same order. */
static int folds_case(const char *dir)
{
    DIR           *d;
    struct dirent *e;
    char           r[GB_PATH_MAX_CLI], *s;
    int            k = 0, f = -1;

    if ((d = opendir(dir)) != NULL) {
        while (f < 0 && k < 256 && (e = readdir(d)) != NULL) {
            if (strcmp(e->d_name, ".") == 0 || strcmp(e->d_name, "..") == 0)
                continue;
            k++;
            f = folds_by(dir, e->d_name);
        }
        closedir(d);
    }
    if (f >= 0) return f;
    if (realpath(dir, r) == NULL) return 0;
    s = strrchr(r, '/');
    if (s == NULL || s[1] == '\0') return 0;
    if (s == r) return folds_by("/", s + 1) == 1;
    *s = '\0';
    return folds_by(r, s + 1) == 1;
}

/* the directory of path into dir, of size n, and its last part; null
 * when dir is too small. */
static const char *split_path(const char *path, char *dir, size_t n)
{
    const char *s = strrchr(path, '/');
    size_t      k = (s == NULL) ? 1 : (s == path) ? 1 : (size_t)(s - path);

    if (k + 1 > n) return NULL;
    if (s == NULL) dir[0] = '.';
    else           memcpy(dir, path, k);
    dir[k] = '\0';
    return s == NULL ? path : s + 1;
}

/* the same file: by name, after resolving links, or as one regular
 * file by device and inode (a hard link, or a name the file system
 * finds without regard to case). two names of which no file is there
 * yet are one file when they are one name in one directory, or names
 * alike but for the case of their ASCII letters in a directory that
 * looks names up without regard to case: on macOS c.rsf and C.rsf are
 * one file, and an output and a side output so named were written one
 * over the other at exit 0. a missing output cannot be an input; a
 * missing input is not this function's error. _same_file of
 * cliargs.py is the same rule. */
static int same_file(const char *x, const char *y)
{
    char        rx[GB_PATH_MAX_CLI], ry[GB_PATH_MAX_CLI];
    const char *bx, *by;
    struct stat sx, sy;
    size_t      i;

    if (strcmp(x, y) == 0) return 1;
    if (realpath(x, rx) != NULL && realpath(y, ry) != NULL) {
        if (strcmp(rx, ry) == 0)                      return 1;
        if (stat(rx, &sx) != 0 || stat(ry, &sy) != 0) return 0;
        return S_ISREG(sx.st_mode) && S_ISREG(sy.st_mode)
            && sx.st_dev == sy.st_dev && sx.st_ino == sy.st_ino;
    }
    if (lstat(x, &sx) == 0 || lstat(y, &sy) == 0) return 0;
    bx = split_path(x, rx, sizeof rx);
    by = split_path(y, ry, sizeof ry);
    if (bx == NULL || by == NULL || bx[0] == '\0') return 0;
    if (strlen(bx) != strlen(by))                  return 0;
    for (i = 0; bx[i] != '\0'; i++) {
        if (ascii_lower((unsigned char)bx[i]) != ascii_lower((unsigned char)by[i]))
            return 0;
    }
    if (stat(rx, &sx) != 0 || stat(ry, &sy) != 0)         return 0;
    if (sx.st_dev != sy.st_dev || sx.st_ino != sy.st_ino) return 0;
    return strcmp(bx, by) == 0 || folds_case(rx) == 1;
}

/* the file on standard input, by device and inode, when stdin is a
 * file at all: `tool out=x.rsf < x.rsf` names the input nowhere the
 * positionals can see, and is the one clash they cannot catch. */
static int same_as_stdin(const char *path)
{
    struct stat sp, si;

    if (fstat(STDIN_FILENO, &si) != 0 || !S_ISREG(si.st_mode)) return 0;
    if (stat(path, &sp) != 0)                                   return 0;
    return sp.st_dev == si.st_dev && sp.st_ino == si.st_ino;
}

/* the file standard output is redirected to, by device and inode,
 * when stdout is a file at all: the shell makes it before the tool
 * starts, so `winselect in.rsf rmsout=s.rsf > s.rsf` named one file
 * twice, and the output replaced the side output at exit 0 (issue
 * #610). a pipe, a terminal and /dev/null are no file. */
static int same_as_stdout(const char *path)
{
    struct stat sp, so;

    if (fstat(STDOUT_FILENO, &so) != 0 || !S_ISREG(so.st_mode)) return 0;
    if (stat(path, &sp) != 0)                                   return 0;
    return sp.st_dev == so.st_dev && sp.st_ino == so.st_ino;
}

/* whether the primary output goes to standard output: output= or out=
 * names - or nothing, and with neither, the call names fewer than two
 * files by position and input= (the destination is then the last of
 * them, as every tool with a side output reads it, and as the python
 * tools' side_clash does). with the output in a file, stdout carries
 * no data, and `rmsout=/dev/stdout > r.rsf` is one file written once
 * (the ultrareview of 2026-12-24). */
static int stdout_carries_output(const gb_args *a)
{
    const char *v = gb_dict_get(&a->opt, "output");
    int         n = a->npos + (gbcli_has(a, "input") ? 1 : 0);

    if (v == NULL) v = gb_dict_get(&a->opt, "out");
    if (v == NULL && n >= 2) v = a->pos[a->npos - 1];
    return v == NULL || strcmp(v, "-") == 0;
}

/* whether a parameter of the call names the file as one the tool
 * reads, by the registry: a parameter whose tool.toml says file = "in"
 * (the tool schema under docs/specs, issue #306), as nmo reads vel=
 * and eikonal recs=. `nmo vel=v.rsf in.rsf v.rsf` ran at exit 0 and
 * wrote over the velocity while it was read (found with issue #282).
 * math, whose files are bound to names nobody declared, gives them to
 * gbcli_open_output_reads. */
static int read_by_param(const gb_tool *tool, const gb_args *a,
                         const char *path)
{
    int i;

    if (tool == NULL) return 0;
    for (i = 0; i < tool->nparams; i++) {
        const gb_param *p = &tool->params[i];
        const char     *val;

        if (p->name == NULL || p->file == NULL) continue;
        if (strcmp(p->file, "in") != 0)         continue;
        val = gb_dict_get(&a->opt, p->name);
        if (val != NULL && same_file(val, path)) return 1;
    }
    return 0;
}

/* the refusal of a destination that is also an input, in one place. */
static int output_clash(gb_error *err, const char *path)
{
    return gb_error_set(err, GB_E_USAGE, "output '%s' is also an input; a "
                        "tool cannot read and overwrite one file. write to "
                        "another name, then mv", path);
}

/* a pipe or a regular file on standard input that no input reads:
 * cat, add and interleave take their inputs from the positionals
 * alone, so a call ported without the - loses what was piped in, at
 * exit 0 and with a plausible shape. one line says so and the tool
 * goes on, since the call is valid (issue #248). /dev/null, a
 * terminal and a closed descriptor are neither, so a flow's first
 * stage and a batch job hear nothing. call it before the inputs
 * open: a file opened on a closed descriptor 0 would be taken for
 * the standard input. */
void gbcli_stdin_unread(const gb_args *a, const char *prog)
{
    struct stat si;
    int         i, n = gbcli_ninput(a);

    for (i = 0; i < n; i++)
        if (gbcli_input(a, i) == NULL) return;
    if (fstat(STDIN_FILENO, &si) != 0)                    return;
    if (!S_ISFIFO(si.st_mode) && !S_ISREG(si.st_mode))    return;
    fprintf(stderr, "%s: the standard input is a %s and no - names it, "
            "so it is not read\n", prog,
            S_ISFIFO(si.st_mode) ? "pipe" : "file");
}

/* the line gbcli_output prints for positional i, which no input
 * reads: the file, how the destination was named, and how many inputs
 * the tool reads by position (slot of them). in the tool's name, as
 * gbcli_stdin_unread says its line. */
static void unread_note(const gb_args *a, int i, int slot)
{
    static const char *const reads[] = { "no input", "one input",
                                         "two inputs" };
    const char *key = gb_dict_get(&a->opt, "output") != NULL
                    ? "-o or output=" : "out=";
    const char *by  = (slot == 0 || !gbcli_has(a, "input")) ? ""
                    : (slot == 1) ? ", named by -i or input="
                    :               ", the first named by -i or input=";

    fprintf(stderr, "%s: '%s' is not read: the output is named by %s, and "
            "%s reads ", a->prog, a->pos[i], key, a->prog);
    if (slot < 3) fprintf(stderr, "%s%s\n", reads[slot], by);
    else          fprintf(stderr, "%d inputs%s\n", slot, by);
}

int gbcli_output(const gb_args *a, int pos_idx, const char **path,
                 gb_error *err)
{
    const char *v = gb_dict_get(&a->opt, "output");
    int         i, slot = pos_idx;

    *path = NULL;
    if (v == NULL) v = gb_dict_get(&a->opt, "out");
    /* with the input named by -i or input= and one positional, that
     * positional is the destination of a tool whose input comes before
     * it. it was looked for one place on, so the result went to the
     * standard output and the file named was never made, without a
     * word (found with issue #282). a call that fills both places
     * (-i in.rsf x.rsf out.rsf) is read as it always was, the last
     * the destination: the flow engine writes a plain task so when a
     * parameter names its input and inputs= lists another file for
     * the order of the tasks (docs/guide/formats.md). */
    if (pos_idx > 0 && gbcli_has(a, "input") && a->npos <= pos_idx) pos_idx--;
    /* a positional past the destination is never read: a typo, or a
     * third file the tool has no slot for, and it is refused rather
     * than ignored. */
    if (pos_idx >= 0 && a->npos > pos_idx + 1) {
        return gb_error_set(err, GB_E_USAGE, "expected %s, got %d positionals",
                            pos_idx == 0 ? "an output" : "input and output",
                            a->npos);
    }
    /* with the destination named by -o, output= or out=, every
     * positional is an input, and the tool reads as many by position
     * as lie before its destination, one fewer when -i or input= names
     * the first. one more is read by nothing: `tool a.rsf out=o.rsf
     * b.rsf` runs on a.rsf, the option's destination winning as it
     * always has, and it left b.rsf out without a word (found with
     * issue #282). the call runs as before and one line on stderr
     * names each file that is not read. the destination named a second
     * time, in its own place, is no other file and nothing is said. */
    if (v != NULL && slot >= 0) {
        int nin = slot - ((slot > 0 && gbcli_has(a, "input")) ? 1 : 0);

        if (!(a->npos == nin + 1 && same_file(a->pos[nin], v)))
            for (i = nin; i < a->npos; i++) unread_note(a, i, slot);
    }
    if (v == NULL && pos_idx >= 0) v = gbcli_pos(a, pos_idx);
    if (v == NULL || strcmp(v, "-") == 0) return 0;

    /* a tool cannot read and overwrite one file: the truncation lands
     * before the read, or after it by luck of buffering, and either
     * way the input is gone. refused here, before anything opens. */
    for (i = 0; i < a->npos; i++) {
        if (i == pos_idx) continue;
        if (same_file(a->pos[i], v)) goto clash;
    }
    {
        const char *in = gb_dict_get(&a->opt, "input");

        if (in != NULL && same_file(in, v)) goto clash;
    }
    if (same_as_stdin(v)) goto clash;
    if (read_by_param(gb_tool_find(a->prog), a, v)) goto clash;
    *path = v;
    return 0;
clash:
    return output_clash(err, v);
}

gb_file *gbcli_open_output(const gb_args *a, int pos_idx, gb_error *err)
{
    return gbcli_open_output_reads(a, pos_idx, NULL, 0, err);
}

gb_file *gbcli_open_output_reads(const gb_args *a, int pos_idx,
                                 const char *const *reads, int nreads,
                                 gb_error *err)
{
    const char *path;
    int         i;

    if (gbcli_output(a, pos_idx, &path, err) != 0) return NULL;
    for (i = 0; path != NULL && i < nreads; i++) {
        if (same_file(reads[i], path)) {
            output_clash(err, path);
            return NULL;
        }
    }
    return gb_open_write(path, err);
}

/* where a tool that prints a report (attr, disfil, in) writes it. a
 * report is text, not rsf: no positional is its destination and
 * gb_open_write does not serve. -o/--output or out= names the file,
 * resolved by gbcli_output and held to its same-file rule, and *path
 * is that name, or null for the standard output. with one set the
 * tool reports on one file, and a second, which could get no answer,
 * is refused rather than ignored (issue #282). nothing is created
 * here. */
int gbcli_report_output(const gb_args *a, int one, const char **path,
                        gb_error *err)
{
    int n = a->npos + (gbcli_has(a, "input") ? 1 : 0);

    *path = NULL;
    if (one && n > 1)
        return gb_error_set(err, GB_E_USAGE, "expected one input, got %d: a "
                            "report is of one file, and output= names where "
                            "it is written", n);
    return gbcli_output(a, -1, path, err);
}

/* the report's file takes the place of the standard output, so the
 * tool prints as it always did and a child it starts (the python side
 * of in, for a store) writes there too. called once the tool has its
 * input, so that a refusal leaves no file behind; a null path is the
 * standard output and nothing is done. */
int gbcli_report_begin(const char *path, gb_error *err)
{
    int fd, en;

    if (path == NULL) return 0;
    fflush(stdout);
    fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0 && dup2(fd, STDOUT_FILENO) >= 0) {
        if (fd != STDOUT_FILENO) close(fd);
        return 0;
    }
    en = errno;
    if (fd >= 0) close(fd);
    return gb_error_set(err, GB_E_IO, "cannot create '%s': %s", path,
                        strerror(en));
}

/* whether the file a parameter names as an output is also a
 * positional (the inputs and the primary output alike), a routed
 * name, the file on standard input, the file standard output is
 * redirected to when the primary output goes there, or a file a
 * parameter names as an input: fopen("wb")
 * on an input truncates it while it is being read, and two handles on
 * one output write one header in turn. */
static int named_clash(const gb_tool *tool, const gb_args *a, const char *v)
{
    static const char *const routes[] = { "input", "output", "out" };
    size_t r;
    int    i;

    for (i = 0; i < a->npos; i++) {
        if (same_file(a->pos[i], v)) return 1;
    }
    for (r = 0; r < sizeof routes / sizeof routes[0]; r++) {
        const char *o = gb_dict_get(&a->opt, routes[r]);

        if (o != NULL && same_file(o, v)) return 1;
    }
    return same_as_stdin(v) ||
           (stdout_carries_output(a) && same_as_stdout(v)) ||
           read_by_param(tool, a, v);
}

/* the refusal of an output a parameter names, in one place. */
static int named_refusal(gb_error *err, const char *key, const char *v)
{
    return gb_error_set(err, GB_E_USAGE, "%s='%s' is also an input or the "
                        "output; a tool cannot read and overwrite one file, "
                        "or write one file twice. write to another name, "
                        "then mv", key, v);
}

int gbcli_output_named(const gb_args *a, const char *key, const char **path,
                       gb_error *err)
{
    const char *v = gb_dict_get(&a->opt, key);

    *path = NULL;
    if (v == NULL) return 0;
    if (v[0] == '\0') {
        return gb_error_set(err, GB_E_USAGE, "%s= names no file", key);
    }
    /* the same rule as the primary output, against every positional
     * (the inputs and the primary output alike) and the routed names. */
    if (named_clash(gb_tool_find(a->prog), a, v))
        return named_refusal(err, key, v);
    *path = v;
    return 0;
}

/* the same-file rule over the files the registry says the call names,
 * as the call is parsed and so before a tool opens anything: a
 * parameter whose tool.toml says file = "in" or file = "out" (the
 * tool schema under docs/specs, issue #306). a file a parameter
 * reads is no destination of output= or out= (the destination a
 * positional names is gbcli_output's to find, since the tool alone
 * says where it lies), and a file a parameter writes is held to
 * gbcli_output_named's rule whether or not the tool calls it. the
 * sentences are those two routines'. two files a call writes through
 * parameters may not be one file either: the second written would
 * win, and the call could never give both (qout=x.rsf tierout=x.rsf);
 * the later of the two in the tool's table is the one named, in
 * gbcli_output_named's sentence. two names of a file that is not
 * there yet are one file when they are one name in one directory, or
 * alike but for case where the directory does not tell case apart
 * (same_file). a parameter named as the grammar's own routes are
 * (grey's out=, the picture) is the destination itself and is held
 * where that is resolved; a value of - is no file, and an empty one
 * is gbcli_output_named's to refuse. nothing is looked at when the
 * call asks for the help, the version or the schema. */
static const char *file_named(const gb_args *a, const gb_param *p)
{
    const char *v;

    if (p->name == NULL || p->file == NULL)  return NULL;
    if (strcmp(p->name, "input")  == 0 ||
        strcmp(p->name, "output") == 0 ||
        strcmp(p->name, "out")    == 0)      return NULL;
    v = gb_dict_get(&a->opt, p->name);
    if (v == NULL || v[0] == '\0' || strcmp(v, "-") == 0) return NULL;
    return v;
}

static int check_files(const gb_args *a, const gb_tool *tool, gb_error *err)
{
    const char *dst;
    int         i, j;

    if (tool == NULL || a->help || a->version || a->describe) return 0;
    dst = gb_dict_get(&a->opt, "output");
    if (dst == NULL) dst = gb_dict_get(&a->opt, "out");
    if (dst != NULL && strcmp(dst, "-") == 0) dst = NULL;
    for (i = 0; i < tool->nparams; i++) {
        const gb_param *p = &tool->params[i];
        const char     *v = file_named(a, p);

        if (v == NULL) continue;
        if (strcmp(p->file, "in") == 0) {
            if (dst != NULL && same_file(v, dst)) return output_clash(err, dst);
            continue;
        }
        if (named_clash(tool, a, v)) return named_refusal(err, p->name, v);
        for (j = 0; j < i; j++) {
            const gb_param *q = &tool->params[j];
            const char     *w = file_named(a, q);

            if (w != NULL && strcmp(q->file, "out") == 0 && same_file(w, v))
                return named_refusal(err, p->name, v);
        }
    }
    return 0;
}

/* a small growable string for composing the history line. */
typedef struct {
    char  *s;
    size_t len;
    size_t cap;
} gb_sbuf;

static int sb_put(gb_sbuf *b, const char *s, int sane)
{
    size_t n = strlen(s);
    size_t i;

    if (b->len + n + 1 > b->cap) {
        size_t cap = (b->cap == 0) ? 128 : b->cap;
        char  *p;

        while (cap < b->len + n + 1) cap *= 2;
        p = realloc(b->s, cap);
        if (p == NULL) return -1;
        b->s   = p;
        b->cap = cap;
    }
    for (i = 0; i < n; i++) {
        char c = s[i];

        if (sane) {
            if (c == '=')                              c = ':';
            if (c == '\n' || c == '\r' || c == '\t')   c = ' ';
            if (c == '\x0c')                           c = ' ';
        }
        b->s[b->len++] = c;
    }
    b->s[b->len] = '\0';
    return 0;
}

/* a value as the header will carry it, not as it was typed: a float
 * given as 1e-3 is stamped 0.001, the token the header itself gets
 * (ADR 0006 as amended). a typed tool goes by the declared type; an
 * open-parameter tool (put, math) by what the text parses as, the
 * same reading put itself makes. everything else is verbatim. */
static const char *stamp_value(const gb_tool *tool, const char *key,
                               const char *val, char *buf, size_t cap)
{
    const gb_param *p = tool != NULL ? gb_param_find(tool, key) : NULL;
    int             is_float;
    int64_t         iv;
    double          dv;

    if (p != NULL)
        is_float = strcmp(p->type, "float") == 0;
    else
        is_float = (tool == NULL || tool->open_params) &&
                   !gb_parse_int64(val, &iv);
    if (is_float && gb_parse_double(val, &dv) &&
        gb_fmt_double(buf, cap, dv) > 0)
        return buf;
    return val;
}

/* the binary bytes the writers of this run held back from a terminal
 * (gb_hold_terminal); gbcli_held_note says them once the tool is done. */
static int64_t held_bytes = 0;

void gbcli_held_note(const char *prog, int rc)
{
    if (rc != 0 || held_bytes <= 0) return;
    fprintf(stderr, "%s: the output is a terminal, so the header alone is "
            "written and %lld bytes of binary are held back: redirect it "
            "(> out.rsf) or name the output (out=out.rsf) to keep them\n",
            prog, (long long)held_bytes);
}

int gbcli_stamp(gb_file *out, const gb_tool *tool, const gb_args *a,
                int ninput, gb_error *err)
{
    gb_sbuf b = { NULL, 0, 0 };
    char    num[GB_NUM_MAX];
    int     k;
    int     rc = -1;

    if (gb_open_note(out) != NULL)
        fprintf(stderr, "%s: %s\n", a->prog, gb_open_note(out));
    /* an output that is a terminal keeps its header and no binary;
     * the count comes back here, for the line the launcher prints
     * when the tool returns (issue #266). */
    gb_hold_terminal(out, &held_bytes);

    if (sb_put(&b, "# ", 0) != 0)                                goto done;
    if (sb_put(&b, tool != NULL ? tool->name : a->prog, 1) != 0) goto done;
    if (sb_put(&b, " " GB_VERSION, 0) != 0)                      goto done;

    for (k = 0; k < gb_dict_count(&a->opt); k++) {
        const char *key = gb_dict_key_at(&a->opt, k);

        /* -i/-o/out= route files and pack=/binary= place bytes; none
         * of them is a parameter of the computation. */
        if (strcmp(key, "input")  == 0 ||
            strcmp(key, "output") == 0 ||
            strcmp(key, "out")    == 0 ||
            strcmp(key, "pack")   == 0 ||
            strcmp(key, "binary") == 0) continue;
        if (sb_put(&b, " ", 0) != 0 ||
            sb_put(&b, key, 1) != 0 ||
            sb_put(&b, ":", 0) != 0 ||
            sb_put(&b, stamp_value(tool, key, gb_dict_val_at(&a->opt, k),
                                   num, sizeof num), 1) != 0) goto done;
    }

    if (ninput > 0 && sb_put(&b, " <", 0) != 0) goto done;
    for (k = 0; k < ninput; k++) {
        const char *in = gbcli_input(a, k);

        if (sb_put(&b, " ", 0)                    != 0 ||
            sb_put(&b, in != NULL ? in : "-", 1)  != 0) goto done;
    }

    rc = gb_history_stamp(out, b.s, err);
    free(b.s);
    return rc;

done:
    free(b.s);
    return gb_error_set(err, GB_E_NOMEM, "cannot compose the history line");
}

static int wants_usage(const gb_args *a, int argc)
{
    if (a->help) return 1;
    return argc <= 1 && isatty(fileno(stdin));
}

/* whether a call that names no input reads the standard input, by
 * the registry: the tool has one input to name, a row whose count is
 * one or one or more. a row with an = in its name is a parameter's
 * file and is not counted; a generator has none, math may have none,
 * and a tool that wants two (convolve, correlate, interleave) refuses
 * such a call before it reads anything. */
static int reads_stdin_unnamed(const gb_tool *tool)
{
    int i, need = 0;

    if (tool == NULL) return 0;
    for (i = 0; i < tool->ninputs; i++) {
        const gb_input *in = &tool->inputs[i];

        if (strchr(in->name, '=') != NULL) continue;
        if (strcmp(in->count, "one") == 0 ||
            strcmp(in->count, "one or more") == 0) need += 1;
        else if (strcmp(in->count, "two or more") == 0) need += 2;
    }
    return need == 1;
}

/* a call with parameters is not asking for the usage, and with no
 * input named and a terminal on standard input it used to read the
 * keyboard without a word. one line says where the input is looked
 * for, and the read goes on as before, for whoever does type a
 * header (issue #266). the line is printed here, before the tool
 * checks its parameters, so it claims no read: a refusal may follow. */
int gbcli_wants_usage(const gb_args *a, int argc)
{
    if (wants_usage(a, argc)) return 1;
    if (a->npos == 0 && !gbcli_has(a, "input") && !a->describe &&
        !a->version && reads_stdin_unnamed(gb_tool_find(a->prog)) &&
        isatty(fileno(stdin)))
        fprintf(stderr, "%s: no input is named and the standard input is "
                "a terminal: name an rsf file or pipe one in, or type it "
                "here\n", a->prog);
    return 0;
}

static void json_str(const char *s)
{
    fputc('"', stdout);
    for (; s != NULL && *s != '\0'; s++) {
        switch (*s) {
        case '"':  fputs("\\\"", stdout); break;
        case '\\': fputs("\\\\", stdout); break;
        case '\n': fputs("\\n",  stdout); break;
        case '\t': fputs("\\t",  stdout); break;
        default:
            /* every other control byte has no bare spelling in json. */
            if ((unsigned char)*s < 0x20) printf("\\u%04x", (unsigned char)*s);
            else                          fputc(*s, stdout);
        }
    }
    fputc('"', stdout);
}

/* a comma list of the registry as json strings, nothing for NULL. */
static void json_list(const char *s)
{
    while (s != NULL && *s != '\0') {
        const char *c = strchr(s, ',');
        size_t      n = (c != NULL) ? (size_t)(c - s) : strlen(s);
        char        buf[128];

        snprintf(buf, sizeof buf, "%.*s", (int)n, s);
        json_str(buf);
        s += n;
        if (c != NULL) {
            fputc(',', stdout);
            s++;
        }
    }
}

/* the schema is stable and versioned because the flow engine parses
 * it. adding a field is safe; changing the meaning of one is not, and
 * would need the schema version raised. */
const char *(*gbcli_build_hash)(const char *name) = NULL;

/* the module a python-backed tool runs and whether it is handed the
 * tool's name first, which --describe reports so that the flow engine
 * starts the module as the shim would and keys the task on its
 * package, a sibling's tool among them (ADR 0046, the amendment of
 * 2026-12-19). set by gbcli_python_tool around its describe; NULL for
 * a tool written in C. */
static const char *g_py_module = NULL;
static int         g_py_named  = 0;

/* 1 when the tool declares a parameter of this name itself: its own
 * row is the one that governs (grey's out= is the picture, not the
 * universal alias of output=), so the universal row is not listed
 * beside it (issue #256). */
static int tool_declares(const gb_tool *tool, const char *name)
{
    int i;

    if (tool == NULL) return 0;
    for (i = 0; i < tool->nparams; i++)
        if (tool->params[i].name != NULL &&
            strcmp(tool->params[i].name, name) == 0) return 1;
    return 0;
}

void gbcli_describe(const gb_tool *tool)
{
    int i, first;

    printf("{\"schema\":\"" GB_SCHEMA("tool") "\",\"name\":");
    json_str(tool != NULL ? tool->name : "");
    printf(",\"version\":\"%s\"", GB_VERSION);
    /* what the tool was built from, hashed by the build; the flow
     * engine's identity of the tool (ADR 0076). */
    if (tool != NULL && gbcli_build_hash != NULL) {
        const char *h = gbcli_build_hash(tool->name);

        if (h != NULL) printf(",\"build_hash\":\"%s\"", h);
    }
    if (g_py_module != NULL) {
        fputs(",\"python\":{\"module\":", stdout);
        json_str(g_py_module);
        printf(",\"named\":%s}", g_py_named ? "true" : "false");
    }
    fputs(",\"summary\":", stdout);
    json_str(tool != NULL ? tool->summary : "");
    /* an open-parameter tool takes keys nobody declared (put, math);
     * the flow engine's plan-time validation defers those keys to the
     * tool rather than rejecting them. */
    printf(",\"open\":%s",
           (tool != NULL && tool->open_params) ? "true" : "false");
    /* the device story: kinds is what the tool could do, cuda_built
     * what this build can do, so a flow can refuse device=cuda on a
     * cpu-only install at plan time. absent means cpu-only; see
     * docs/design/gpu-device-story.md. */
    if (tool != NULL && tool->device != NULL) {
        const char *k = tool->device;

        fputs(",\"device\":{\"kinds\":[", stdout);
        while (*k != '\0') {
            const char *c = strchr(k, ',');
            size_t      n = (c != NULL) ? (size_t)(c - k) : strlen(k);

            if (k != tool->device) fputc(',', stdout);
            fputc('"', stdout);
            fwrite(k, 1, n, stdout);
            fputc('"', stdout);
            k += n + ((c != NULL) ? 1 : 0);
        }
#ifdef GB_WITH_CUDA
        fputs("],\"cuda_built\":true}", stdout);
#else
        fputs("],\"cuda_built\":false}", stdout);
#endif
    }
    fputs(",\"description\":", stdout);
    json_str(tool != NULL ? tool->description : "");
    fputs(",\"usage\":[", stdout);
    for (i = 0; tool != NULL && i < tool->nusage; i++) {
        if (i > 0) fputc(',', stdout);
        json_str(tool->usage[i]);
    }
    fputs("],\"inputs\":[", stdout);
    for (i = 0; tool != NULL && i < tool->ninputs; i++) {
        const gb_input *in = &tool->inputs[i];

        if (i > 0) fputc(',', stdout);
        fputs("{\"name\":", stdout);   json_str(in->name);
        fputs(",\"count\":", stdout);  json_str(in->count);
        fputs(",\"format\":", stdout); json_str(in->format);
        fputs(",\"doc\":", stdout);    json_str(in->doc);
        fputc('}', stdout);
    }
    fputs("],\"examples\":[", stdout);
    for (i = 0; tool != NULL && i < tool->nexamples; i++) {
        const gb_example *e = &tool->examples[i];

        if (i > 0) fputc(',', stdout);
        fputs("{\"title\":", stdout);  json_str(e->title);
        fputs(",\"cmd\":", stdout);    json_str(e->cmd);
        fputs(",\"expect\":", stdout); json_str(e->expect);
        printf(",\"refuses\":%s", e->refuses ? "true" : "false");
        fputs(",\"needs\":[", stdout);
        json_list(e->needs);
        fputs("]}", stdout);
    }
    fputs("],\"references\":[", stdout);
    for (i = 0; tool != NULL && i < tool->nreferences; i++) {
        if (i > 0) fputc(',', stdout);
        json_str(tool->references[i]);
    }
    fputc(']', stdout);

    fputs(",\"params\":[", stdout);
    for (i = 0; tool != NULL && i < tool->nparams; i++) {
        const gb_param *p = &tool->params[i];
        const gb_param *t;
        int             al;

        if (p->name == NULL) continue;
        t  = resolve(tool, p);
        al = t != p;
        if (i > 0) fputc(',', stdout);
        fputs("{\"name\":", stdout);
        json_str(p->name);
        fputs(",\"type\":", stdout);
        json_str(t != NULL ? t->type : p->type);
        fputs(",\"default\":", stdout);
        if (p->def == NULL || al) fputs("null", stdout);
        else                      json_str(p->def);
        fputs(",\"doc\":", stdout);
        json_str(p->doc);
        if (al) {
            fputs(",\"alias\":", stdout);
            json_str(p->def);
        }
        /* an enum's values, so a flow can refuse a bad one at plan
         * time and a completion can offer them. */
        if (t != NULL && t->choices != NULL) {
            const char *c = t->choices;

            fputs(",\"choices\":[", stdout);
            while (*c != '\0') {
                const char *e = strchr(c, ',');
                size_t      n = (e != NULL) ? (size_t)(e - c) : strlen(c);

                if (c != t->choices) fputc(',', stdout);
                fputc('"', stdout);
                fwrite(c, 1, n, stdout);
                fputc('"', stdout);
                c += n + ((e != NULL) ? 1 : 0);
            }
            fputc(']', stdout);
        }
        /* a parameter that names a file, and whether the tool reads
         * it or writes it (issue #306). */
        if (t != NULL && t->file != NULL) {
            fputs(",\"file\":", stdout);
            json_str(t->file);
        }
        fputc('}', stdout);
    }
    fputs("],\"universal\":[", stdout);
    for (i = 0, first = 1; i < gb_universal_count; i++) {
        if (tool_declares(tool, gb_universal_params[i].name)) continue;
        if (!first) fputc(',', stdout);
        first = 0;
        fputs("{\"name\":", stdout);
        json_str(gb_universal_params[i].name);
        fputs(",\"type\":", stdout);
        json_str(gb_universal_params[i].type);
        if (gb_universal_params[i].file != NULL) {
            fputs(",\"file\":", stdout);
            json_str(gb_universal_params[i].file);
        }
        fputc('}', stdout);
    }
    fputs("]}\n", stdout);
}

void gbcli_usage_head(const char *prog, const char *summary)
{
    fprintf(stderr, "%s%s: %s\n\n", GB_CLI_PREFIX, prog, summary);
}

/* an axis family: consecutive rows whose names differ at exactly one
 * position, the digits counting up there, with one type, one default,
 * and docs that differ only where the digit does. it renders as a
 * single n[1-9]= row. */
static int fam_run(const gb_param *p, int nparams, int i, int *pos)
{
    int run = 1;
    int at  = -1;

    for (; i + run < nparams && run < 9; run++) {
        const gb_param *a = &p[i];
        const gb_param *b = &p[i + run];
        char            d0, d;
        int             j, diff = -1;

        if (a->name == NULL || b->name == NULL) break;
        if (strlen(a->name) != strlen(b->name)) break;
        for (j = 0; a->name[j] != '\0'; j++) {
            if (a->name[j] == b->name[j]) continue;
            if (diff != -1) { diff = -2; break; }
            diff = j;
        }
        if (diff < 0) break;
        d0 = a->name[diff];
        d  = (char)(d0 + run);
        if (d0 < '1' || d0 > '8' || d > '9') break;
        if (b->name[diff] != d) break;
        if (at != -1 && diff != at) break;
        if (strcmp(a->type, b->type) != 0) break;
        if ((a->def == NULL) != (b->def == NULL)) break;
        if (a->def != NULL && strcmp(a->def, b->def) != 0) break;
        if ((a->file == NULL) != (b->file == NULL)) break;
        if (a->file != NULL && strcmp(a->file, b->file) != 0) break;
        if (strlen(a->doc) != strlen(b->doc)) break;
        for (j = 0; a->doc[j] != '\0'; j++)
            if (a->doc[j] != b->doc[j] &&
                (a->doc[j] != d0 || b->doc[j] != d)) break;
        if (a->doc[j] != '\0') break;
        at = diff;
    }
    *pos = at;
    return run;
}

static void row_head(char *head, size_t sz, const gb_param *p,
                     int run, int pos)
{
    size_t k;

    if (run > 1)
        k = (size_t)snprintf(head, sz, "%.*s[%c-%c]%s", pos, p->name,
                             p->name[pos], (char)(p->name[pos] + run - 1),
                             p->name + pos + 1);
    else
        k = (size_t)snprintf(head, sz, "%s", p->name);
    if (p->def != NULL && strcmp(p->type, "alias") != 0 && k < sz)
        snprintf(head + k, sz - k, "=%s", p->def);
}

int gbcli_param_row(const struct gb_tool *tool, int i, char *head,
                    size_t hsz, char *doc, size_t dsz)
{
    const gb_param *p = tool->params;
    const char     *da, *dz;
    int             run, pos;
    size_t          k = 0;

    run = fam_run(p, tool->nparams, i, &pos);
    if (run > 1)
        snprintf(head, hsz, "%.*s[%c-%c]%s", pos, p[i].name,
                 p[i].name[pos], (char)(p[i].name[pos] + run - 1),
                 p[i].name + pos + 1);
    else
        snprintf(head, hsz, "%s", p[i].name);
    /* the doc of the first member, the varying digit widened to the
     * family's range, as usage_rows prints it. */
    da = p[i].doc;
    dz = p[i + run - 1].doc;
    for (; *da != '\0' && k + 4 < dsz; da++, dz++) {
        if (*da != *dz) {
            doc[k++] = *da;
            doc[k++] = '-';
        }
        doc[k++] = *dz;
    }
    if (dsz > 0) doc[k < dsz ? k : dsz - 1] = '\0';
    return run;
}

static void usage_rows(FILE *fp, const gb_param *params, int nparams)
{
    int i, run, pos;
    int w = 0;

    for (i = 0; i < nparams; i += run) {
        char head[64];

        run = fam_run(params, nparams, i, &pos);
        if (params[i].name == NULL) continue;
        row_head(head, sizeof head, &params[i], run, pos);
        if ((int)strlen(head) > w) w = (int)strlen(head);
    }
    for (i = 0; i < nparams; i += run) {
        char        head[64];
        const char *da, *dz;

        run = fam_run(params, nparams, i, &pos);
        if (params[i].name == NULL) continue;
        row_head(head, sizeof head, &params[i], run, pos);
        if (strcmp(params[i].type, "alias") == 0)
            fprintf(fp, "  %-*s  [alias of %s=] ", w, head,
                    params[i].def);
        else if (params[i].file != NULL)
            fprintf(fp, "  %-*s  [%s, file %s] ", w, head, params[i].type,
                    params[i].file);
        else
            fprintf(fp, "  %-*s  [%s] ", w, head, params[i].type);
        /* the doc of the first member, the varying digit widened to
         * the family's range. */
        da = params[i].doc;
        dz = params[i + run - 1].doc;
        for (; *da != '\0'; da++, dz++) {
            if (*da != *dz) fprintf(fp, "%c-%c", *da, *dz);
            else            fputc(*da, fp);
        }
        fputc('\n', fp);
    }
}

static void usage_body(FILE *fp, const gb_tool *tool)
{
    int i, w = 0;

    fprintf(fp, "%s%s: %s\n\n", GB_CLI_PREFIX, tool->name, tool->summary);
    for (i = 0; i < tool->nusage; i++)
        fprintf(fp, "%s %s\n", i == 0 ? "usage:" : "      ", tool->usage[i]);
    fprintf(fp, "\n%s", tool->description);
    if (tool->ninputs > 0) {
        fprintf(fp, "\ninputs:\n");
        for (i = 0; i < tool->ninputs; i++) {
            int n = (int)strlen(tool->inputs[i].name);

            if (n > w) w = n;
        }
        for (i = 0; i < tool->ninputs; i++) {
            const gb_input *in = &tool->inputs[i];

            fprintf(fp, "  %-*s  %s, %s: %s\n", w, in->name, in->count,
                    in->format, in->doc);
        }
    }
}

/* the parameter reference and the universal options, to fp. */
static void usage_tail(FILE *fp, const gb_tool *tool)
{
    gb_param uni[64];
    int      i, nuni = 0;

    if (tool->nparams > 0 && tool->params[0].name != NULL) {
        fprintf(fp, "\nparameters:\n");
        usage_rows(fp, tool->params, tool->nparams);
    }
    if (tool->open_params)
        fprintf(fp, "\nany other key is accepted; the text above "
                "says what they mean here.\n");
    for (i = 0; i < gb_universal_count && nuni < 64; i++)
        if (!tool_declares(tool, gb_universal_params[i].name))
            uni[nuni++] = gb_universal_params[i];
    fprintf(fp, "\nuniversal options:\n");
    usage_rows(fp, uni, nuni);
    fprintf(fp, "\n`%s%s --help` and `%s doc %s` print this text; "
            "`%s%s --describe` is it as json.\n", GB_CLI_PREFIX,
            tool->name, GB_CLI_PREFIX, tool->name, GB_CLI_PREFIX,
            tool->name);
}

/* a help that was asked for is output: the text of gb doc, on stdout,
 * so that it pipes and pages (issue #257). the short usage answers a
 * slip, a bare call at a terminal, and stays on stderr. */
void gbcli_usage(const gb_tool *tool, int full)
{
    if (tool == NULL) return;
    if (full) {
        gbcli_doc(tool);
        return;
    }
    usage_body(stderr, tool);
}

/* an example's command after the prompt, one line of it per line: a
 * line after the first is set under the first, six spaces in, unless
 * the line before ends a word in a backslash (a value list broken
 * mid-word), where a space would split the word when pasted. */
static void doc_cmd(const char *cmd)
{
    const char *s    = cmd;
    int         glue = 0;

    fputs("    $ ", stdout);
    for (;;) {
        const char *nl = strchr(s, '\n');
        size_t      n  = (nl != NULL) ? (size_t)(nl - s) : strlen(s);

        if (s != cmd && !glue) fputs("      ", stdout);
        fwrite(s, 1, n, stdout);
        fputc('\n', stdout);
        if (nl == NULL) break;
        glue = n >= 2 && s[n - 1] == '\\' && s[n - 2] != ' ';
        s    = nl + 1;
    }
}

void gbcli_doc(const gb_tool *tool)
{
    int i;

    if (tool == NULL) return;
    /* what --help prints too, on stdout: one text, two doors. */
    usage_body(stdout, tool);
    usage_tail(stdout, tool);
    if (tool->nexamples > 0) {
        printf("\nexamples (each one runs in ci with GB_DATAPATH set, and "
               "prints what it says):\n");
        for (i = 0; i < tool->nexamples; i++) {
            const gb_example *e = &tool->examples[i];

            printf("\n  %s\n", e->title);
            if (e->needs_doc != NULL)
                printf("    needs: %s\n", e->needs_doc);
            doc_cmd(e->cmd);
            printf("    %s %s\n",
                   e->refuses ? "refuses:" : "prints:  ", e->expect);
        }
    }
    if (tool->nreferences > 0) {
        printf("\nreferences:\n");
        for (i = 0; i < tool->nreferences; i++)
            printf("  %s\n", tool->references[i]);
    }
}

void gbcli_usage_tail(const gb_tool *tool)
{
    if (tool == NULL) return;
    usage_tail(stderr, tool);
}

int gbcli_fail(const char *prog, const gb_error *err)
{
    fprintf(stderr, "%s: %s\n", prog, gb_error_msg(err));
    return 1;
}

int gbcli_python_tool(const char *name, const char *tail, int pass_name,
                      int argc, char **argv)
{
    gb_args  a;
    gb_error e;
    char   **v;
    int      i, rc;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find(name), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail(name, &e);
    }
    if (a.describe) {
        char module[128];

        gbcli_python_module(tail, module, sizeof module);
        g_py_module = module;
        g_py_named  = pass_name;
        gbcli_describe(gb_tool_find(name));
        g_py_module = NULL;
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("%s %s\n", name, GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    /* the python side refuses a terminal for an input itself, so the
     * usage test alone, without the line gbcli_wants_usage adds. */
    if (wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find(name), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }
    gbcli_free(&a);

    /* the launcher names the tool in a refusal it prints (PY_BOOT) */
    setenv("GB_TOOL", name, 1);
    if (!pass_name)
        return gbcli_exec_python(tail, argc - 1, argv + 1);

    v = malloc(((size_t)argc + 1) * sizeof *v);
    if (v == NULL) {
        fprintf(stderr, "%s: out of memory\n", name);
        return 127;
    }
    v[0] = (char *)name;
    for (i = 1; i < argc; i++) v[i] = argv[i];
    v[argc] = NULL;
    rc = gbcli_exec_python(tail, argc, v);         /* only on failure */
    free(v);
    return rc;
}
