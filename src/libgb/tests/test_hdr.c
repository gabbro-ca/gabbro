/* checks for the header text grammar.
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
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <string.h>

#include "gbtest.h"
#include "hdr.h"

static gb_dict  d;
static gb_error e;

static void parse(const char *text)
{
    gb_dict_free(&d);
    gb_dict_init(&d);
    CHECK_INT(gb_hdr_parse(&d, text, strlen(text), &e), 0);
}

int main(void)
{
    char  buf[256];

    gb_error_clear(&e);
    gb_dict_init(&d);

    parse("n1=100 n2=20\nesize=4\n");
    CHECK_STR(gb_dict_get(&d, "n1"), "100");
    CHECK_STR(gb_dict_get(&d, "n2"), "20");
    CHECK_STR(gb_dict_get(&d, "esize"), "4");
    CHECK_INT(gb_dict_count(&d), 3);

    /* prose between tokens is skipped, not rejected. */
    parse("this file was made by a tool on a tuesday\n"
          "\tn1=64\n"
          "some more prose here\n"
          "\tdata_format=\"native_float\"\n");
    CHECK_STR(gb_dict_get(&d, "n1"), "64");
    CHECK_STR(gb_dict_get(&d, "data_format"), "native_float");
    CHECK_INT(gb_dict_count(&d), 2);

    /* a header is a provenance log: the last binding is the effective
     * one, which is how a pipeline of tools rewrites the shape. */
    parse("n1=100 n1=50\nn1=25\n");
    CHECK_STR(gb_dict_get(&d, "n1"), "25");
    CHECK_INT(gb_dict_count(&d), 1);

    parse("label1='Offset' unit1=\"m\"\n");
    CHECK_STR(gb_dict_get(&d, "label1"), "Offset");
    CHECK_STR(gb_dict_get(&d, "unit1"), "m");
    CHECK_INT(gb_dict_quoted(&d, "label1"), 1);
    CHECK_INT(gb_dict_quoted(&d, "unit1"), 1);

    /* quoted values hold whitespace; bare ones stop at it. */
    parse("label1=\"Two Way Time\" n1=10\n");
    CHECK_STR(gb_dict_get(&d, "label1"), "Two Way Time");
    CHECK_STR(gb_dict_get(&d, "n1"), "10");

    parse("n1 = 100\nd1\t=\t0.004\n");
    CHECK_STR(gb_dict_get(&d, "n1"), "100");
    CHECK_STR(gb_dict_get(&d, "d1"), "0.004");

    parse("in=\"/data/shots.rsf@\"\n");
    CHECK_STR(gb_dict_get(&d, "in"), "/data/shots.rsf@");

    /* escapes resolve on read and are re-escaped on write, so a value
     * carrying a quote survives a round trip. */
    parse("label1=\"say \\\"hi\\\"\"\n");
    CHECK_STR(gb_dict_get(&d, "label1"), "say \"hi\"");

    /* a lone backslash is not an escape introducer, so a latex-ish or
     * windows-ish value is preserved verbatim. */
    parse("label1=\"\\gamma\"\n");
    CHECK_STR(gb_dict_get(&d, "label1"), "\\gamma");

    /* an unterminated quote is refused, naming its key, rather than
     * kept as a value with the quote inside it (the 2026-10-10 review,
     * L6): a quote that opens and never closes is a damaged line, and
     * the token it would make would propagate through every copy. */
    gb_dict_free(&d);
    gb_dict_init(&d);
    {
        const char *bad = "label1=\"oops\nn1=7\n";

        CHECK_INT(gb_hdr_parse(&d, bad, strlen(bad), &e), -1);
    }
    CHECK_INT(e.code, GB_E_PARSE);
    CHECK(strstr(gb_error_msg(&e), "'label1'") != NULL);
    gb_error_clear(&e);

    /* a key with no value on the line is not bound. */
    parse("n1=\nn2=5\n");
    CHECK_NULL(gb_dict_get(&d, "n1"));
    CHECK_STR(gb_dict_get(&d, "n2"), "5");

    /* a line that opens with prose and carries a token after it is
     * another program's command line, a history line: kept verbatim
     * by the reader and none of its tokens binds. a line that opens
     * with a binding binds every token, a tab before it or not. */
    parse("input n1=3\n\tn2=5\n");
    CHECK_NULL(gb_dict_get(&d, "input"));
    CHECK_NULL(gb_dict_get(&d, "n1"));
    CHECK_STR(gb_dict_get(&d, "n2"), "5");
    parse("another n1=10 k1=2 mag=3 : someone@somewhere Mon Jan 1\n"
          "\tn1=10\n");
    CHECK_NULL(gb_dict_get(&d, "k1"));
    CHECK_NULL(gb_dict_get(&d, "mag"));
    CHECK_STR(gb_dict_get(&d, "n1"), "10");
    CHECK_INT(gb_dict_count(&d), 1);
    CHECK_INT(gb_hdr_line_kind("another n1=10 k1=2", 18), GB_LINE_HISTORY);
    CHECK_INT(gb_hdr_line_kind("# spike 0.0.0 n1:5", 18), GB_LINE_HISTORY);
    CHECK_INT(gb_hdr_line_kind("\tn1=10 n2=3", 11), GB_LINE_KEYS);
    CHECK_INT(gb_hdr_line_kind("n1 = 10", 7), GB_LINE_KEYS);
    CHECK_INT(gb_hdr_line_kind("made on a tuesday", 17), GB_LINE_PROSE);
    CHECK_INT(gb_hdr_line_kind("", 0), GB_LINE_PROSE);

    parse("");
    CHECK_INT(gb_dict_count(&d), 0);

    /* a value is one line: a newline would bind the rest as keys, and
     * the separator would end the header early. */
    CHECK_INT(gb_hdr_value_ok("Two Way Time"), 1);
    CHECK_INT(gb_hdr_value_ok(""), 1);
    CHECK_INT(gb_hdr_value_ok("a\nn1=1\nb"), 0);
    CHECK_INT(gb_hdr_value_ok("a" GB_SEP "b"), 0);
    CHECK_INT(gb_hdr_value_ok("a\x0cb"), 1);
    CHECK_INT(gb_hdr_value_ok(NULL), 0);

    /* the writer escapes exactly what the reader unescapes, so a value
     * carrying both a quote and a backslash survives a full trip out
     * through the quoter and back in through the parser. */
    {
        const char *awkward = "say \"hi\" \\ here";
        char        line[320];

        CHECK_INT(gb_hdr_quoted_len(awkward), 20);
        gb_hdr_quote(buf, awkward);
        CHECK_STR(buf, "\"say \\\"hi\\\" \\\\ here\"");

        snprintf(line, sizeof line, "label1=%s\n", buf);
        parse(line);
        CHECK_STR(gb_dict_get(&d, "label1"), awkward);
    }

    gb_dict_free(&d);
    GBT_REPORT("test_hdr");
}
