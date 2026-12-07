/* the real samples a computing tool takes: float32 or float64.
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
#ifndef GBREAL_H
#define GBREAL_H

#include "gb/file.h"

/* the two sample types a converted tool reads (issue #195, the order in
 * docs/adr/0032-zarr-v3-chunkstore.md): float32 is native_float,
 * xdr_float and ascii_float; float64 is native_double. a tool writes
 * the type it read, so double in is double out and float in is float
 * out. */
enum { GB_REAL_NONE = 0, GB_REAL_FLOAT = 1, GB_REAL_DOUBLE = 2 };

/* which of the two f holds, or GB_REAL_NONE for any other format. */
int gb_real_kind(const gb_file *f);

/* the types such a tool takes, as its refusal of any other names
 * them: the takes argument of gb_refuse_type (gbutil.h), which ends
 * the line by the type the file holds (issue #260). */
#define GB_REAL_TAKES "float or double data only"

/* n samples of a float or double file as doubles. a float32 sample
 * widens exactly, so a tool that already widened each sample to
 * compute in double reads the same values it read before. a short
 * count at the end is returned, as gb_read_floats returns it. */
ssize_t gb_read_reals(gb_file *f, double *buf, size_t n, gb_error *err);

/* n doubles to a float or double file. a float file takes each one
 * narrowed by a cast, the narrowing the float tools have always
 * written; a double file takes them as they are. */
ssize_t gb_write_reals(gb_file *f, const double *buf, size_t n,
                       gb_error *err);

#endif /* GBREAL_H */
