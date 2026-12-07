/* the fft1 tool: the real-to-complex fourier transform along axis 1, and its inverse.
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
/* the fft1 tool: the real-to-complex fourier transform along axis 1, and its inverse.
 */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

/* the transform itself is third_party/pocketfft (bsd-3, see its
 * MANIFEST.toml); this file decides the axis, the scaling, the
 * padding, the packing of a half spectrum, and what the header says.
 * test_pocketfft.c pins the library's sign and packing, so the
 * conventions stated in tool.toml rest on a test, not a reading. */

#define KEY_N     "fft1_n"
#define KEY_O     "fft1_o1"
#define KEY_D     "fft1_d1"
#define KEY_LABEL "fft1_label1"
#define KEY_UNIT  "fft1_unit1"

enum { NORM_BACKWARD, NORM_ORTHO, NORM_FORWARD };

/* the next length at or above n with no prime factor beyond 11: the
 * ones pocketfft has a codelet for. -1 when no such length fits in an
 * int, which is any n past 2146636800 (issue #174). */
static int good_size(int n)
{
    for (;;) {
        int m = n;
        int p;
        static const int primes[] = { 2, 3, 5, 7, 11 };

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

/* the factor pocketfft multiplies in, per direction and convention. */
static double scale_of(int norm, int inverse, int nfft)
{
    switch (norm) {
    case NORM_ORTHO:   return 1.0 / sqrt((double)nfft);
    case NORM_FORWARD: return inverse ? 1.0 : 1.0 / (double)nfft;
    default:           return inverse ? 1.0 / (double)nfft : 1.0;
    }
}

/* fftpack's half-complex order, r0 r1 i1 r2 i2 ... (r_{n/2}), to and
 * from the n/2+1 complex bins a user expects. */
static void unpack_half(const double *hc, gb_complex *out, int nfft)
{
    int k, nc = nfft / 2 + 1;

    out[0].re = (float)hc[0];
    out[0].im = 0.0f;
    for (k = 1; k < nc; k++) {
        if (2 * k == nfft) {
            out[k].re = (float)hc[nfft - 1];
            out[k].im = 0.0f;
        } else {
            out[k].re = (float)hc[2 * k - 1];
            out[k].im = (float)hc[2 * k];
        }
    }
}

static void pack_half(const gb_complex *in, double *hc, int nfft)
{
    int k, nc = nfft / 2 + 1;

    hc[0] = in[0].re;
    for (k = 1; k < nc; k++) {
        if (2 * k == nfft) {
            hc[nfft - 1] = in[k].re;
        } else {
            hc[2 * k - 1] = in[k].re;
            hc[2 * k]     = in[k].im;
        }
    }
}

static int fail_msg(const char *msg)
{
    fprintf(stderr, "fft1: %s\n", msg);
    return 1;
}

/* one trace forward: nin samples spread to nfft with zeros, then the
 * half spectrum unpacked. hc is this thread's scratch. */
static int forward_trace(const float *src, gb_complex *dst, double *hc,
                         rfft_plan plan, int nin, int nfft, double scale)
{
    int k;

    for (k = 0; k < nin;  k++) hc[k] = src[k];
    for (k = nin; k < nfft; k++) hc[k] = 0.0;
    if (rfft_forward(plan, hc, scale) != 0) return -1;
    unpack_half(hc, dst, nfft);
    return 0;
}

/* one trace back: the half spectrum packed, then the real samples */
static int inverse_trace(const gb_complex *src, float *dst, double *hc,
                         rfft_plan plan, int nfft, double scale)
{
    int k;

    pack_half(src, hc, nfft);
    if (rfft_backward(plan, hc, scale) != 0) return -1;
    for (k = 0; k < nfft; k++) dst[k] = (float)hc[k];
    return 0;
}

int gb_tool_fft1(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    float      *fbuf  = NULL;
    gb_complex *cbuf  = NULL;
    double     *hc    = NULL;
    rfft_plan  *plan  = NULL;
    gb_axis     ax1, oax;
    gb_format   fmt;
    const char *norm_s, *s;
    char        unit_buf[128];
    int         inverse, norm, opt, nfft, nc, nin, nd, nthr = 1, t;
    int64_t     ntr, block, done;
    double      scale, dval;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("fft1"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("fft1", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("fft1"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("fft1 %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("fft1"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    inverse = gbcli_bool(&a, "inv", 0);
    opt     = gbcli_bool(&a, "opt", 0);
    norm_s  = gbcli_str(&a, "norm", "backward");
    norm    = parse_norm(norm_s);
    if (norm < 0) {
        fprintf(stderr, "fft1: norm=%s is not backward, ortho, or forward\n",
                norm_s);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("fft1", &e); goto done; }

    fmt = gb_format_get(in);
    if (inverse) {
        if (fmt != GB_NATIVE_COMPLEX) {
            rc = fail_msg("inv=y wants a complex half spectrum; this input "
                          "is not complex (a forward fft1 makes one)");
            goto done;
        }
    } else if (fmt != GB_NATIVE_FLOAT && fmt != GB_XDR_FLOAT &&
               fmt != GB_ASCII_FLOAT) {
        fprintf(stderr, "fft1: float data only; %s (inv=y takes a complex "
                "spectrum back)\n", gb_dd_advice(in));
        rc = 1;
        goto done;
    }

    nd  = gb_ndim(in);
    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    if (nd < 1 || nin < 1) {
        rc = fail_msg("the input has no axis 1 to transform");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1), so "
                      "the transformed axis cannot be derived; put d1= first");
        goto done;
    }

    if (!inverse) {
        nfft = gbcli_int(&a, "n1", nin);
        if (nfft < nin) {
            fprintf(stderr, "fft1: n1=%d is shorter than the input's %d: "
                    "fft1 pads, it never cuts; run window first\n", nfft, nin);
            rc = 1;
            goto done;
        }
        if (opt) {
            int good = good_size(nfft);

            if (good < 0) {
                fprintf(stderr, "fft1: opt=y finds no length at or above "
                        "%d with no prime factor beyond 11 that an int "
                        "holds\n", nfft);
                rc = 1;
                goto done;
            }
            nfft = good;
        }
        nc = nfft / 2 + 1;
    } else {
        int recorded = 0;

        nc = nin;
        /* past 2^30 bins both real lengths, 2 nc - 2 and 2 nc - 1, are
         * past INT_MAX, so no n1= can match (issue #174) */
        if (nc > INT_MAX / 2 + 1) {
            fprintf(stderr, "fft1: a half spectrum of %d bins has no real "
                    "length an int holds (%lld or %lld would)\n", nc,
                    2 * (long long)nc - 2, 2 * (long long)nc - 1);
            rc = 1;
            goto done;
        }
        if (gbcli_has(&a, "n1"))
            nfft = gbcli_int(&a, "n1", 0);
        else if (gb_get_int(in, KEY_N, &recorded))
            nfft = recorded;
        else
            nfft = 2 * (nc - 1);
        if (nfft < 1 || nfft / 2 + 1 != nc) {
            fprintf(stderr, "fft1: a real length of %d does not match a "
                    "half spectrum of %d bins (%d or %d would)\n",
                    nfft, nc, 2 * (nc - 1), 2 * (nc - 1) + 1);
            rc = 1;
            goto done;
        }
        if (opt)
            fprintf(stderr, "fft1: opt=y means nothing on the inverse; "
                    "ignored\n");
    }

    ntr = gb_size(in) / nin;
    if (ntr < 1) {
        rc = fail_msg("the input holds no traces");
        goto done;
    }

    /* a block of traces per read, bounded so the buffers stay small
     * and at least a few traces per thread, transformed in parallel
     * with a plan and a scratch row per thread. */
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    block = (int64_t)1 << 20;
    block = block / (nfft > nc ? nfft : nc);
    if (block < 4 * nthr) block = 4 * nthr;
    if (block > ntr)      block = ntr;

    fbuf = malloc((size_t)block * (size_t)nfft * sizeof *fbuf);
    cbuf = malloc((size_t)block * (size_t)nc   * sizeof *cbuf);
    hc   = malloc((size_t)nthr * (size_t)nfft * sizeof *hc);
    plan = calloc((size_t)nthr, sizeof *plan);
    if (fbuf == NULL || cbuf == NULL || hc == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (t = 0; t < nthr; t++) {
        plan[t] = make_rfft_plan((size_t)nfft);
        if (plan[t] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    scale = scale_of(norm, inverse, nfft);

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("fft1", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("fft1"), &a, 1, &e) != 0) {
        rc = gbcli_fail("fft1", &e);
        goto done;
    }

    oax = ax1;
    if (!inverse) {
        if (gb_copy_meta_except_format(in, out, &e) != 0 ||
            gb_format_set(out, GB_NATIVE_COMPLEX, &e) != 0) {
            rc = gbcli_fail("fft1", &e);
            goto done;
        }
        oax.n     = nc;
        oax.d     = gb_snap(1.0 / ((double)nfft * ax1.d));
        oax.o     = 0.0;
        oax.label = "Frequency";
        if (ax1.unit == NULL || ax1.unit[0] == '\0') {
            oax.unit = NULL;
        } else if (strcmp(ax1.unit, "s") == 0) {
            oax.unit = "Hz";
        } else {
            snprintf(unit_buf, sizeof unit_buf, "1/%s", ax1.unit);
            oax.unit = unit_buf;
        }
        if (gb_axis_set(out, 1, oax, &e) != 0 ||
            gb_put_int(out, KEY_N, nfft, &e) != 0 ||
            gb_put_float(out, KEY_O, ax1.o, &e) != 0 ||
            gb_put_float(out, KEY_D, ax1.d, &e) != 0 ||
            (ax1.label && gb_put_string(out, KEY_LABEL, ax1.label, &e) != 0) ||
            (ax1.unit  && gb_put_string(out, KEY_UNIT,  ax1.unit,  &e) != 0)) {
            rc = gbcli_fail("fft1", &e);
            goto done;
        }
    } else {
        if (gb_copy_meta_skip(in, out, "fft1_", &e) != 0 ||
            gb_format_set(out, GB_NATIVE_FLOAT, &e) != 0) {
            rc = gbcli_fail("fft1", &e);
            goto done;
        }
        /* the forward recorded the interval it replaced, so the round
         * trip gives back the typed value, not 1/(n * (1/(n d))) with
         * its last-digit noise; a spectrum from elsewhere is derived. */
        oax.n     = nfft;
        oax.d     = gb_get_float(in, KEY_D, &dval) && dval > 0.0
                  ? dval : gb_snap(1.0 / ((double)nfft * ax1.d));
        oax.o     = gb_get_float(in, KEY_O, &dval) ? dval : 0.0;
        oax.label = gb_get_string(in, KEY_LABEL, &s) ? s : "Time";
        if (gb_get_string(in, KEY_UNIT, &s))
            oax.unit = s;
        else if (ax1.unit && strcmp(ax1.unit, "Hz") == 0)
            oax.unit = "s";
        else
            oax.unit = NULL;
        if (gb_axis_set(out, 1, oax, &e) != 0) {
            rc = gbcli_fail("fft1", &e);
            goto done;
        }
    }

    for (done = 0; done < ntr; done += block) {
        int64_t nb  = ntr - done < block ? ntr - done : block;
        int     bad = 0;
        int64_t b;
        ssize_t got;

        if (!inverse) {
            /* the read lands each trace at a stride of nin; it is then
             * spread to nfft with zeros, back to front so nothing is
             * overwritten before it is read. */
            got = gb_read_floats(in, fbuf, (size_t)(nb * nin), &e);
            if (got < 0) { rc = gbcli_fail("fft1", &e); goto done; }
            if (got < (ssize_t)(nb * nin)) {
                rc = fail_msg("the input ended early");
                goto done;
            }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
            for (b = 0; b < nb; b++) {
                int th = 0;

#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                if (forward_trace(fbuf + b * nin, cbuf + b * nc,
                                  hc + (size_t)th * (size_t)nfft, plan[th],
                                  nin, nfft, scale) != 0)
                    bad = 1;
            }
            if (bad) {
                rc = fail_msg("the transform failed (out of memory)");
                goto done;
            }
            if (gb_write_complex(out, cbuf, (size_t)(nb * nc), &e) < 0) {
                rc = gbcli_fail("fft1", &e);
                goto done;
            }
        } else {
            got = gb_read_complex(in, cbuf, (size_t)(nb * nc), &e);
            if (got < 0) { rc = gbcli_fail("fft1", &e); goto done; }
            if (got < (ssize_t)(nb * nc)) {
                rc = fail_msg("the input ended early");
                goto done;
            }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
            for (b = 0; b < nb; b++) {
                int th = 0;

#ifdef _OPENMP
                th = omp_get_thread_num();
#endif
                if (inverse_trace(cbuf + b * nc, fbuf + b * nfft,
                                  hc + (size_t)th * (size_t)nfft, plan[th],
                                  nfft, scale) != 0)
                    bad = 1;
            }
            if (bad) {
                rc = fail_msg("the transform failed (out of memory)");
                goto done;
            }
            if (gb_write_floats(out, fbuf, (size_t)(nb * nfft), &e) < 0) {
                rc = gbcli_fail("fft1", &e);
                goto done;
            }
        }
    }

done:
    free(fbuf);
    free(cbuf);
    free(hc);
    if (plan) {
        for (t = 0; t < nthr; t++) if (plan[t]) destroy_rfft_plan(plan[t]);
        free(plan);
    }
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("fft1", &e);
    gbcli_free(&a);
    return rc;
}
