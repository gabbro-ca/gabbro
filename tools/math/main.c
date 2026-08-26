/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define MAXOPS  256
#define MAXVARS 16
#define MAXSTK  64

static const char *summary =
    "Evaluate an expression over data and coordinates.";

static void usage(void)
{
    gbcli_usage_head("math", summary);
    fprintf(stderr,
            "usage: math expr=\"input*2+1\" in.rsf out.rsf\n"
            "       math n1=100 expr=\"sin(2*pi*x1)\" > out.rsf\n"
            "       math y=other.rsf expr=\"input-y\" < in.rsf\n"
            "\n"
            "  expr=         the expression. input is the data, x1..x9\n"
            "                the coordinates, pi itself; any other name\n"
            "                is a file bound with name=file.rsf, sharing\n"
            "                the input's shape\n"
            "  n1= d1= ...   the shape, when generating with no input;\n"
            "                the axis families work as in spike\n"
            "  --help        this text\n"
            "\n"
            "Operators + - * / ^ and the functions sin cos tan asin\n"
            "acos atan sinh cosh tanh exp log log10 sqrt abs floor\n"
            "ceil. Arithmetic runs in double and writes float. Float\n"
            "inputs only; run dd first.\n");
}

/* the compiled expression: a flat postfix program. var 0 is the
 * input, 1..9 the coordinates, 10 on the bound files. */
enum { OP_NUM, OP_VAR, OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_POW,
       OP_NEG, OP_FUN };

typedef struct {
    int    kind;
    double num;
    int    var;
    double (*fn)(double);
} mop;

typedef struct {
    const char *src;        /* whole expression, for messages       */
    const char *p;          /* cursor                               */
    mop         ops[MAXOPS];
    int         nops;
    char        vars[MAXVARS][32];
    int         nvars;
    int         used_input;
    int         err;
} mexpr;

static const struct { const char *name; double (*fn)(double); } FUNCS[] = {
    { "sin",   sin   }, { "cos",   cos   }, { "tan",  tan   },
    { "asin",  asin  }, { "acos",  acos  }, { "atan", atan  },
    { "sinh",  sinh  }, { "cosh",  cosh  }, { "tanh", tanh  },
    { "exp",   exp   }, { "log",   log   }, { "log10", log10 },
    { "sqrt",  sqrt  }, { "abs",   fabs  }, { "floor", floor },
    { "ceil",  ceil  },
};

static void complain(mexpr *m, const char *what)
{
    if (!m->err)
        fprintf(stderr, "math: %s at '%.8s' in \"%s\"\n",
                what, *m->p ? m->p : "end", m->src);
    m->err = 1;
}

static void emit(mexpr *m, mop o)
{
    if (m->nops == MAXOPS) { complain(m, "expression too long"); return; }
    m->ops[m->nops++] = o;
}

static void skipws(mexpr *m)
{
    while (isspace((unsigned char)*m->p)) m->p++;
}

static void parse_expr(mexpr *m);

static void parse_primary(mexpr *m)
{
    mop o;

    skipws(m);
    memset(&o, 0, sizeof o);

    if (*m->p == '(') {
        m->p++;
        parse_expr(m);
        skipws(m);
        if (*m->p != ')') { complain(m, "missing ')'"); return; }
        m->p++;
        return;
    }
    if (isdigit((unsigned char)*m->p) || *m->p == '.') {
        char *end;

        o.kind = OP_NUM;
        o.num  = strtod(m->p, &end);
        if (end == m->p) { complain(m, "bad number"); return; }
        m->p = end;
        emit(m, o);
        return;
    }
    if (isalpha((unsigned char)*m->p) || *m->p == '_') {
        char name[32];
        int  n = 0;
        int  i;

        while (isalnum((unsigned char)*m->p) || *m->p == '_') {
            if (n < (int)sizeof name - 1) name[n++] = *m->p;
            m->p++;
        }
        name[n] = '\0';
        skipws(m);

        if (*m->p == '(') {
            for (i = 0; i < (int)(sizeof FUNCS / sizeof FUNCS[0]); i++)
                if (strcmp(FUNCS[i].name, name) == 0) break;
            if (i == (int)(sizeof FUNCS / sizeof FUNCS[0])) {
                complain(m, "no such function");
                return;
            }
            m->p++;
            parse_expr(m);
            skipws(m);
            if (*m->p != ')') { complain(m, "missing ')'"); return; }
            m->p++;
            o.kind = OP_FUN;
            o.fn   = FUNCS[i].fn;
            emit(m, o);
            return;
        }
        if (strcmp(name, "pi") == 0) {
            o.kind = OP_NUM;
            o.num  = 3.14159265358979323846;
            emit(m, o);
            return;
        }
        if (strcmp(name, "input") == 0) {
            o.kind = OP_VAR;
            o.var  = 0;
            m->used_input = 1;
            emit(m, o);
            return;
        }
        if (name[0] == 'x' && name[1] >= '1' && name[1] <= '9' &&
            name[2] == '\0') {
            o.kind = OP_VAR;
            o.var  = name[1] - '0';
            emit(m, o);
            return;
        }
        for (i = 0; i < m->nvars; i++)
            if (strcmp(m->vars[i], name) == 0) break;
        if (i == m->nvars) {
            if (m->nvars == MAXVARS) {
                complain(m, "too many file variables");
                return;
            }
            strcpy(m->vars[m->nvars++], name);
        }
        o.kind = OP_VAR;
        o.var  = 10 + i;
        emit(m, o);
        return;
    }
    complain(m, "expected a value");
}

static void parse_factor(mexpr *m);

/* ^ outranks the unary minus, so -x^2 is -(x^2), and associates to
 * the right; its exponent is a factor, so x^-2 still parses. */
static void parse_power(mexpr *m)
{
    mop o;

    parse_primary(m);
    skipws(m);
    if (*m->p == '^') {
        m->p++;
        parse_factor(m);
        memset(&o, 0, sizeof o);
        o.kind = OP_POW;
        emit(m, o);
    }
}

static void parse_factor(mexpr *m)
{
    mop o;

    skipws(m);
    if (*m->p == '-') {
        m->p++;
        parse_factor(m);
        memset(&o, 0, sizeof o);
        o.kind = OP_NEG;
        emit(m, o);
        return;
    }
    if (*m->p == '+') { m->p++; parse_factor(m); return; }
    parse_power(m);
}

static void parse_term(mexpr *m)
{
    mop o;

    parse_factor(m);
    for (;;) {
        skipws(m);
        if (*m->p != '*' && *m->p != '/') return;
        memset(&o, 0, sizeof o);
        o.kind = *m->p == '*' ? OP_MUL : OP_DIV;
        m->p++;
        parse_factor(m);
        emit(m, o);
    }
}

static void parse_expr(mexpr *m)
{
    mop o;

    parse_term(m);
    for (;;) {
        skipws(m);
        if (*m->p != '+' && *m->p != '-') return;
        memset(&o, 0, sizeof o);
        o.kind = *m->p == '+' ? OP_ADD : OP_SUB;
        m->p++;
        parse_term(m);
        emit(m, o);
    }
}

static int compile(mexpr *m, const char *src)
{
    int i, depth, maxdepth;

    memset(m, 0, sizeof *m);
    m->src = src;
    m->p   = src;
    parse_expr(m);
    skipws(m);
    if (!m->err && *m->p != '\0') complain(m, "trailing text");
    if (m->err) return -1;

    depth    = 0;
    maxdepth = 0;
    for (i = 0; i < m->nops; i++) {
        int k = m->ops[i].kind;

        if (k == OP_NUM || k == OP_VAR) depth++;
        else if (k != OP_NEG && k != OP_FUN) depth--;
        if (depth > maxdepth) maxdepth = depth;
    }
    if (maxdepth > MAXSTK) {
        fprintf(stderr, "math: expression too deep\n");
        return -1;
    }
    return 0;
}

/* vals[0] is the input sample, vals[1..9] the coordinates, vals[10..]
 * the bound files' samples. */
static double run_ops(const mexpr *m, const double *vals)
{
    double stk[MAXSTK];
    int    sp = 0;
    int    i;

    for (i = 0; i < m->nops; i++) {
        const mop *o = &m->ops[i];

        switch (o->kind) {
        case OP_NUM: stk[sp++] = o->num;         break;
        case OP_VAR: stk[sp++] = vals[o->var];   break;
        case OP_NEG: stk[sp - 1] = -stk[sp - 1]; break;
        case OP_FUN: stk[sp - 1] = o->fn(stk[sp - 1]); break;
        case OP_ADD: sp--; stk[sp - 1] += stk[sp]; break;
        case OP_SUB: sp--; stk[sp - 1] -= stk[sp]; break;
        case OP_MUL: sp--; stk[sp - 1] *= stk[sp]; break;
        case OP_DIV: sp--; stk[sp - 1] /= stk[sp]; break;
        default:
            sp--;
            stk[sp - 1] = pow(stk[sp - 1], stk[sp]);
            break;
        }
    }
    return stk[sp - 1];
}

int gb_tool_math(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    gb_file    *vf[MAXVARS] = { NULL };
    float      *tin = NULL;
    float      *tvf[MAXVARS] = { NULL };
    float      *trow = NULL;
    mexpr       m;
    const char *expr;
    gb_axis     oax[GB_MAX_DIM + 1];
    int         n[GB_MAX_DIM + 1];
    int         nd, ax, i, gen;
    int64_t     ntr, t, s;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("math"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("math", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("math"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("math %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    expr = gbcli_str(&a, "expr", NULL);
    if (expr == NULL) {
        fprintf(stderr, "math: expr= is required\n");
        gbcli_free(&a);
        return 1;
    }
    if (compile(&m, expr) != 0) {
        gbcli_free(&a);
        return 1;
    }

    /* an undeclared key must be one of the expression's file
     * variables: open parameters would otherwise let a typo ride. */
    for (i = 0; i < gb_dict_count(&a.opt); i++) {
        const char *key = gb_dict_key_at(&a.opt, i);
        int         v;

        if (gb_param_find(gb_tool_find("math"), key) != NULL) continue;
        for (v = 0; v < m.nvars; v++)
            if (strcmp(m.vars[v], key) == 0) break;
        if (v == m.nvars) {
            fprintf(stderr,
                    "math: '%s' is neither an option nor a name the "
                    "expression uses\n", key);
            gbcli_free(&a);
            return 1;
        }
    }

    /* with n1 given the shape is the parameters'; otherwise it is
     * the input's, and the two must not be mixed. */
    gen = gbcli_has(&a, "n1");
    if (gen && m.used_input) {
        fprintf(stderr,
                "math: the expression uses input but n1= generates "
                "without one\n");
        gbcli_free(&a);
        return 1;
    }

    if (gen) {
        nd = 1;
        for (ax = 1; ax <= GB_MAX_DIM; ax++) {
            char key[16];

            snprintf(key, sizeof key, "n%d", ax);
            if (gbcli_has(&a, key)) nd = ax;
        }
        for (ax = 1; ax <= nd; ax++) {
            char nkey[16], dkey[16], okey[16], lkey[16], ukey[16];

            snprintf(nkey, sizeof nkey, "n%d",     ax);
            snprintf(dkey, sizeof dkey, "d%d",     ax);
            snprintf(okey, sizeof okey, "o%d",     ax);
            snprintf(lkey, sizeof lkey, "label%d", ax);
            snprintf(ukey, sizeof ukey, "unit%d",  ax);
            oax[ax].n     = gbcli_int(&a, nkey, 1);
            oax[ax].d     = gbcli_float(&a, dkey, ax == 1 ? 0.004 : 0.1);
            oax[ax].o     = gbcli_float(&a, okey, 0.0);
            oax[ax].label = gbcli_str(&a, lkey,
                                      ax == 1 ? "Time" : "Distance");
            oax[ax].unit  = gbcli_str(&a, ukey, ax == 1 ? "s" : "km");
            if (oax[ax].n < 1) {
                fprintf(stderr, "math: %s must be positive\n", nkey);
                rc = 1;
                goto done;
            }
            n[ax] = oax[ax].n;
        }
    } else {
        in = gb_open_read(gbcli_input(&a, 0), &e);
        if (in == NULL) { rc = gbcli_fail("math", &e); goto done; }
        if (gb_format_get(in) != GB_NATIVE_FLOAT &&
            gb_format_get(in) != GB_XDR_FLOAT &&
            gb_format_get(in) != GB_ASCII_FLOAT) {
            fprintf(stderr, "math: float data only; run dd first\n");
            rc = 1;
            goto done;
        }
        nd = gb_ndim(in);
        for (ax = 1; ax <= nd; ax++) {
            oax[ax] = gb_axis_get(in, ax);
            n[ax]   = oax[ax].n;
        }
    }

    for (i = 0; i < m.nvars; i++) {
        vf[i] = gb_open_read(gbcli_str(&a, m.vars[i], NULL), &e);
        if (vf[i] == NULL) { rc = gbcli_fail("math", &e); goto done; }
        if (gb_format_get(vf[i]) != GB_NATIVE_FLOAT &&
            gb_format_get(vf[i]) != GB_XDR_FLOAT &&
            gb_format_get(vf[i]) != GB_ASCII_FLOAT) {
            fprintf(stderr, "math: %s is not float data; run dd first\n",
                    m.vars[i]);
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            int na = ax <= gb_ndim(vf[i]) ? gb_axis_get(vf[i], ax).n : 1;

            if (na != n[ax]) {
                fprintf(stderr,
                        "math: %s has n%d=%d, the frame has %d\n",
                        m.vars[i], ax, na, n[ax]);
                rc = 1;
                goto done;
            }
        }
        if (gb_ndim(vf[i]) > nd) {
            fprintf(stderr,
                    "math: %s has more axes than the frame\n",
                    m.vars[i]);
            rc = 1;
            goto done;
        }
    }

    out = gb_open_write(gbcli_output(&a, in != NULL ? 1 : 0), &e);
    if (out == NULL) { rc = gbcli_fail("math", &e); goto done; }
    if (in != NULL && gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("math", &e);
        goto done;
    }
    if (in == NULL)
        for (ax = 1; ax <= nd; ax++)
            if (gb_axis_set(out, ax, oax[ax], &e) != 0) {
                rc = gbcli_fail("math", &e);
                goto done;
            }

    tin  = malloc((size_t)n[1] * sizeof *tin);
    trow = malloc((size_t)n[1] * sizeof *trow);
    if (tin == NULL || trow == NULL) {
        fprintf(stderr, "math: out of memory\n");
        rc = 1;
        goto done;
    }
    for (i = 0; i < m.nvars; i++) {
        tvf[i] = malloc((size_t)n[1] * sizeof **tvf);
        if (tvf[i] == NULL) {
            fprintf(stderr, "math: out of memory\n");
            rc = 1;
            goto done;
        }
    }

    ntr = 1;
    for (ax = 2; ax <= nd; ax++) ntr *= n[ax];

    for (t = 0; t < ntr; t++) {
        double  vals[10 + MAXVARS];
        int64_t rest = t;

        memset(vals, 0, sizeof vals);
        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % n[ax]);

            rest    /= n[ax];
            vals[ax] = oax[ax].o + (double)idx * oax[ax].d;
        }

        if (in != NULL) {
            ssize_t got = gb_read_floats(in, tin, (size_t)n[1], &e);

            if (got < 0) { rc = gbcli_fail("math", &e); goto done; }
            if (got < (ssize_t)n[1]) {
                fprintf(stderr, "math: the input ended early\n");
                rc = 1;
                goto done;
            }
        }
        for (i = 0; i < m.nvars; i++) {
            ssize_t got = gb_read_floats(vf[i], tvf[i],
                                         (size_t)n[1], &e);

            if (got < 0) { rc = gbcli_fail("math", &e); goto done; }
            if (got < (ssize_t)n[1]) {
                fprintf(stderr, "math: %s ended early\n", m.vars[i]);
                rc = 1;
                goto done;
            }
        }

        for (s = 0; s < n[1]; s++) {
            vals[1] = oax[1].o + (double)s * oax[1].d;
            vals[0] = in != NULL ? (double)tin[s] : 0.0;
            for (i = 0; i < m.nvars; i++)
                vals[10 + i] = (double)tvf[i][s];
            trow[s] = (float)run_ops(&m, vals);
        }
        if (gb_write_floats(out, trow, (size_t)n[1], &e) < 0) {
            rc = gbcli_fail("math", &e);
            goto done;
        }
    }

done:
    free(tin);
    free(trow);
    for (i = 0; i < MAXVARS; i++) free(tvf[i]);
    gb_close(in, &e);
    for (i = 0; i < MAXVARS; i++)
        if (vf[i] != NULL) gb_close(vf[i], &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("math", &e);
    gbcli_free(&a);
    return rc;
}
