/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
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

static const char *summary =
    "Evaluate an expression over a table of trace headers.";

static void usage(void)
{
    gbcli_usage_head("headermath", summary);
    fprintf(stderr,
            "usage: headermath expr=\"offset/2\" hdr.rsf out.rsf\n"
            "       headermath expr=\"N+1\" < hdr.rsf > out.rsf\n"
            "\n"
            "  expr=         the expression. axis 1 holds one header\n"
            "                row per trace; a header key key3=\"offset\"\n"
            "                names row 3, the expression uses those\n"
            "                names, and N is the 0-based trace index\n"
            "  --help        this text\n"
            "\n"
            "One value comes out per trace, float, with axis 1 collapsed\n"
            "to a single sample. int and float tables both work; the\n"
            "operators and functions are math's.\n");
}

int gb_tool_headermath(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    float      *frow = NULL;
    int32_t    *irow = NULL;
    gb_expr     m;
    int         vrow[GB_EXPR_MAXVARS];  /* 0 means N, else 1-based row */
    const char *expr;
    int         nrow, nd, ax, i, isint;
    int64_t     ntr, t;
    float       one;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("headermath"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("headermath", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("headermath"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("headermath %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("headermath"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    expr = gbcli_str(&a, "expr", NULL);
    if (expr == NULL) {
        fprintf(stderr, "headermath: expr= is required\n");
        gbcli_free(&a);
        return 1;
    }
    if (gb_expr_compile(&m, "headermath", expr) != 0) {
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("headermath", &e); goto done; }

    isint = gb_format_get(in) == GB_NATIVE_INT;
    if (!isint &&
        gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr,
                "headermath: int or float tables only; run dd first\n");
        rc = 1;
        goto done;
    }

    nd   = gb_ndim(in);
    nrow = gb_axis_get(in, 1).n;

    /* every name the expression uses must be N or a named row. */
    for (i = 0; i < m.nvars; i++) {
        int r;

        if (strcmp(m.vars[i], "N") == 0) {
            vrow[i] = 0;
            continue;
        }
        for (r = 1; r <= nrow; r++) {
            char        key[16];
            const char *name;

            snprintf(key, sizeof key, "key%d", r);
            if (gb_get_string(in, key, &name) &&
                strcmp(name, m.vars[i]) == 0)
                break;
        }
        if (r > nrow) {
            fprintf(stderr,
                    "headermath: no key names '%s'; a header key like "
                    "key1=\"%s\" must name its row\n",
                    m.vars[i], m.vars[i]);
            rc = 1;
            goto done;
        }
        vrow[i] = r;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("headermath", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("headermath"), &a, 1, &e) != 0) {
        rc = gbcli_fail("headermath", &e);
        goto done;
    }
    if (gb_copy_meta_except_format(in, out, &e) != 0) {
        rc = gbcli_fail("headermath", &e);
        goto done;
    }
    if (gb_format_set(out, GB_NATIVE_FLOAT, &e) != 0) {
        rc = gbcli_fail("headermath", &e);
        goto done;
    }
    {
        gb_axis oax = gb_axis_get(in, 1);

        oax.n = 1;
        if (gb_axis_set(out, 1, oax, &e) != 0) {
            rc = gbcli_fail("headermath", &e);
            goto done;
        }
    }

    frow = malloc((size_t)nrow * sizeof *frow);
    irow = malloc((size_t)nrow * sizeof *irow);
    if (frow == NULL || irow == NULL) {
        fprintf(stderr, "headermath: out of memory\n");
        rc = 1;
        goto done;
    }

    ntr = 1;
    for (ax = 2; ax <= nd; ax++) ntr *= gb_axis_get(in, ax).n;

    for (t = 0; t < ntr; t++) {
        double vals[GB_EXPR_MAXVARS];

        if (isint)
            got = gb_read_ints(in, irow, (size_t)nrow, &e);
        else
            got = gb_read_floats(in, frow, (size_t)nrow, &e);
        if (got < 0) { rc = gbcli_fail("headermath", &e); goto done; }
        if (got < (ssize_t)nrow) {
            fprintf(stderr, "headermath: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (i = 0; i < m.nvars; i++) {
            if (vrow[i] == 0)
                vals[i] = (double)t;
            else
                vals[i] = isint ? (double)irow[vrow[i] - 1]
                                : (double)frow[vrow[i] - 1];
        }
        one = (float)gb_expr_eval(&m, vals);
        if (gb_write_floats(out, &one, 1, &e) < 0) {
            rc = gbcli_fail("headermath", &e);
            goto done;
        }
    }

done:
    free(frow);
    free(irow);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("headermath", &e);
    gbcli_free(&a);
    return rc;
}
