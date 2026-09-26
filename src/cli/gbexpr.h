/* the expression engine behind math and headermath.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#ifndef GBEXPR_H
#define GBEXPR_H

/* the expression engine behind math and headermath: a string compiles
 * once into a flat postfix program, then runs per element against a
 * value per named variable.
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
    int         err;
} gb_expr;

/* compile src; returns 0, or -1 with a message on stderr naming
 * prog. the variable names land in x->vars, in slot order. */
int gb_expr_compile(gb_expr *x, const char *prog, const char *src);

/* evaluate with vals[i] the value of variable slot i. */
double gb_expr_eval(const gb_expr *x, const double *vals);

#endif /* GBEXPR_H */
