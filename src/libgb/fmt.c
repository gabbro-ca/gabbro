/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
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
 * keep the shortest token that parses back to the identical bit
 * pattern. minimizing the token rather than the precision matters:
 * 100 round-trips at precision 1, but as the five characters 1e+02,
 * where precision 3 gives the three characters an ordinary %g writer
 * would have emitted. ties go to the lower precision. */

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

int gb_fmt_double(char *buf, size_t cap, double v)
{
    char   cand[GB_NUM_MAX];
    int    best = -1;
    int    prec;

    if (cap == 0)     return -1;
    if (!isfinite(v)) return fmt_nonfinite(buf, cap, v);

    for (prec = 1; prec <= GB_SIG_MAX; prec++) {
        int    n = snprintf(cand, sizeof cand, "%.*g", prec, v);
        double back;

        if (n < 0 || (size_t)n >= sizeof cand) continue;
        if (best >= 0 && n >= best)            continue;
        back = strtod(cand, NULL);
        if (memcmp(&back, &v, sizeof v) != 0)  continue;
        if ((size_t)n >= cap)                  return -1;
        memcpy(buf, cand, (size_t)n + 1);
        best = n;
    }
    return best;
}

int gb_fmt_float(char *buf, size_t cap, float v)
{
    char cand[GB_NUM_MAX];
    int  best = -1;
    int  prec;

    if (cap == 0)     return -1;
    if (!isfinite(v)) return fmt_nonfinite(buf, cap, (double)v);

    for (prec = 1; prec <= 9; prec++) {
        int   n = snprintf(cand, sizeof cand, "%.*g", prec, (double)v);
        float back;

        if (n < 0 || (size_t)n >= sizeof cand) continue;
        if (best >= 0 && n >= best)            continue;
        back = strtof(cand, NULL);
        if (memcmp(&back, &v, sizeof v) != 0)  continue;
        if ((size_t)n >= cap)                  return -1;
        memcpy(buf, cand, (size_t)n + 1);
        best = n;
    }
    return best;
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

int gb_parse_int64(const char *s, int64_t *out)
{
    char     *end;
    long long v;

    if (s == NULL || *s == '\0') return 0;
    errno = 0;
    v     = strtoll(s, &end, 10);
    if (end == s || !tail_is_blank(end)) return 0;
    if (errno == ERANGE)                 return 0;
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
    *out = v;
    return 1;
}
