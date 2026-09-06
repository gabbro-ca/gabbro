/* checks for the shared argument handling.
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
 */
#include <string.h>

#include "gbcli.h"
#include "gbtest.h"
#include "tools.h"

static gb_error e;

/* a stand-in tool declaring the parameter shapes the cases below need.
 * the parser reads types from here: bool takes no value, everything
 * else does, and a name absent from the table is refused. */
static const gb_param test_params[] = {
    { "json",   "bool",   "false", "a flag"          },
    { "n1",     "int",    NULL,    "an int"          },
    { "j1",     "int",    NULL,    "an int"          },
    { "o1",     "int",    NULL,    "may be negative" },
    { "o2",     "float",  NULL,    "may be negative" },
    { "label1", "string", NULL,    "a string"        },
};

static const char *const test_usage[] = { "t in.rsf out.rsf" };

static const gb_tool test_tool = {
    "t", "a tool that exists only in this test", "a description\n",
    test_usage, 1,
    test_params, (int)(sizeof test_params / sizeof test_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 0, NULL
};

/* the same tool with its parameters left open, which is how put
 * accepts the keys it exists to set. */
static const gb_tool open_tool = {
    "t", "a tool that exists only in this test", "a description\n",
    test_usage, 1,
    test_params, (int)(sizeof test_params / sizeof test_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 1, NULL
};

static void parse(gb_args *a, int argc, char **argv)
{
    CHECK_INT(gbcli_parse(a, &test_tool, argc, argv, &e), 0);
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

    /* a value that does not parse as its declared type is refused at
     * parse time, never quietly replaced by a default: n1=abc,
     * n1=10.5, and an out-of-range n1 would otherwise compute the
     * wrong thing and say nothing. */
    {
        char *v[] = { "t", "n1=abc" };
        char *w[] = { "t", "n1=10.5" };
        char *x[] = { "t", "n1=2147483648" };
        char *y[] = { "t", "o2=abc" };
        char *z[] = { "t", "json=maybe" };

        CHECK_INT(gbcli_parse(&a, &test_tool, 2, v, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "not an integer") != NULL);
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, w, &e), -1);
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, x, &e), -1);
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, y, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "not a number") != NULL);
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, z, &e), -1);
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* a bare parameter name as a positional is `n1 = 10` with spaces
     * or a forgotten value, never a file. */
    {
        char *v[] = { "t", "n1", "=", "10" };

        CHECK_INT(gbcli_parse(&a, &test_tool, 4, v, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "n1=value") != NULL);
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* defaults come back when a key is absent. */
    {
        char *v[] = { "t", "n1=5" };

        parse(&a, 2, v);
        CHECK_INT(gbcli_int(&a, "n1", 7), 5);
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

    /* an option the tool does not declare is a mistake, not a value.
     * before this was checked, `in --jsonn file.rsf` bound the filename
     * to 'jsonn' and then failed complaining about the header. */
    {
        char *v[] = { "t", "--nosuchoption", "a.rsf" };

        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 3, v, &e), -1);
        CHECK_INT(e.code, GB_E_USAGE);
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* the older grammar is held to the same standard. */
    {
        char *v[] = { "t", "nosuchkey=3" };

        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, v, &e), -1);
        CHECK_INT(e.code, GB_E_USAGE);
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* a tool with open parameters binds a key nobody declared,
     * in both grammars, but a flag list still applies to the names
     * it does declare. */
    {
        char *v[] = { "t", "anykey=3", "--otherkey", "x", "--json", "a.rsf" };

        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &open_tool, 6, v, &e), 0);
        CHECK_INT(gbcli_int(&a, "anykey", 0), 3);
        CHECK_STR(gbcli_str(&a, "otherkey", NULL), "x");
        CHECK_INT(gbcli_bool(&a, "json", 0), 1);
        CHECK_STR(gbcli_input(&a, 0), "a.rsf");
        gbcli_free(&a);
    }

    /* the universal options are accepted by every tool. */
    {
        char *v[] = { "t", "-o", "out.rsf", "--verbose" };

        parse(&a, 4, v);
        CHECK_STR(gbcli_output(&a, -1), "out.rsf");
        CHECK_INT(a.verbose, 1);
        gbcli_free(&a);
    }

    /* the flag list is no longer hand-written: it comes from the
     * declared types, so json takes no value because it is a bool. */
    CHECK_NOT_NULL(gb_param_find(&test_tool, "json"));
    CHECK_STR(gb_param_find(&test_tool, "json")->type, "bool");
    CHECK_NOT_NULL(gb_param_find(&test_tool, "input"));    /* universal */
    CHECK_NULL(gb_param_find(&test_tool, "nosuchoption"));

    /* every registered tool resolves, and nothing else does. */
    CHECK_INT(gb_tool_count, 49);
    CHECK_NOT_NULL(gb_tool_find("in"));
    CHECK_NOT_NULL(gb_tool_find("attr"));
    CHECK_NOT_NULL(gb_tool_find("disfil"));
    CHECK_NOT_NULL(gb_tool_find("cp"));
    CHECK_NOT_NULL(gb_tool_find("dd"));
    CHECK_NOT_NULL(gb_tool_find("spike"));
    CHECK_NOT_NULL(gb_tool_find("window"));
    CHECK_NOT_NULL(gb_tool_find("smooth"));
    CHECK_NOT_NULL(gb_tool_find("cat"));
    CHECK_NOT_NULL(gb_tool_find("transp"));
    CHECK_NOT_NULL(gb_tool_find("pad"));
    CHECK_NOT_NULL(gb_tool_find("reverse"));
    CHECK_NOT_NULL(gb_tool_find("put"));
    CHECK_NOT_NULL(gb_tool_find("scale"));
    CHECK_NOT_NULL(gb_tool_find("add"));
    CHECK_NOT_NULL(gb_tool_find("math"));
    CHECK_NOT_NULL(gb_tool_find("stack"));
    CHECK_NOT_NULL(gb_tool_find("spray"));
    CHECK_NOT_NULL(gb_tool_find("rotate"));
    CHECK_NOT_NULL(gb_tool_find("sort"));
    CHECK_NOT_NULL(gb_tool_find("cut"));
    CHECK_NOT_NULL(gb_tool_find("mask"));
    CHECK_NOT_NULL(gb_tool_find("interleave"));
    CHECK_NOT_NULL(gb_tool_find("noise"));
    CHECK_NOT_NULL(gb_tool_find("headermath"));
    CHECK_NULL(gb_tool_find("nosuchtool"));
    CHECK_NULL(gb_tool_find(NULL));

    GBT_REPORT("test_cli");
}
