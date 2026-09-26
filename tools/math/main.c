/* the math tool: Evaluate an expression over data and coordinates.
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
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbexpr.h"
#include "gbutil.h"
#include "tools.h"

/* what each variable slot of the compiled expression names here:
 * the input data, one coordinate axis, or a bound file. */
enum { V_INPUT, V_COORD, V_FILE };

typedef struct {
    int kind;
    int axis;               /* V_COORD                           */
    int file;               /* V_FILE: index into vf[] and tvf[] */
} vmap;

int gb_tool_math(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    gb_file    *vf[GB_EXPR_MAXVARS] = { NULL };
    float      *tin = NULL;
    float      *tvf[GB_EXPR_MAXVARS] = { NULL };
    float      *trow = NULL;
    gb_expr     m;
    vmap        vm[GB_EXPR_MAXVARS];
    int         nfiles = 0;
    int         used_input = 0;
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
        gbcli_usage(gb_tool_find("math"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    /* result= names the expression (expr= is the traditional
     * synonym), so the destination takes every form the other
     * tools take, -o and --output included. */
    expr = gbcli_str(&a, "result", NULL);
    if (expr != NULL && gbcli_has(&a, "expr")) {
        fprintf(stderr, "math: result= and expr= together; they are "
                "the same thing\n");
        gbcli_free(&a);
        return 1;
    }
    if (expr == NULL) expr = gbcli_str(&a, "expr", NULL);
    if (expr == NULL) {
        fprintf(stderr, "math: result= names the expression and is required (expr= says the same)\n");
        gbcli_free(&a);
        return 1;
    }
    if (gb_expr_compile(&m, "math", expr) != 0) {
        gbcli_free(&a);
        return 1;
    }

    /* each name the expression uses is the input, a coordinate, or
     * a file to bind; a bound file's slot remembers which. */
    for (i = 0; i < m.nvars; i++) {
        const char *name = m.vars[i];

        if (strcmp(name, "input") == 0) {
            vm[i].kind = V_INPUT;
            used_input = 1;
        } else if (name[0] == 'x' && name[1] >= '1' && name[1] <= '9' &&
                   name[2] == '\0') {
            vm[i].kind = V_COORD;
            vm[i].axis = name[1] - '0';
        } else {
            vm[i].kind = V_FILE;
            vm[i].file = nfiles++;
        }
    }

    /* an undeclared key must be one of the expression's file
     * variables: open parameters would otherwise let a typo ride. */
    for (i = 0; i < gb_dict_count(&a.opt); i++) {
        const char *key = gb_dict_key_at(&a.opt, i);
        int         v;

        if (gb_param_find(gb_tool_find("math"), key) != NULL) continue;
        for (v = 0; v < m.nvars; v++)
            if (vm[v].kind == V_FILE && strcmp(m.vars[v], key) == 0)
                break;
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
    if (gen && used_input) {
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
        if (gb_shape_size(n + 1, nd) < 0) {
            fprintf(stderr, "math: the product n1*..*n%d overflows int64\n",
                    nd);
            rc = 1;
            goto done;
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

    /* a coordinate names an axis the frame has, or it is a mistake:
     * x5 on a 2-D frame was silently 0. */
    for (i = 0; i < m.nvars; i++) {
        if (vm[i].kind == V_COORD && vm[i].axis > nd) {
            fprintf(stderr, "math: x%d names axis %d but the frame has %d\n",
                    vm[i].axis, vm[i].axis, nd);
            rc = 1;
            goto done;
        }
    }

    for (i = 0; i < m.nvars; i++) {
        int f;

        if (vm[i].kind != V_FILE) continue;
        f = vm[i].file;
        if (gbcli_str(&a, m.vars[i], NULL) == NULL) {
            fprintf(stderr, "math: '%s' in the expression is not the "
                            "input, a coordinate, or pi; bind it with "
                            "%s=file.rsf\n", m.vars[i], m.vars[i]);
            rc = 1;
            goto done;
        }
        vf[f] = gb_open_read(gbcli_str(&a, m.vars[i], NULL), &e);
        if (vf[f] == NULL) { rc = gbcli_fail("math", &e); goto done; }
        if (gb_format_get(vf[f]) != GB_NATIVE_FLOAT &&
            gb_format_get(vf[f]) != GB_XDR_FLOAT &&
            gb_format_get(vf[f]) != GB_ASCII_FLOAT) {
            fprintf(stderr, "math: %s is not float data; run dd first\n",
                    m.vars[i]);
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            int na = ax <= gb_ndim(vf[f]) ? gb_axis_get(vf[f], ax).n : 1;

            if (na != n[ax]) {
                fprintf(stderr,
                        "math: %s has n%d=%d, the frame has %d\n",
                        m.vars[i], ax, na, n[ax]);
                rc = 1;
                goto done;
            }
        }
        if (gb_ndim(vf[f]) > nd) {
            fprintf(stderr,
                    "math: %s has more axes than the frame\n",
                    m.vars[i]);
            rc = 1;
            goto done;
        }
    }

    out = gb_open_write(gbcli_output(&a, in != NULL ? 1 : 0), &e);
    if (out == NULL) { rc = gbcli_fail("math", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("math"), &a, in != NULL ? 1 : 0, &e) != 0) {
        rc = gbcli_fail("math", &e);
        goto done;
    }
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
    for (i = 0; i < nfiles; i++) {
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
        double  coord[GB_MAX_DIM + 1];
        int64_t rest = t;

        memset(coord, 0, sizeof coord);
        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % n[ax]);

            rest     /= n[ax];
            coord[ax] = oax[ax].o + (double)idx * oax[ax].d;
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
            ssize_t got;

            if (vm[i].kind != V_FILE) continue;
            got = gb_read_floats(vf[vm[i].file], tvf[vm[i].file],
                                 (size_t)n[1], &e);
            if (got < 0) { rc = gbcli_fail("math", &e); goto done; }
            if (got < (ssize_t)n[1]) {
                fprintf(stderr, "math: %s ended early\n", m.vars[i]);
                rc = 1;
                goto done;
            }
        }

        for (s = 0; s < n[1]; s++) {
            double vals[GB_EXPR_MAXVARS];

            coord[1] = oax[1].o + (double)s * oax[1].d;
            for (i = 0; i < m.nvars; i++) {
                if (vm[i].kind == V_INPUT)
                    vals[i] = in != NULL ? (double)tin[s] : 0.0;
                else if (vm[i].kind == V_COORD)
                    vals[i] = vm[i].axis <= nd ? coord[vm[i].axis] : 0.0;
                else
                    vals[i] = (double)tvf[vm[i].file][s];
            }
            trow[s] = (float)gb_expr_eval(&m, vals);
        }
        if (gb_write_floats(out, trow, (size_t)n[1], &e) < 0) {
            rc = gbcli_fail("math", &e);
            goto done;
        }
    }

done:
    free(tin);
    free(trow);
    for (i = 0; i < GB_EXPR_MAXVARS; i++) free(tvf[i]);
    gb_close(in, &e);
    for (i = 0; i < GB_EXPR_MAXVARS; i++)
        if (vf[i] != NULL) gb_close(vf[i], &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("math", &e);
    gbcli_free(&a);
    return rc;
}
