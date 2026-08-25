/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 * Decision:   docs/adr/0006-rsf-output-compatibility.md
 */
#include <math.h>
#include <stdlib.h>

#include "fmt.h"
#include "gbtest.h"

static void check_token(double v, const char *want)
{
    char buf[GB_NUM_MAX];

    gb_fmt_double(buf, sizeof buf, v);
    CHECK_STR(buf, want);
}

static void check_roundtrip(double v)
{
    char   buf[GB_NUM_MAX];
    double back = 0.0;

    gb_fmt_double(buf, sizeof buf, v);
    CHECK_INT(gb_parse_double(buf, &back), 1);
    CHECK_DBL(back, v);
}

int main(void)
{
    double  dv;
    float   fv;
    int     iv;
    int64_t lv;
    char    buf[GB_NUM_MAX];
    int     i;

    /* ordinary values land on the same text a %g writer emits, which is
     * the point of ADR 0006: we diverge only where six digits would
     * have lost information. */
    check_token(1.0,     "1");
    check_token(0.5,     "0.5");
    check_token(0.004,   "0.004");
    check_token(0.0001,  "0.0001");
    check_token(1e-05,   "1e-05");
    check_token(0.0,     "0");
    check_token(-0.0,    "-0");
    check_token(1e20,    "1e+20");
    check_token(-2.5,    "-2.5");

    /* these round-trip at precision 1 as 1e+02 and 2.5e+01, which is
     * both longer and unlike what a %g writer emits. the formatter
     * minimizes the token, not the precision. */
    check_token(100.0,   "100");
    check_token(25.0,    "25");
    check_token(1000.0,  "1000");
    check_token(-100.0,  "-100");
    check_token(123456.0, "123456");

    /* and here is the divergence: six significant digits would have
     * written 3.14159 and 0.00412346. */
    check_token(3.14159265358979,   "3.14159265358979");
    check_token(0.0041234567891234, "0.0041234567891234");

    check_roundtrip(1.0 / 3.0);
    check_roundtrip(2.0 / 3.0);
    check_roundtrip(1.7976931348623157e308);
    check_roundtrip(5e-324);
    check_roundtrip(-0.0);
    check_roundtrip(123456789.123456789);

    for (i = -300; i <= 300; i += 7) {
        check_roundtrip(ldexp(1.0, i));
        check_roundtrip(-ldexp(1.4142135623730951, i));
    }

    /* non-finite values are written and read back rather than rejected,
     * so that the read(write(x)) == x property holds for every double. */
    gb_fmt_double(buf, sizeof buf, INFINITY);
    CHECK_STR(buf, "inf");
    CHECK_INT(gb_parse_double(buf, &dv), 1);
    CHECK(isinf(dv) && dv > 0);

    gb_fmt_double(buf, sizeof buf, -INFINITY);
    CHECK_STR(buf, "-inf");
    CHECK_INT(gb_parse_double(buf, &dv), 1);
    CHECK(isinf(dv) && dv < 0);

    gb_fmt_double(buf, sizeof buf, NAN);
    CHECK_STR(buf, "nan");
    CHECK_INT(gb_parse_double(buf, &dv), 1);
    CHECK(isnan(dv));

    /* float formatting needs at most nine significant digits. */
    for (i = 0; i < 500; i++) {
        float  v;
        float  back = 0.0f;
        double scale = ldexp(1.0, (i % 60) - 30);

        v = (float)((double)(i * 7919 % 1000 - 500) * 0.001 * scale);
        gb_fmt_float(buf, sizeof buf, v);
        CHECK_INT(gb_parse_float(buf, &back), 1);
        CHECK(memcmp(&back, &v, sizeof v) == 0);
    }

    /* strict parsing: a token must be consumed whole. */
    CHECK_INT(gb_parse_int("42", &iv), 1);
    CHECK_INT(iv, 42);
    CHECK_INT(gb_parse_int("  -7  ", &iv), 1);
    CHECK_INT(iv, -7);
    CHECK_INT(gb_parse_int("42abc", &iv), 0);
    CHECK_INT(gb_parse_int("", &iv), 0);
    CHECK_INT(gb_parse_int("abc", &iv), 0);
    CHECK_INT(gb_parse_int("99999999999999999999", &iv), 0);
    CHECK_INT(gb_parse_int("3000000000", &iv), 0);

    CHECK_INT(gb_parse_int64("3000000000", &lv), 1);
    CHECK_INT(lv, 3000000000LL);

    CHECK_INT(gb_parse_double("0.004", &dv), 1);
    CHECK_DBL(dv, 0.004);
    CHECK_INT(gb_parse_double("1.5x", &dv), 0);
    CHECK_INT(gb_parse_double("", &dv), 0);

    CHECK_INT(gb_parse_float("2.5", &fv), 1);
    CHECK(fv == 2.5f);

    GBT_REPORT("test_fmt");
}
