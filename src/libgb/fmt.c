/* number formatting and parsing: positional round-trip tokens, strict integers.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated October 2026.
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
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fmt.h"

/* ADR 0006 requires that read(write(x)) == x for every header value,
 * which rules out a fixed six-significant-digit %g. c99 has no
 * shortest-round-trip printf, so we try every precision in 1..17 and
 * keep the first that parses back to the identical bit pattern. the
 * token is then laid out positionally, never in exponent form: the
 * amendment of 2026-09-03 to ADR 0006 says we read 1e-05 from
 * anyone but writes 0.00001, because a reader who sees an exponent
 * has already lost the digits that mattered. the first round-tripping
 * precision carries no trailing zero (dropping one would have
 * round-tripped one precision earlier), so the positional token is
 * exactly those digits and nothing more. */

#define GB_SIG_MAX 17

static int fmt_nonfinite(char *buf, size_t cap, double v)
{
    const char *s;
    size_t      n;

    if (isnan(v))    s = "nan";
    else if (v > 0)  s = "inf";
    else             s = "-inf";

    n = strlen(s);
    if (n + 1 > cap) return -1;
    memcpy(buf, s, n + 1);
    return (int)n;
}

/* v laid out positionally with prec significant digits: the digits
 * and the decimal exponent come from %e, and the token is those
 * digits placed about the point, padded with zeros on whichever side
 * the exponent asks. a value at or above 10^prec is therefore its
 * prec digits and zeros (1e23 is 1 and twenty-three zeros), never the
 * exact binary expansion %f would print, which carries digits that
 * mean nothing and that no other writer emits. */
static int fmt_positional(char *buf, size_t cap, double v, int prec)
{
    char   e[GB_NUM_MAX];
    char   dig[GB_SIG_MAX + 1];
    char  *p;
    size_t len = 0;
    int    n, ex, nd, i;

    n = snprintf(e, sizeof e, "%.*e", prec - 1, v);
    if (n < 0 || (size_t)n >= sizeof e) return -1;
    p = strchr(e, 'e');
    if (p == NULL) return -1;
    ex = atoi(p + 1);

    /* the significant digits, sign and point stripped */
    nd = 0;
    for (p = e; *p != 'e'; p++) {
        if (*p >= '0' && *p <= '9' && nd < GB_SIG_MAX) dig[nd++] = *p;
    }
    dig[nd] = '\0';

#define PUT(c) do { if (len + 1 >= cap) return -1; buf[len++] = (c); } while (0)
    if (v < 0 || (v == 0 && signbit(v))) PUT('-');
    if (ex < 0) {
        PUT('0');
        PUT('.');
        for (i = 1; i < -ex; i++) PUT('0');
        for (i = 0; i < nd; i++) PUT(dig[i]);
    } else {
        for (i = 0; i <= ex; i++) PUT(i < nd ? dig[i] : '0');
        if (nd > ex + 1) {
            PUT('.');
            for (i = ex + 1; i < nd; i++) PUT(dig[i]);
        }
    }
#undef PUT
    buf[len] = '\0';
    return (int)len;
}

int gb_fmt_double(char *buf, size_t cap, double v)
{
    char cand[GB_NUM_MAX];
    int  prec;

    if (cap == 0)     return -1;
    if (!isfinite(v)) return fmt_nonfinite(buf, cap, v);

    for (prec = 1; prec <= GB_SIG_MAX; prec++) {
        int    n = fmt_positional(cand, sizeof cand, v, prec);
        double back;

        if (n < 0) continue;
        back = strtod(cand, NULL);
        if (memcmp(&back, &v, sizeof v) != 0) continue;
        if ((size_t)n >= cap)                 return -1;
        memcpy(buf, cand, (size_t)n + 1);
        return n;
    }
    return -1;
}

int gb_fmt_float(char *buf, size_t cap, float v)
{
    char cand[GB_NUM_MAX];
    int  prec;

    if (cap == 0)     return -1;
    if (!isfinite(v)) return fmt_nonfinite(buf, cap, (double)v);

    for (prec = 1; prec <= 9; prec++) {
        int   n = fmt_positional(cand, sizeof cand, (double)v, prec);
        float back;

        if (n < 0) continue;
        back = strtof(cand, NULL);
        if (memcmp(&back, &v, sizeof v) != 0) continue;
        if ((size_t)n >= cap)                 return -1;
        memcpy(buf, cand, (size_t)n + 1);
        return n;
    }
    return -1;
}

double gb_snap(double v)
{
    char buf[GB_NUM_MAX];

    if (!isfinite(v)) return v;
    if (snprintf(buf, sizeof buf, "%.15g", v) < 0) return v;
    return strtod(buf, NULL);
}

/* a token is only accepted when the conversion consumes all of it,
 * so that "10abc" and "" are rejected rather than silently read as 10
 * and 0. trailing whitespace is tolerated. */
static int tail_is_blank(const char *end)
{
    while (*end != '\0') {
        if (!isspace((unsigned char)*end)) return 0;
        end++;
    }
    return 1;
}

/* an int is digits, with an optional leading minus and nothing else:
 * no sign of its own for a positive value, no whitespace on either
 * side, since a token that needs either was typed by mistake and a
 * header never carries one. */
int gb_parse_int64(const char *s, int64_t *out)
{
    const char *p;
    char       *end;
    long long   v;

    if (s == NULL || *s == '\0') return 0;
    p = s + (s[0] == '-' ? 1 : 0);
    if (*p == '\0') return 0;
    for (; *p != '\0'; p++) {
        if (*p < '0' || *p > '9') return 0;
    }
    errno = 0;
    v     = strtoll(s, &end, 10);
    if (end == s || *end != '\0') return 0;
    if (errno == ERANGE)          return 0;
    *out = (int64_t)v;
    return 1;
}

int gb_parse_int(const char *s, int *out)
{
    int64_t v;

    if (!gb_parse_int64(s, &v))       return 0;
    if (v < INT_MIN || v > INT_MAX)   return 0;
    *out = (int)v;
    return 1;
}

int gb_parse_double(const char *s, double *out)
{
    char   *end;
    double  v;

    if (s == NULL || *s == '\0') return 0;
    errno = 0;
    v     = strtod(s, &end);
    if (end == s || !tail_is_blank(end)) return 0;
    /* a magnitude past the type is refused (1e999), where it would
     * otherwise read as inf and be written as such; an underflow
     * lands on a denormal or zero, the nearest value, and is kept. */
    if (errno == ERANGE && isinf(v))    return 0;
    *out = v;
    return 1;
}

int gb_parse_float(const char *s, float *out)
{
    char  *end;
    float  v;

    if (s == NULL || *s == '\0') return 0;
    errno = 0;
    v     = strtof(s, &end);
    if (end == s || !tail_is_blank(end)) return 0;
    if (errno == ERANGE && isinf(v))    return 0;
    *out = v;
    return 1;
}
