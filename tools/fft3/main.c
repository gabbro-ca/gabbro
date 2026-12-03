/* the fft3 tool: the complex fourier transform along one axis, centred, and its inverse.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
/* the fft3 tool: the complex fourier transform along one axis, centred, and its inverse.
 */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

/* the transform is third_party/pocketfft's complex plan (bsd-3, see
 * its MANIFEST.toml); this file chooses the axis, gathers each line
 * along it out of a slab, pads, scales, centres, and says what the
 * header should. test_pocketfft.c pins the library's sign. */

enum { NORM_BACKWARD, NORM_ORTHO, NORM_FORWARD };

/* the next length at or above n with no prime factor beyond 11. -1
 * when no such length fits in an int, which is any n past 2146636800
 * (issue #218, as fft1's since #174). */
static int good_size(int n)
{
    static const int primes[] = { 2, 3, 5, 7, 11 };

    for (;;) {
        int m = n;
        int p;

        for (p = 0; p < 5; p++)
            while (m % primes[p] == 0) m /= primes[p];
        if (m == 1)       return n;
        if (n == INT_MAX) return -1;
        n++;
    }
}

static int parse_norm(const char *s)
{
    if (strcmp(s, "backward") == 0) return NORM_BACKWARD;
    if (strcmp(s, "ortho")    == 0) return NORM_ORTHO;
    if (strcmp(s, "forward")  == 0) return NORM_FORWARD;
    return -1;
}

static double scale_of(int norm, int inverse, int nfft)
{
    switch (norm) {
    case NORM_ORTHO:   return 1.0 / sqrt((double)nfft);
    case NORM_FORWARD: return inverse ? 1.0 : 1.0 / (double)nfft;
    default:           return inverse ? 1.0 / (double)nfft : 1.0;
    }
}

/* the time axis is the one whose unit is seconds or whose label
 * says so; anything else transforms to a wavenumber. */
static int is_time(const gb_axis *ax)
{
    if (ax->unit && strcmp(ax->unit, "s") == 0) return 1;
    if (ax->label && (strncmp(ax->label, "Time", 4) == 0 ||
                      strncmp(ax->label, "time", 4) == 0)) return 1;
    return 0;
}

static int fail_msg(const char *msg)
{
    fprintf(stderr, "fft3: %s\n", msg);
    return 1;
}

int gb_tool_fft3(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    gb_complex *islab = NULL;
    gb_complex *oslab = NULL;
    double     *line  = NULL;
    double     *work  = NULL;
    cfft_plan   plan  = NULL;
    gb_axis     axin, oax;
    const char *norm_s, *s;
    char        key[32], unit_buf[128];
    int         nd, ax, inverse, norm, opt, shift, nax, nfft, half, k, j;
    int64_t     below, above, slab, ncopy, l;
    double      scale, dval;
    int         ival;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("fft3"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("fft3", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("fft3"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("fft3 %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("fft3"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    ax      = gbcli_int(&a, "axis", 2);
    inverse = gbcli_bool(&a, "inv", 0);
    opt     = gbcli_bool(&a, "opt", 0);
    shift   = gbcli_bool(&a, "shift", 1);
    norm_s  = gbcli_str(&a, "norm", "backward");
    norm    = parse_norm(norm_s);
    if (norm < 0) {
        fprintf(stderr, "fft3: norm=%s is not backward, ortho, or forward\n",
                norm_s);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("fft3", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_COMPLEX) {
        rc = fail_msg("complex data only; run dd type=complex first, or "
                      "fft1 for a real-to-complex transform along axis 1");
        goto done;
    }
    nd = gb_ndim(in);
    if (ax < 1 || ax > nd) {
        fprintf(stderr, "fft3: axis=%d is outside the input's %d\n", ax, nd);
        rc = 1;
        goto done;
    }
    axin = gb_axis_get(in, ax);
    nax  = axin.n;
    if (nax < 1) {
        rc = fail_msg("the axis to transform is empty");
        goto done;
    }
    if (!(axin.d > 0.0)) {
        fprintf(stderr, "fft3: axis %d has no positive sampling interval "
                "(d%d), so the transformed axis cannot be derived; put "
                "d%d= first\n", ax, ax, ax);
        rc = 1;
        goto done;
    }

    if (!inverse) {
        nfft = gbcli_int(&a, "n", nax);
        if (nfft < nax) {
            fprintf(stderr, "fft3: n=%d is shorter than the axis's %d: fft3 "
                    "pads, it never cuts; run window first\n", nfft, nax);
            rc = 1;
            goto done;
        }
        if (opt) {
            int good = good_size(nfft);

            if (good < 0) {
                fprintf(stderr, "fft3: opt=y finds no length at or above "
                        "%d with no prime factor beyond 11 that an int "
                        "holds\n", nfft);
                rc = 1;
                goto done;
            }
            nfft = good;
        }
    } else {
        if (gbcli_has(&a, "n") || opt) {
            rc = fail_msg("n= and opt=y mean nothing on the inverse; the "
                          "length stays what was transformed");
            goto done;
        }
        nfft = nax;
        /* the forward recorded whether it centred the axis; a spectrum
         * from elsewhere is read as the parameter says. */
        snprintf(key, sizeof key, "fft3_ax%d_shift", ax);
        if (gb_get_int(in, key, &ival)) shift = ival != 0;
    }
    half = nfft / 2;

    below = 1;
    for (k = 1; k < ax; k++)  below *= gb_axis_get(in, k).n;
    above = 1;
    for (k = ax + 1; k <= nd; k++) above *= gb_axis_get(in, k).n;
    if (below < 1 || above < 1) {
        rc = fail_msg("the input holds nothing to transform");
        goto done;
    }
    slab = below * (int64_t)(nfft > nax ? nfft : nax);
    if ((uint64_t)slab > SIZE_MAX / sizeof *islab / 2) {
        rc = fail_msg("a slab along that axis is too large to hold");
        goto done;
    }

    islab = malloc((size_t)(below * nax)  * sizeof *islab);
    oslab = malloc((size_t)(below * nfft) * sizeof *oslab);
    line  = malloc((size_t)nfft * 2 * sizeof *line);
    work  = malloc((size_t)nfft * 2 * sizeof *work);
    plan  = make_cfft_plan((size_t)nfft);
    if (islab == NULL || oslab == NULL || line == NULL || work == NULL ||
        plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    scale = scale_of(norm, inverse, nfft);

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("fft3", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("fft3"), &a, 1, &e) != 0) {
        rc = gbcli_fail("fft3", &e);
        goto done;
    }

    oax = axin;
    if (!inverse) {
        if (gb_copy_meta(in, out, &e) != 0) {
            rc = gbcli_fail("fft3", &e);
            goto done;
        }
        /* the origin is derived from the unsnapped interval, so that
         * -3 * (1/6) is -0.5 and not the snapped interval's noise. */
        dval  = 1.0 / ((double)nfft * axin.d);
        oax.n = nfft;
        oax.d = gb_snap(dval);
        oax.o = shift ? gb_snap(-(double)half * dval) : 0.0;
        /* one bin at zero: -(0 * d) is negative zero, printed o=-0. */
        if (oax.o == 0.0) oax.o = 0.0;
        if (is_time(&axin)) {
            oax.label = "Frequency";
            oax.unit  = (axin.unit && strcmp(axin.unit, "s") == 0) ? "Hz" : NULL;
        } else {
            oax.label = "Wavenumber";
            oax.unit  = NULL;
        }
        if (oax.unit == NULL && axin.unit && axin.unit[0]) {
            snprintf(unit_buf, sizeof unit_buf, "1/%s", axin.unit);
            oax.unit = unit_buf;
        }
        if (gb_axis_set(out, ax, oax, &e) != 0) {
            rc = gbcli_fail("fft3", &e);
            goto done;
        }
        snprintf(key, sizeof key, "fft3_ax%d_o", ax);
        if (gb_put_float(out, key, axin.o, &e) != 0) goto put_fail;
        snprintf(key, sizeof key, "fft3_ax%d_d", ax);
        if (gb_put_float(out, key, axin.d, &e) != 0) goto put_fail;
        snprintf(key, sizeof key, "fft3_ax%d_shift", ax);
        if (gb_put_int(out, key, shift, &e) != 0) goto put_fail;
        if (axin.label) {
            snprintf(key, sizeof key, "fft3_ax%d_label", ax);
            if (gb_put_string(out, key, axin.label, &e) != 0) goto put_fail;
        }
        if (axin.unit) {
            snprintf(key, sizeof key, "fft3_ax%d_unit", ax);
            if (gb_put_string(out, key, axin.unit, &e) != 0) goto put_fail;
        }
    } else {
        snprintf(key, sizeof key, "fft3_ax%d_", ax);
        if (gb_copy_meta_skip(in, out, key, &e) != 0 ||
            gb_format_set(out, GB_NATIVE_COMPLEX, &e) != 0) {
            rc = gbcli_fail("fft3", &e);
            goto done;
        }
        oax.n = nfft;
        snprintf(key, sizeof key, "fft3_ax%d_d", ax);
        oax.d = gb_get_float(in, key, &dval) && dval > 0.0
              ? dval : gb_snap(1.0 / ((double)nfft * axin.d));
        snprintf(key, sizeof key, "fft3_ax%d_o", ax);
        oax.o = gb_get_float(in, key, &dval) ? dval : 0.0;
        snprintf(key, sizeof key, "fft3_ax%d_label", ax);
        oax.label = gb_get_string(in, key, &s) ? s : NULL;
        snprintf(key, sizeof key, "fft3_ax%d_unit", ax);
        oax.unit  = gb_get_string(in, key, &s) ? s : NULL;
        if (gb_axis_set(out, ax, oax, &e) != 0) {
            rc = gbcli_fail("fft3", &e);
            goto done;
        }
    }

    /* one slab per position on the axes above: every line along the
     * axis, at stride `below`, gathered, transformed, scattered. */
    ncopy = below * nax;
    for (l = 0; l < above; l++) {
        ssize_t got = gb_read_complex(in, islab, (size_t)ncopy, &e);
        int64_t b;

        if (got < 0) { rc = gbcli_fail("fft3", &e); goto done; }
        if (got < (ssize_t)ncopy) {
            rc = fail_msg("the input ended early");
            goto done;
        }
        for (b = 0; b < below; b++) {
            const gb_complex *src = islab + b;
            gb_complex       *dst = oslab + b;

            for (j = 0; j < nax; j++) {
                line[2*j]   = src[(int64_t)j * below].re;
                line[2*j+1] = src[(int64_t)j * below].im;
            }
            for (j = nax; j < nfft; j++) line[2*j] = line[2*j+1] = 0.0;

            if (inverse) {
                /* undo the centring: bin k of the transform sits at
                 * position (k + half) mod n of a shifted axis. */
                if (shift) {
                    for (k = 0; k < nfft; k++) {
                        int p = (k + half) % nfft;
                        work[2*k]   = line[2*p];
                        work[2*k+1] = line[2*p+1];
                    }
                    memcpy(line, work, (size_t)nfft * 2 * sizeof *line);
                }
                if (cfft_backward(plan, line, scale) != 0) {
                    rc = fail_msg("the transform failed (out of memory)");
                    goto done;
                }
            } else {
                if (cfft_forward(plan, line, scale) != 0) {
                    rc = fail_msg("the transform failed (out of memory)");
                    goto done;
                }
                if (shift) {
                    for (k = 0; k < nfft; k++) {
                        int p = (k + nfft - half) % nfft;
                        work[2*k]   = line[2*p];
                        work[2*k+1] = line[2*p+1];
                    }
                    memcpy(line, work, (size_t)nfft * 2 * sizeof *line);
                }
            }
            for (j = 0; j < nfft; j++) {
                dst[(int64_t)j * below].re = (float)line[2*j];
                dst[(int64_t)j * below].im = (float)line[2*j+1];
            }
        }
        if (gb_write_complex(out, oslab, (size_t)(below * nfft), &e) < 0) {
            rc = gbcli_fail("fft3", &e);
            goto done;
        }
    }
    goto done;

put_fail:
    rc = gbcli_fail("fft3", &e);

done:
    free(islab);
    free(oslab);
    free(line);
    free(work);
    if (plan) destroy_cfft_plan(plan);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("fft3", &e);
    gbcli_free(&a);
    return rc;
}
