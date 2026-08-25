/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#ifndef GB_HDR_H
#define GB_HDR_H

#include <stdio.h>

#include "dict.h"
#include "gb/error.h"

/* the byte sequence that separates header text from an inline payload
 * in the same stream. absent when the payload lives in a sidecar. */
#define GB_SEP     "\x0c\x0c\x04"
#define GB_SEP_LEN 3

/* an accumulated header can be long, but not unboundedly so. the cap
 * exists so that reading a header off a pipe cannot buffer a whole
 * payload when the separator is missing. */
#define GB_HDR_MAX (1u << 20)

/* scan header text for key=value tokens and bind them into d. prose
 * that contains no token is ignored. later assignments win. */
int gb_hdr_parse(gb_dict *d, const char *text, size_t len, gb_error *err);

/* emit val as a quoted, escaped header token value. */
int gb_hdr_fput_quoted(FILE *fp, const char *val);

#endif /* GB_HDR_H */
