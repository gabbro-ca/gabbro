/* checks for number formatting and parsing.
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
 * Decision:   docs/adr/0006-rsf-output-compatibility.md
 */
#include <math.h>
#include <stdlib.h>
#include <string.h>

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

    CHECK(gb_fmt_double(buf, sizeof buf, v) > 0);
    CHECK(strchr(buf, 'e') == NULL);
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
    check_token(0.0,     "0");
    check_token(-0.0,    "-0");
    check_token(-2.5,    "-2.5");

    /* and never an exponent (ADR 0006, amended 2026-09-03): a %g
     * writer emits 1e-05 and 1e+20 here, and a reader who sees the
     * exponent form has lost the digits that mattered. */
    check_token(1e-05,   "0.00001");
    check_token(1e-07,   "0.0000001");
    check_token(1.5e-05, "0.000015");
    check_token(1e20,    "100000000000000000000");
    check_token(1.5e20,  "150000000000000000000");
    check_token(512345.67, "512345.67");
    check_token(4712345.678, "4712345.678");

    /* above 2^53 the shortest digits that round-trip are laid out
     * positionally, the rest zeros: what python's repr says, and not
     * the exact binary expansion (99999999999999991611392 for 1e23)
     * whose trailing digits mean nothing. */
    check_token(1e23, "100000000000000000000000");
    check_token(9007199254740993.0, "9007199254740992");
    check_token(1.2345678901234568e29, "123456789012345680000000000000");
    check_token(12345678901234567.0, "12345678901234568");
    check_token(1e16, "10000000000000000");
    check_token(-1e23, "-100000000000000000000000");
    {
        char want[GB_NUM_MAX];

        memset(want, '0', sizeof want);
        want[0]   = '1';
        want[1]   = '5';
        want[301] = '\0';               /* 15 then 299 zeros: 1.5e300 */
        check_token(1.5e300, want);
    }
    check_roundtrip(1e23);
    check_roundtrip(1.7976931348623157e308);

    /* round-tripping at precision 1 lays 100 out as 100, not 1e+02. */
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
        CHECK(gb_fmt_float(buf, sizeof buf, v) > 0);
        CHECK(strchr(buf, 'e') == NULL);
        CHECK_INT(gb_parse_float(buf, &back), 1);
        CHECK(memcmp(&back, &v, sizeof v) == 0);
    }

    /* a derived axis value loses its arithmetic noise and nothing
     * else: one ulp of drift goes, fifteen real digits stay. */
    CHECK_DBL(gb_snap(0.2 - 20 * 0.004), 0.12);
    CHECK_DBL(gb_snap(0.1 + 0.2), 0.3);
    CHECK_DBL(gb_snap(512345.67), 512345.67);
    CHECK_DBL(gb_snap(4712345.678901), 4712345.678901);
    CHECK_DBL(gb_snap(-0.0), -0.0);
    CHECK(isinf(gb_snap(INFINITY)));
    CHECK(isnan(gb_snap(NAN)));
    gb_fmt_double(buf, sizeof buf, gb_snap(0.2 - 20 * 0.004));
    CHECK_STR(buf, "0.12");

    /* a derived sum that cancels keeps the digits of its operands and
     * not the residue below them (issue #268): zero is zero, and a
     * sum a decade or more down is clean too. a sum that does not
     * cancel is gb_snap's, and a small sum of small operands keeps
     * its digits. */
    CHECK_DBL(gb_snap_sum(-2.0, 200.0 * 0.01), 0.0);
    CHECK_DBL(gb_snap_sum(-0.8, 200.0 * 0.004), 0.0);
    CHECK_DBL(gb_snap_sum(0.3, -3.0 * 0.1), 0.0);
    CHECK_DBL(gb_snap_sum(-0.3, 3.0 * 0.1), 0.0);
    CHECK(!signbit(gb_snap_sum(0.3, -3.0 * 0.1)));
    CHECK_DBL(gb_snap_sum(0.2, -20 * 0.004), 0.12);
    CHECK_DBL(gb_snap_sum(-2.0, 201.0 * 0.01), 0.01);
    CHECK_DBL(gb_snap_sum(-0.8, 201.0 * 0.004), 0.004);
    CHECK_DBL(gb_snap_sum(-0.8, 205.0 * 0.004), 0.02);
    CHECK_DBL(gb_snap_sum(1e-20, 2e-20), 3e-20);
    CHECK_DBL(gb_snap_sum(-1e6, 1e6 + 1e-6), 1e-6);
    CHECK_DBL(gb_snap_sum(-2e6, 2e6 + 1.5e-6), 1.5e-6);
    CHECK_DBL(gb_snap_sum(-1e6, 1e6 + 1e-6 + 1e-9), 1.001e-6);
    CHECK_DBL(gb_snap_sum(0.1, -0.009999999776482582), 0.0900000002235174);
    CHECK_DBL(gb_snap_sum(1000.5, -200.0 * 0.009999999776482582), 998.500000044703);
    CHECK_DBL(gb_snap_sum(0.6, 0.7), gb_snap(0.6 + 0.7));
    CHECK_DBL(gb_snap_sum(5.0, 6.0), 11.0);
    CHECK_DBL(gb_snap_sum(0.0, 0.0), 0.0);
    CHECK_DBL(gb_snap_sum(0.0, 0.30000000000000004), gb_snap(0.30000000000000004));
    CHECK(isinf(gb_snap_sum(INFINITY, 1.0)));
    CHECK(isnan(gb_snap_sum(INFINITY, -INFINITY)));

    /* strict parsing: a token must be consumed whole. */
    CHECK_INT(gb_parse_int("42", &iv), 1);
    CHECK_INT(iv, 42);
    CHECK_INT(gb_parse_int("-7", &iv), 1);
    CHECK_INT(iv, -7);
    /* digits and an optional minus, nothing else: +5 and a padded
     * token are refused, since a header never carries either and a
     * parameter that needs either was typed by mistake. */
    CHECK_INT(gb_parse_int("  -7  ", &iv), 0);
    CHECK_INT(gb_parse_int("+5", &iv), 0);
    CHECK_INT(gb_parse_int(" 5", &iv), 0);
    CHECK_INT(gb_parse_int("5 ", &iv), 0);
    CHECK_INT(gb_parse_int("-", &iv), 0);
    CHECK_INT(gb_parse_int("42abc", &iv), 0);
    CHECK_INT(gb_parse_int("", &iv), 0);
    CHECK_INT(gb_parse_int("abc", &iv), 0);
    CHECK_INT(gb_parse_int("99999999999999999999", &iv), 0);
    CHECK_INT(gb_parse_int("3000000000", &iv), 0);
    /* an integer is digits: 1e2 and 100.0 are floats spelled as
     * floats, and a key that asks for an int does not take them. */
    CHECK_INT(gb_parse_int("1e2", &iv), 0);
    CHECK_INT(gb_parse_int("100.0", &iv), 0);
    CHECK_INT(gb_parse_int64("1e2", &lv), 0);

    CHECK_INT(gb_parse_int64("3000000000", &lv), 1);
    CHECK_INT(lv, 3000000000LL);

    CHECK_INT(gb_parse_double("0.004", &dv), 1);
    CHECK_DBL(dv, 0.004);
    /* reading is lenient where writing is not: a float parameter or
     * a header written by the reference may say 1e-3, and a float
     * key takes an integer literal as that value. */
    CHECK_INT(gb_parse_double("1e-3", &dv), 1);
    CHECK_DBL(dv, 0.001);
    CHECK_INT(gb_parse_double("10", &dv), 1);
    CHECK_DBL(dv, 10.0);
    CHECK_INT(gb_parse_double("1.5x", &dv), 0);
    CHECK_INT(gb_parse_double("", &dv), 0);

    CHECK_INT(gb_parse_float("2.5", &fv), 1);
    CHECK(fv == 2.5f);

    /* a magnitude past the type is refused rather than read as inf
     * (the 2026-10-10 review, L4); an underflow is kept as the
     * nearest value, a denormal or zero. */
    CHECK_INT(gb_parse_double("1e999", &dv), 0);
    CHECK_INT(gb_parse_double("-1e999", &dv), 0);
    CHECK_INT(gb_parse_float("1e39", &fv), 0);
    CHECK_INT(gb_parse_double("1e-400", &dv), 1);
    CHECK_DBL(dv, 0.0);
    CHECK_INT(gb_parse_float("1e-50", &fv), 1);
    CHECK(fv == 0.0f);

    GBT_REPORT("test_fmt");
}
