/* the real samples a computing tool takes: float32 read and written through doubles, float64 as it is.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stddef.h>

#include "gbreal.h"

#define STAGE 4096      /* float32 samples staged at a time */

int gb_real_kind(const gb_file *f)
{
    switch (gb_format_get(f)) {
    case GB_NATIVE_FLOAT:
    case GB_XDR_FLOAT:
    case GB_ASCII_FLOAT:   return GB_REAL_FLOAT;
    case GB_NATIVE_DOUBLE: return GB_REAL_DOUBLE;
    default:               return GB_REAL_NONE;
    }
}

ssize_t gb_read_reals(gb_file *f, double *buf, size_t n, gb_error *err)
{
    float  tmp[STAGE];
    size_t done = 0;

    if (gb_format_get(f) == GB_NATIVE_DOUBLE)
        return gb_read_doubles(f, buf, n, err);
    while (done < n) {
        size_t  want = n - done < STAGE ? n - done : STAGE;
        ssize_t got  = gb_read_floats(f, tmp, want, err);
        size_t  k;

        if (got < 0) return -1;
        for (k = 0; k < (size_t)got; k++) buf[done + k] = (double)tmp[k];
        done += (size_t)got;
        if ((size_t)got < want) break;
    }
    return (ssize_t)done;
}

ssize_t gb_write_reals(gb_file *f, const double *buf, size_t n,
                       gb_error *err)
{
    float  tmp[STAGE];
    size_t done = 0;

    if (gb_format_get(f) == GB_NATIVE_DOUBLE)
        return gb_write_doubles(f, buf, n, err);
    while (done < n) {
        size_t want = n - done < STAGE ? n - done : STAGE;
        size_t k;

        for (k = 0; k < want; k++) tmp[k] = (float)buf[done + k];
        if (gb_write_floats(f, tmp, want, err) < 0) return -1;
        done += want;
    }
    return (ssize_t)done;
}
