/* the add tool: Combine files element by element.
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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 16384
#define MAXIN 64

/* no multiply and add may fuse, so arm64 and x86-64 builds give the
 * same bits: clang on arm64 fuses them by default, and gcc does not
 * without an fma target */
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* axis ax of f, or the unit axis a file without it implies */
static gb_axis axis_or_unit(gb_file *f, int ax)
{
    gb_axis a;

    if (ax <= gb_ndim(f)) return gb_axis_get(f, ax);
    memset(&a, 0, sizeof a);
    a.n = 1;
    a.o = 0.0;
    a.d = 1.0;
    return a;
}

int gb_tool_add(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in[MAXIN] = { NULL };
    gb_file    *out = NULL;
    float      *buf = NULL;
    double     *acc = NULL;
    double     *aci = NULL;     /* the imaginary part, when any input is complex */
    gb_complex *cbuf = NULL;
    double      sc[MAXIN], ad[MAXIN];
    int         isc[MAXIN];     /* input i is complex */
    const char *mode;
    int         nin = 0;
    int         i, ax, nd, op, cplx = 0;
    int64_t     left;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("add"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("add", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("add"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("add %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("add"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    mode = gbcli_str(&a, "mode", "add");
    if (strcmp(mode, "add") == 0)      op = 0;
    else if (strcmp(mode, "mul") == 0) op = 1;
    else if (strcmp(mode, "div") == 0) op = 2;
    else {
        fprintf(stderr, "add: no mode named '%s'\n", mode);
        gbcli_free(&a);
        return 1;
    }

    gbcli_stdin_unread(&a, "add");
    nin = gbcli_ninput(&a);
    if (nin < 1 || nin > MAXIN) {
        fprintf(stderr, "add: between 1 and %d inputs\n", MAXIN);
        gbcli_free(&a);
        return 1;
    }
    if (gbcli_list("add", "scale", gbcli_str(&a, "scale", "1"),
                   nin, sc) != 0 ||
        gbcli_list("add", "add", gbcli_str(&a, "add", "0"),
                   nin, ad) != 0) {
        gbcli_free(&a);
        return 1;
    }

    for (i = 0; i < nin; i++) {
        in[i] = gb_open_read(gbcli_input(&a, i), &e);
        if (in[i] == NULL) { rc = gbcli_fail("add", &e); goto done; }
    }

    /* one shape, one grid, and a float or complex format across the
     * board, checked before the output exists: inputs of one shape
     * whose origins or intervals differ sample different points (the
     * first review of 2026-09-25, 3.12). a real input joins a complex
     * one as its real part (issue #535). */
    nd = gb_ndim(in[0]);
    for (i = 1; i < nin; i++)
        if (gb_ndim(in[i]) > nd) nd = gb_ndim(in[i]);
    for (i = 0; i < nin; i++) {
        gb_format fmt = gb_format_get(in[i]);

        isc[i] = fmt == GB_NATIVE_COMPLEX;
        cplx  |= isc[i];
        if (fmt != GB_NATIVE_FLOAT && fmt != GB_XDR_FLOAT &&
            fmt != GB_ASCII_FLOAT && !isc[i]) {
            gb_refuse_type("add", in[i], NULL,
                           "input %d is not float or complex data", i + 1);
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            gb_axis ai = axis_or_unit(in[i], ax);
            gb_axis a0 = axis_or_unit(in[0], ax);
            char    b1[GB_NUM_MAX], b2[GB_NUM_MAX];

            if (ai.n != a0.n) {
                fprintf(stderr,
                        "add: input %d has n%d=%d, the first has %d\n",
                        i + 1, ax, ai.n, a0.n);
                rc = 1;
                goto done;
            }
            if (ai.o != a0.o || ai.d != a0.d) {
                const int od = ai.o != a0.o;

                fprintf(stderr, "add: input %d has %c%d=%s, the first has "
                        "%c%d=%s\n", i + 1, od ? 'o' : 'd', ax,
                        num(b1, od ? ai.o : ai.d), od ? 'o' : 'd', ax,
                        num(b2, od ? a0.o : a0.d));
                rc = 1;
                goto done;
            }
        }
    }

    out = gbcli_open_output(&a, -1, &e);
    if (out == NULL) { rc = gbcli_fail("add", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("add"), &a, gbcli_ninput(&a), &e) != 0) {
        rc = gbcli_fail("add", &e);
        goto done;
    }
    if (gb_copy_meta(in[0], out, &e) != 0 ||
        (cplx && gb_format_set(out, GB_NATIVE_COMPLEX, &e) != 0)) {
        rc = gbcli_fail("add", &e);
        goto done;
    }

    buf = malloc(CHUNK * sizeof *buf);
    acc = malloc(CHUNK * sizeof *acc);
    if (cplx) {
        aci  = malloc(CHUNK * sizeof *aci);
        cbuf = malloc(CHUNK * sizeof *cbuf);
    }
    if (buf == NULL || acc == NULL || (cplx && (aci == NULL || cbuf == NULL))) {
        fprintf(stderr, "add: out of memory\n");
        rc = 1;
        goto done;
    }

    left = gb_size(in[0]);
    while (left > 0) {
        size_t  want = left > CHUNK ? CHUNK : (size_t)left;
        ssize_t got;
        int64_t k;

        for (i = 0; i < nin; i++) {
            got = isc[i] ? gb_read_complex(in[i], cbuf, want, &e)
                         : gb_read_floats(in[i], buf, want, &e);
            if (got < 0) { rc = gbcli_fail("add", &e); goto done; }
            if ((size_t)got < want) {
                fprintf(stderr, "add: input %d ended early\n", i + 1);
                rc = 1;
                goto done;
            }
            if (!cplx)
                for (k = 0; k < (int64_t)want; k++) {
                    double v = sc[i] * ((double)buf[k] + ad[i]);

                    if (i == 0)          acc[k]  = v;
                    else if (op == 0)    acc[k] += v;
                    else if (op == 1)    acc[k] *= v;
                    else                 acc[k] /= v;
                }
            else
                /* complex arithmetic in double, a real input with no
                 * imaginary part; add= shifts the real part */
                for (k = 0; k < (int64_t)want; k++) {
                    double vr = sc[i] * ((isc[i] ? (double)cbuf[k].re : (double)buf[k]) + ad[i]);
                    double vi = isc[i] ? sc[i] * (double)cbuf[k].im : 0.0;
                    double ar = acc[k], ai = aci[k], den;

                    if (i == 0)       { acc[k] = vr;              aci[k] = vi; }
                    else if (op == 0) { acc[k] = ar + vr;         aci[k] = ai + vi; }
                    else if (op == 1) { acc[k] = ar * vr - ai * vi; aci[k] = ar * vi + ai * vr; }
                    else {
                        den    = vr * vr + vi * vi;
                        acc[k] = (ar * vr + ai * vi) / den;
                        aci[k] = (ai * vr - ar * vi) / den;
                    }
                }
        }
        if (!cplx) {
            for (k = 0; k < (int64_t)want; k++) buf[k] = (float)acc[k];
            if (gb_write_floats(out, buf, want, &e) < 0) {
                rc = gbcli_fail("add", &e);
                goto done;
            }
        } else {
            for (k = 0; k < (int64_t)want; k++) {
                cbuf[k].re = (float)acc[k];
                cbuf[k].im = (float)aci[k];
            }
            if (gb_write_complex(out, cbuf, want, &e) < 0) {
                rc = gbcli_fail("add", &e);
                goto done;
            }
        }
        left -= (int64_t)want;
    }

done:
    free(buf);
    free(acc);
    free(aci);
    free(cbuf);
    for (i = 0; i < nin; i++) if (in[i] != NULL) gb_close(in[i], &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("add", &e);
    gbcli_free(&a);
    return rc;
}
