/* number formatting and parsing: positional round-trip tokens, strict integers.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Decision:   docs/adr/0006-rsf-output-compatibility.md (shortest
 *             round-trip decimals, not six-significant-digit %g).
 */
#ifndef GB_FMT_H
#define GB_FMT_H

#include <stddef.h>
#include <stdint.h>

/* tokens are positional, never exponent form (ADR 0006, amended
 * 2026-09-03), so the longest is the smallest denormal double: "0."
 * and 323 zeros before its 17 significant digits, 343 characters
 * with the sign, plus the terminator. */
#define GB_NUM_MAX 352

/* write the decimal token with the fewest significant digits that
 * reads back as exactly v, laid out positionally: 0.00001, never
 * 1e-05. returns the token length, or -1 if cap was too small. */
int gb_fmt_double(char *buf, size_t cap, double v);

/* the same for a float: fewest digits that round-trip it, positional. */
int gb_fmt_float(char *buf, size_t cap, float v);

/* a computed axis value with its arithmetic noise removed: the
 * nearest double to v's 15-significant-digit decimal, so that
 * 0.2 - 20*0.004 is 0.12 and not 0.12000000000000001, while a value
 * with 15 real digits keeps every one. for values a tool derives
 * (an origin after pad or window), never for values a user typed. */
double gb_snap(double v);

/* a derived axis value that is a sum, a + b: gb_snap of the sum, but
 * never finer than the power of ten at or above 3 DBL_EPSILON
 * (6.7e-16) of the larger operand, twice what the operands as doubles
 * can differ from the decimals they name. gb_snap keeps 15 digits of
 * its argument, so it keeps every digit of a residue that
 * cancellation leaves: 0.3 - 3 * 0.1 as -5.6e-17 where 0 is meant,
 * -2 + 201 * 0.01 as 0.0100000000000002 where 0.01 is, and -2 +
 * 200 * 0.01 as 4.2e-17 where a compiler fuses the product and the
 * sum. a cancellation to zero is +0. */
double gb_snap_sum(double a, double b);

/* strict full-token parsers: the whole string, less surrounding
 * whitespace, must be consumed. return 1 on success, 0 on failure. */
int gb_parse_int   (const char *s, int     *out);
int gb_parse_int64 (const char *s, int64_t *out);
int gb_parse_double(const char *s, double  *out);
int gb_parse_float (const char *s, float   *out);

#endif /* GB_FMT_H */
