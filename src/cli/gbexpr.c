/* the expression engine behind math and headermath.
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
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gbexpr.h"

enum { OP_NUM, OP_VAR, OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_POW,
       OP_NEG, OP_FUN };

static const struct { const char *name; double (*fn)(double); } FUNCS[] = {
    { "sin",   sin   }, { "cos",   cos   }, { "tan",  tan   },
    { "asin",  asin  }, { "acos",  acos  }, { "atan", atan  },
    { "sinh",  sinh  }, { "cosh",  cosh  }, { "tanh", tanh  },
    { "exp",   exp   }, { "log",   log   }, { "log10", log10 },
    { "sqrt",  sqrt  }, { "abs",   fabs  }, { "floor", floor },
    { "ceil",  ceil  },
};

static void complain(gb_expr *m, const char *what)
{
    if (!m->err)
        fprintf(stderr, "%s: %s at '%.8s' in \"%s\"\n",
                m->prog, what, *m->p ? m->p : "end", m->src);
    m->err = 1;
}

static void emit(gb_expr *m, gb_expr_op o)
{
    if (m->nops == GB_EXPR_MAXOPS) {
        complain(m, "expression too long");
        return;
    }
    m->ops[m->nops++] = o;
}

static void skipws(gb_expr *m)
{
    while (isspace((unsigned char)*m->p)) m->p++;
}

/* the parser recurses once per parenthesis, function call, unary
 * sign and exponent; a formula nested past the cap is refused with a
 * sentence instead of overflowing the stack. once anything has been
 * refused, no recursion goes deeper and no loop reads on: the parse
 * ends at the first refusal. */
static int enter(gb_expr *m)
{
    if (m->err) return 0;
    if (++m->depth > GB_EXPR_MAXDEPTH) {
        complain(m, "nested deeper than the parser allows (64 levels)");
        m->depth--;
        return 0;
    }
    return 1;
}

static void parse_expr(gb_expr *m);

static void parse_primary(gb_expr *m)
{
    gb_expr_op o;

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
            /* a name is taken whole or refused: two names cut to one
             * prefix would bind as one variable. */
            if (n == (int)sizeof name - 1) {
                complain(m, "name longer than 31 characters");
                return;
            }
            name[n++] = *m->p;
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
        for (i = 0; i < m->nvars; i++)
            if (strcmp(m->vars[i], name) == 0) break;
        if (i == m->nvars) {
            if (m->nvars == GB_EXPR_MAXVARS) {
                complain(m, "too many file variables");
                return;
            }
            strcpy(m->vars[m->nvars++], name);
        }
        o.kind = OP_VAR;
        o.var  = i;
        emit(m, o);
        return;
    }
    complain(m, "expected a value");
}

static void parse_factor(gb_expr *m);

/* ^ outranks the unary minus, so -x^2 is -(x^2), and associates to
 * the right; its exponent is a factor, so x^-2 still parses. */
static void parse_power(gb_expr *m)
{
    gb_expr_op o;

    parse_primary(m);
    skipws(m);
    if (*m->p == '^') {
        m->p++;
        if (!enter(m)) return;
        parse_factor(m);
        m->depth--;
        memset(&o, 0, sizeof o);
        o.kind = OP_POW;
        emit(m, o);
    }
}

static void parse_factor(gb_expr *m)
{
    gb_expr_op o;

    skipws(m);
    if (*m->p == '-' || *m->p == '+') {
        int neg = *m->p == '-';

        m->p++;
        if (!enter(m)) return;
        parse_factor(m);
        m->depth--;
        if (neg) {
            memset(&o, 0, sizeof o);
            o.kind = OP_NEG;
            emit(m, o);
        }
        return;
    }
    parse_power(m);
}

static void parse_term(gb_expr *m)
{
    gb_expr_op o;

    parse_factor(m);
    for (;;) {
        skipws(m);
        if (m->err || (*m->p != '*' && *m->p != '/')) return;
        memset(&o, 0, sizeof o);
        o.kind = *m->p == '*' ? OP_MUL : OP_DIV;
        m->p++;
        parse_factor(m);
        emit(m, o);
    }
}

static void parse_expr(gb_expr *m)
{
    gb_expr_op o;

    if (!enter(m)) return;
    parse_term(m);
    for (;;) {
        skipws(m);
        if (m->err || (*m->p != '+' && *m->p != '-')) break;
        memset(&o, 0, sizeof o);
        o.kind = *m->p == '+' ? OP_ADD : OP_SUB;
        m->p++;
        parse_term(m);
        emit(m, o);
    }
    m->depth--;
}

int gb_expr_compile(gb_expr *m, const char *prog, const char *src)
{
    int i, depth, maxdepth;

    memset(m, 0, sizeof *m);
    m->prog = prog;
    m->src  = src;
    m->p    = src;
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
    if (maxdepth > GB_EXPR_MAXSTK) {
        fprintf(stderr, "%s: expression too deep\n", m->prog);
        return -1;
    }
    m->stk = maxdepth;
    return 0;
}

double gb_expr_eval(const gb_expr *m, const double *vals)
{
    double stk[GB_EXPR_MAXSTK];
    int    sp = 0;
    int    i;

    for (i = 0; i < m->nops; i++) {
        const gb_expr_op *o = &m->ops[i];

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

/* one binary step of the program over n elements, a[s] with b[s] into
 * a[s]: the operation gb_expr_eval applies to the two top slots, on
 * every element in turn. each operation is its own loop of one
 * statement, so no compiler joins a multiply and an add into one
 * fused operation, and pow stays the scalar library call. */
static void step_vec(int kind, double *restrict a, const double *restrict b,
                     size_t n)
{
    size_t s;

    switch (kind) {
    case OP_ADD: for (s = 0; s < n; s++) a[s] += b[s];           break;
    case OP_SUB: for (s = 0; s < n; s++) a[s] -= b[s];           break;
    case OP_MUL: for (s = 0; s < n; s++) a[s] *= b[s];           break;
    case OP_DIV: for (s = 0; s < n; s++) a[s] /= b[s];           break;
    default:     for (s = 0; s < n; s++) a[s] = pow(a[s], b[s]); break;
    }
}

/* the same step with one number on the right for every element. */
static void step_num(int kind, double *a, double b, size_t n)
{
    size_t s;

    switch (kind) {
    case OP_ADD: for (s = 0; s < n; s++) a[s] += b;           break;
    case OP_SUB: for (s = 0; s < n; s++) a[s] -= b;           break;
    case OP_MUL: for (s = 0; s < n; s++) a[s] *= b;           break;
    case OP_DIV: for (s = 0; s < n; s++) a[s] /= b;           break;
    default:     for (s = 0; s < n; s++) a[s] = pow(a[s], b); break;
    }
}

static int binary(int kind)
{
    return kind == OP_ADD || kind == OP_SUB || kind == OP_MUL ||
           kind == OP_DIV || kind == OP_POW;
}

/* the program of gb_expr_eval, each step run over the n elements
 * before the next: a stack slot is a vector, slot 0 the output. a
 * number or a variable that the next step takes as its right operand
 * is used where it is, without a slot of its own. */
void gb_expr_eval_n(const gb_expr *m, const double *const *vars, size_t n,
                    double *out, double *work)
{
    double *stk[GB_EXPR_MAXSTK];
    int     sp = 0;
    int     i;
    size_t  s;

    stk[0] = out;
    for (i = 1; i < m->stk; i++) stk[i] = work + (size_t)(i - 1) * n;

    for (i = 0; i < m->nops; i++) {
        const gb_expr_op *o    = &m->ops[i];
        const int         next = i + 1 < m->nops ? m->ops[i + 1].kind : OP_NUM;
        double          (*fn)(double) = o->fn;
        double           *a;

        switch (o->kind) {
        case OP_NUM:
            if (binary(next)) {
                step_num(next, stk[sp - 1], o->num, n);
                i++;
            } else {
                a = stk[sp++];
                for (s = 0; s < n; s++) a[s] = o->num;
            }
            break;
        case OP_VAR:
            if (binary(next)) {
                step_vec(next, stk[sp - 1], vars[o->var], n);
                i++;
            } else {
                memcpy(stk[sp++], vars[o->var], n * sizeof(double));
            }
            break;
        case OP_NEG:
            a = stk[sp - 1];
            for (s = 0; s < n; s++) a[s] = -a[s];
            break;
        case OP_FUN:
            a = stk[sp - 1];
            for (s = 0; s < n; s++) a[s] = fn(a[s]);
            break;
        default:
            sp--;
            step_vec(o->kind, stk[sp - 1], stk[sp], n);
            break;
        }
    }
}
