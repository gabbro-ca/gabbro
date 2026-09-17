/* the transp tool: Swap two axes of a hypercube.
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
#include "gbutil.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "transp: %s\n", msg);
    return 1;
}

/* the swap of axes a < b, seen from the memory: an element sits at
 * r + run * (ia + na * (im + mid * (ib + nb * io))) on the way in
 * and at r + run * (ib + nb * (im + mid * (ia + na * io))) on the
 * way out, with run the axes below a (contiguous, moved whole), mid
 * the axes between, and outer the axes above b. the output is
 * produced in order, one (io, ia) slice at a time, from a group of
 * k consecutive ia read for every (io, ib, im): k * run elements
 * per read, at a seek when the group is not the whole axis. with
 * k = na the reads are the input in sequence, no seek, and any
 * stream will do; a smaller k is the out-of-core path, sized from
 * mem=, and needs a seekable input. */
int gb_tool_transp(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *buf = NULL;
    unsigned char *slc = NULL;
    gb_axis        oax[GB_MAX_DIM + 1];
    int64_t        n[GB_MAX_DIM + 1];
    int            plane, pa, pb, nd, ax, ascii;
    size_t         esize;
    int64_t        run, na, mid, nb, outer, slice, budget, k;
    int64_t        io, ia, ib, im, a0;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("transp"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("transp", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("transp"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("transp %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("transp"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    plane = gbcli_int(&a, "plane", 12);
    pa    = plane / 10;
    pb    = plane % 10;
    if (pa < 1 || pa > GB_MAX_DIM || pb < 1 || pb > GB_MAX_DIM ||
        pa == pb || plane > 99) {
        fprintf(stderr, "transp: plane=%d is not two distinct axes\n",
                plane);
        gbcli_free(&a);
        return 1;
    }
    if (pa > pb) { ax = pa; pa = pb; pb = ax; }
    budget = gbcli_mem_budget(&a, "transp");
    if (budget < 0) { gbcli_free(&a); return 1; }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("transp", &e); goto done; }

    nd = gb_ndim(in);
    if (pb > nd) nd = pb;

    for (ax = 1; ax <= nd; ax++) {
        if (ax <= gb_ndim(in)) {
            oax[ax] = gb_axis_get(in, ax);
        } else {
            oax[ax].n     = 1;
            oax[ax].d     = 1.0;
            oax[ax].o     = 0.0;
            oax[ax].label = NULL;
            oax[ax].unit  = NULL;
        }
        n[ax] = oax[ax].n;
    }

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    if (gb_size(in) <= 0 || esize == 0) {
        rc = fail_msg("the input holds nothing to move");
        goto done;
    }

    run = mid = outer = 1;
    for (ax = 1;      ax < pa;  ax++) run   *= n[ax];
    for (ax = pa + 1; ax < pb;  ax++) mid   *= n[ax];
    for (ax = pb + 1; ax <= nd; ax++) outer *= n[ax];
    na    = n[pa];
    nb    = n[pb];
    slice = run * mid * nb;

    /* the group: as many ia as the budget holds beside one output
     * slice, at least one, at most the axis. */
    k = budget / (int64_t)((uint64_t)slice * esize) - 1;
    if (k < 1)  k = 1;
    if (k > na) k = na;
    if (k < na) {
        if (ascii) {
            rc = fail_msg("the ascii input does not fit mem= and cannot "
                          "be read out of order; dd it to native first");
            goto done;
        }
        if (gb_binary_bytes(in) < 0) {
            rc = fail_msg("the input does not fit mem= and a pipe cannot "
                          "be read out of order; name a file");
            goto done;
        }
    }
    buf = malloc((size_t)(k * slice) * esize);
    slc = malloc((size_t)slice * esize);
    if (buf == NULL || slc == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    {
        gb_axis tax = oax[pa];

        oax[pa] = oax[pb];
        oax[pb] = tax;
    }
    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("transp", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("transp"), &a, 1, &e) != 0) {
        rc = gbcli_fail("transp", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("transp", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++)
        if (gb_axis_set(out, ax, oax[ax], &e) != 0) {
            rc = gbcli_fail("transp", &e);
            goto done;
        }

    for (io = 0; io < outer; io++) {
        for (a0 = 0; a0 < na; a0 += k) {
            const int64_t kk = na - a0 < k ? na - a0 : k;

            /* the group in: k * run elements for every (ib, im),
             * laid out ((ib * mid + im) * kk + ia - a0) * run. */
            for (ib = 0; ib < nb; ib++) {
                for (im = 0; im < mid; im++) {
                    const int64_t cnt = kk * run;
                    unsigned char *dst = buf +
                        (size_t)((ib * mid + im) * cnt) * esize;

                    if (k < na) {
                        const int64_t at = run * (a0 + na *
                            (im + mid * (ib + nb * io)));

                        if (gb_seek(in, at, GB_SEEK_SET, &e) != 0) {
                            rc = gbcli_fail("transp", &e);
                            goto done;
                        }
                    }
                    if (ascii)
                        got = gb_read_floats(in, (float *)(void *)dst,
                                             (size_t)cnt, &e);
                    else
                        got = gb_read_raw(in, dst, (size_t)cnt * esize, &e);
                    if (got < 0) { rc = gbcli_fail("transp", &e); goto done; }
                    if ((ascii && got < (ssize_t)cnt) ||
                        (!ascii && (size_t)got < (size_t)cnt * esize)) {
                        rc = fail_msg("the input ended early");
                        goto done;
                    }
                }
            }

            /* the slices out, in order: for each ia of the group the
             * runs over (im, ib), ib fastest. */
            for (ia = a0; ia < a0 + kk; ia++) {
                for (im = 0; im < mid; im++) {
                    for (ib = 0; ib < nb; ib++) {
                        const unsigned char *src = buf +
                            (size_t)(((ib * mid + im) * kk + ia - a0) * run)
                            * esize;

                        memcpy(slc + (size_t)((im * nb + ib) * run) * esize,
                               src, (size_t)run * esize);
                    }
                }
                if (ascii)
                    got = gb_write_floats(out, (const float *)(const void *)slc,
                                          (size_t)slice, &e);
                else
                    got = gb_write_raw(out, slc, (size_t)slice * esize, &e);
                if (got < 0) { rc = gbcli_fail("transp", &e); goto done; }
            }
        }
    }

done:
    free(buf);
    free(slc);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("transp", &e);
    gbcli_free(&a);
    return rc;
}
