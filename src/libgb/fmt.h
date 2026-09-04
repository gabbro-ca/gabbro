/* number formatting and parsing: positional round-trip tokens, strict integers.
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

/* strict full-token parsers: the whole string, less surrounding
 * whitespace, must be consumed. return 1 on success, 0 on failure. */
int gb_parse_int   (const char *s, int     *out);
int gb_parse_int64 (const char *s, int64_t *out);
int gb_parse_double(const char *s, double  *out);
int gb_parse_float (const char *s, float   *out);

#endif /* GB_FMT_H */
