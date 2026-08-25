/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 * Decision:   docs/adr/0006-rsf-output-compatibility.md (shortest
 *             round-trip decimals, not six-significant-digit %g).
 */
#ifndef GB_FMT_H
#define GB_FMT_H

#include <stddef.h>
#include <stdint.h>

/* longest token gb_fmt_double can emit is a 17-significant-digit
 * %g form plus sign, point, and exponent. 32 is comfortable. */
#define GB_NUM_MAX 32

/* write the shortest decimal token that reads back as exactly v.
 * returns the token length, or -1 if cap was too small. */
int gb_fmt_double(char *buf, size_t cap, double v);

/* write v as a decimal token, shortest form that round-trips a float. */
int gb_fmt_float(char *buf, size_t cap, float v);

/* strict full-token parsers: the whole string, less surrounding
 * whitespace, must be consumed. return 1 on success, 0 on failure. */
int gb_parse_int   (const char *s, int     *out);
int gb_parse_int64 (const char *s, int64_t *out);
int gb_parse_double(const char *s, double  *out);
int gb_parse_float (const char *s, float   *out);

#endif /* GB_FMT_H */
