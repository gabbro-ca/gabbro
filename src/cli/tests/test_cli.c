/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 */
#include <string.h>

#include "gbcli.h"
#include "gbtest.h"
#include "tools.h"

static gb_error e;

/* the same list the tools declare: options that take no value. */
static const char *const test_flags[] = { "json", NULL };

static void parse(gb_args *a, int argc, char **argv)
{
    CHECK_INT(gbcli_parse(a, "t", argc, argv, test_flags, &e), 0);
}

int main(void)
{
    gb_args a;

    gb_error_clear(&e);

    /* the m8r grammar. */
    {
        char *v[] = { "t", "n1=400", "j1=2", "label1=Time" };

        parse(&a, 4, v);
        CHECK_INT(gbcli_int(&a, "n1", 0), 400);
        CHECK_INT(gbcli_int(&a, "j1", 0), 2);
        CHECK_STR(gbcli_str(&a, "label1", NULL), "Time");
        CHECK_INT(gbcli_npos(&a), 0);
        gbcli_free(&a);
    }

    /* the posix grammar, spelling the same thing. */
    {
        char *v[] = { "t", "--n1", "400", "--j1=2", "--label1", "Time" };

        parse(&a, 6, v);
        CHECK_INT(gbcli_int(&a, "n1", 0), 400);
        CHECK_INT(gbcli_int(&a, "j1", 0), 2);
        CHECK_STR(gbcli_str(&a, "label1", NULL), "Time");
        gbcli_free(&a);
    }

    /* a negative value is a value, not the next option. */
    {
        char *v[] = { "t", "--o1", "-5", "o2=-2.5" };

        parse(&a, 4, v);
        CHECK_INT(gbcli_int(&a, "o1", 0), -5);
        CHECK_DBL(gbcli_float(&a, "o2", 0.0), -2.5);
        gbcli_free(&a);
    }

    /* a long option with nothing usable after it is a flag. */
    {
        char *v[] = { "t", "--json", "--verbose" };

        parse(&a, 3, v);
        CHECK_INT(gbcli_bool(&a, "json", 0), 1);
        CHECK_INT(a.verbose, 1);
        gbcli_free(&a);
    }

    /* a declared flag never swallows the argument after it. without the
     * flag list, `--json a.rsf` binds json to the filename and leaves
     * the tool reading an empty stdin. */
    {
        char *v[] = { "t", "--json", "a.rsf" };

        parse(&a, 3, v);
        CHECK_INT(gbcli_bool(&a, "json", 0), 1);
        CHECK_INT(gbcli_npos(&a), 1);
        CHECK_STR(gbcli_input(&a, 0), "a.rsf");
        gbcli_free(&a);
    }

    /* an option that is not on the flag list still takes a value, which
     * is what keeps `--n1 400` working. */
    {
        char *v[] = { "t", "--n1", "400", "a.rsf" };

        parse(&a, 4, v);
        CHECK_INT(gbcli_int(&a, "n1", 0), 400);
        CHECK_STR(gbcli_input(&a, 0), "a.rsf");
        gbcli_free(&a);
    }

    /* a path that contains an equals sign is a path, because the text
     * before the sign is not a plausible key. */
    {
        char *v[] = { "t", "./odd=name.rsf", "plain.rsf" };

        parse(&a, 3, v);
        CHECK_INT(gbcli_npos(&a), 2);
        CHECK_STR(gbcli_pos(&a, 0), "./odd=name.rsf");
        CHECK_STR(gbcli_pos(&a, 1), "plain.rsf");
        gbcli_free(&a);
    }

    /* input and output resolution, in both spellings. */
    {
        char *v[] = { "t", "-i", "a.rsf", "-o", "b.rsf" };

        parse(&a, 5, v);
        CHECK_STR(gbcli_input(&a, 0), "a.rsf");
        CHECK_STR(gbcli_output(&a, 1), "b.rsf");
        gbcli_free(&a);
    }
    {
        char *v[] = { "t", "in.rsf", "out=o.rsf" };

        parse(&a, 3, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_STR(gbcli_output(&a, 1), "o.rsf");
        gbcli_free(&a);
    }

    /* `tool in.rsf out.rsf`: the second positional is the destination. */
    {
        char *v[] = { "t", "in.rsf", "out.rsf" };

        parse(&a, 3, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_STR(gbcli_output(&a, 1), "out.rsf");
        gbcli_free(&a);
    }

    /* a dash in the destination slot is the standard stream, not a
     * file named "-". this is what makes `tool a.rsf - | tool -` work. */
    {
        char *v[] = { "t", "in.rsf", "-" };

        parse(&a, 3, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_NULL(gbcli_output(&a, 1));
        gbcli_free(&a);
    }

    /* an explicit -o wins over a positional. */
    {
        char *v[] = { "t", "in.rsf", "pos.rsf", "-o", "opt.rsf" };

        parse(&a, 5, v);
        CHECK_STR(gbcli_output(&a, 1), "opt.rsf");
        gbcli_free(&a);
    }

    /* a bare dash and an absent argument both mean the standard
     * stream, which the tools represent as a null path. */
    {
        char *v[] = { "t", "-" };

        parse(&a, 2, v);
        CHECK_NULL(gbcli_input(&a, 0));
        CHECK_NULL(gbcli_output(&a, -1));
        gbcli_free(&a);
    }
    {
        char *v[] = { "t" };

        parse(&a, 1, v);
        CHECK_NULL(gbcli_input(&a, 0));
        CHECK_INT(gbcli_ninput(&a), 1);
        gbcli_free(&a);
    }

    /* several inputs, for the tools that accept them. */
    {
        char *v[] = { "t", "a.rsf", "b.rsf", "c.rsf" };

        parse(&a, 4, v);
        CHECK_INT(gbcli_ninput(&a), 3);
        CHECK_STR(gbcli_input(&a, 1), "b.rsf");
        gbcli_free(&a);
    }

    /* defaults come back when a key is absent or unparseable. */
    {
        char *v[] = { "t", "n1=abc" };

        parse(&a, 2, v);
        CHECK_INT(gbcli_int(&a, "n1", 7), 7);
        CHECK_INT(gbcli_int(&a, "absent", 9), 9);
        CHECK_INT(gbcli_has(&a, "n1"), 1);
        CHECK_INT(gbcli_has(&a, "absent"), 0);
        gbcli_free(&a);
    }

    /* last assignment wins, matching how a header accumulates. */
    {
        char *v[] = { "t", "n1=1", "n1=2", "--n1", "3" };

        parse(&a, 5, v);
        CHECK_INT(gbcli_int(&a, "n1", 0), 3);
        gbcli_free(&a);
    }

    /* every registered tool resolves, and nothing else does. */
    CHECK_INT(gb_tool_count, 5);
    CHECK_NOT_NULL(gb_tool_find("in"));
    CHECK_NOT_NULL(gb_tool_find("attr"));
    CHECK_NOT_NULL(gb_tool_find("disfil"));
    CHECK_NOT_NULL(gb_tool_find("cp"));
    CHECK_NOT_NULL(gb_tool_find("dd"));
    CHECK_NULL(gb_tool_find("nosuchtool"));
    CHECK_NULL(gb_tool_find(NULL));

    GBT_REPORT("test_cli");
}
