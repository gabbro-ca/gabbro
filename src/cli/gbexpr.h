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
#ifndef GBEXPR_H
#define GBEXPR_H

#include <stddef.h>

/* the expression engine behind math and headermath: a string compiles
 * once into a flat postfix program, then runs against a value per
 * named variable, one element at a time or a run of elements at once.
 *
 * the grammar is + - * / ^ with ^ right-associative and outranking
 * the unary minus, parentheses, numbers, pi, single-argument function
 * calls, and free identifiers. every free identifier becomes a
 * variable slot in order of first appearance; what a name means is
 * the caller's business, which is how the same engine serves data,
 * coordinates, bound files, and header rows. */

#define GB_EXPR_MAXOPS  256
#define GB_EXPR_MAXVARS 24
#define GB_EXPR_MAXSTK  64
#define GB_EXPR_MAXDEPTH 64     /* nesting the recursive parser allows */

typedef struct {
    int    kind;
    double num;
    int    var;
    double (*fn)(double);
} gb_expr_op;

typedef struct {
    const char *src;
    const char *p;
    const char *prog;       /* tool name, for messages              */
    gb_expr_op  ops[GB_EXPR_MAXOPS];
    int         nops;
    char        vars[GB_EXPR_MAXVARS][32];
    int         nvars;
    int         depth;      /* parser nesting, held to GB_EXPR_MAXDEPTH */
    int         stk;        /* stack slots the program needs        */
    int         err;
} gb_expr;

/* compile src; returns 0, or -1 with a message on stderr naming
 * prog. the variable names land in x->vars, in slot order. */
int gb_expr_compile(gb_expr *x, const char *prog, const char *src);

/* evaluate with vals[i] the value of variable slot i. */
double gb_expr_eval(const gb_expr *x, const double *vals);

/* evaluate n elements at once: vars[i] holds the n values of variable
 * slot i and out takes the n results, each the value gb_expr_eval
 * gives for that element, bit for bit. work is room for x->stk * n
 * doubles; out and work overlap nothing else. */
void gb_expr_eval_n(const gb_expr *x, const double *const *vars, size_t n,
                    double *out, double *work);

#endif /* GBEXPR_H */
