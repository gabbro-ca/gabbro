/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#ifndef GBUTIL_H
#define GBUTIL_H

#include "gb/file.h"

/* copy the shape, the format, and every free key from one handle to
 * another. the keys that describe where the payload lives are left
 * alone, because the destination owns its own answer to that. */
int gb_copy_meta(const gb_file *in, gb_file *out, gb_error *err);

/* copy the shape and the free keys but not the format, for a tool that
 * is deliberately changing the element type. */
int gb_copy_meta_except_format(const gb_file *in, gb_file *out, gb_error *err);

/* turn a linear element index into 1-based per-axis indices. */
void gb_unravel(const gb_file *f, int64_t pos, int *idx, int nd);

#endif /* GBUTIL_H */
