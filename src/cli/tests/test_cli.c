/* checks for the shared argument handling.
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
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "gbcli.h"
#include "gbtest.h"
#include "gbutil.h"
#include "tools.h"

static gb_error e;

/* a stand-in tool declaring the parameter shapes the cases below need.
 * the parser reads types from here: bool takes no value, everything
 * else does, and a name absent from the table is refused. */
static const gb_param test_params[] = {
    { "json",   "bool",   "false", "a flag", NULL, NULL },
    { "n1",     "int",    NULL,    "an int", NULL, NULL },
    { "j1",     "int",    NULL,    "an int", NULL, NULL },
    { "o1",     "int",    NULL,    "may be negative", NULL, NULL },
    { "o2",     "float",  NULL,    "may be negative", NULL, NULL },
    { "label1", "string", NULL,    "a string", NULL, NULL },
};

static const char *const test_usage[] = { "t in.rsf out.rsf" };

static const gb_tool test_tool = {
    "t", "a tool that exists only in this test", "a description\n",
    test_usage, 1,
    test_params, (int)(sizeof test_params / sizeof test_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 0, NULL, NULL
};

/* the same tool with its parameters left open, which is how put
 * accepts the keys it exists to set. */
static const gb_tool open_tool = {
    "t", "a tool that exists only in this test", "a description\n",
    test_usage, 1,
    test_params, (int)(sizeof test_params / sizeof test_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 1, NULL, NULL
};

/* a stand-in with aliases, as codegen writes them: type "alias", the
 * target's name in the default slot. */
static const gb_param alias_params[] = {
    { "offsets", "enum",  "none",    "a parameter", NULL, NULL },
    { "side",    "alias", "offsets", "its old name", NULL, NULL },
    { "json",    "bool",  "false",   "a flag", NULL, NULL },
    { "flag",    "alias", "json",    "a flag's old name", NULL, NULL },
};

static const gb_tool alias_tool = {
    "t", "a tool with aliases that exists only in this test",
    "a description\n", test_usage, 1,
    alias_params, (int)(sizeof alias_params / sizeof alias_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 0, NULL, NULL
};

/* an example written over several lines: a command per line, an
 * argument list broken after a space, a value list broken mid-word. */
static const gb_example doc_examples[] = {
    { "several lines",
      "gbspike n1=3 > a.rsf\n"
      "gbspike n1=4 \\\n"
      "    k1=1,\\\n"
      "2,3 |\n"
      "gbdisfil",
      "0:   1", 0, NULL, NULL },
};

static const gb_tool doc_tool = {
    "t", "a tool with a multi-line example that exists only in this test",
    "a description\n", test_usage, 1,
    alias_params, (int)(sizeof alias_params / sizeof alias_params[0]),
    NULL, 0, doc_examples, 1, NULL, 0, 0, NULL, NULL
};

static void parse(gb_args *a, int argc, char **argv)
{
    CHECK_INT(gbcli_parse(a, &test_tool, argc, argv, &e), 0);
}

/* the destination gbcli_output resolves, the call itself having
 * succeeded; a refusal is a test failure here, and its own test. */
static const char *output_of(const gb_args *a, int pos_idx)
{
    const char *path = "unset";

    CHECK_INT(gbcli_output(a, pos_idx, &path, &e), 0);
    return path;
}

/* the destination as output_of gives it, with what gbcli_output said
 * on stderr in msg: the line for a positional no input reads. a
 * refusal is "refused". no check runs inside the redirect window. */
static const char *output_said(const gb_args *a, int pos_idx, char *msg,
                               size_t cap)
{
    const char *path = "unset";
    FILE       *tmp  = tmpfile();
    int         rc, saved;
    size_t      n;

    msg[0] = '\0';
    if (tmp == NULL) return "no tmpfile";
    fflush(stderr);
    saved = dup(fileno(stderr));
    dup2(fileno(tmp), fileno(stderr));
    rc = gbcli_output(a, pos_idx, &path, &e);
    fflush(stderr);
    dup2(saved, fileno(stderr));
    close(saved);
    fseek(tmp, 0, SEEK_SET);
    n = fread(msg, 1, cap - 1, tmp);
    msg[n] = '\0';
    fclose(tmp);
    if (rc != 0) {
        gb_error_clear(&e);
        return "refused";
    }
    return path;
}

/* a stand-in whose parameters name files, as codegen writes the file
 * key of a [[param]]: tab= a file the tool reads, side= and more=
 * files it writes, out= the picture of a plot tool, a destination by
 * its name. the input row names no parameter: the key alone says
 * which parameters are files (issue #306). */
static const gb_param file_params[] = {
    { "tab",  "string", NULL, "a table read",     NULL, "in"  },
    { "side", "string", NULL, "a side output",    NULL, "out" },
    { "more", "string", NULL, "another one",      NULL, "out" },
    { "out",  "string", NULL, "the picture",      NULL, "out" },
    { "name", "string", NULL, "no file at all",   NULL, NULL  },
};

static const gb_input file_inputs[] = {
    { "in.rsf", "one", "float", "the data" },
};

static const gb_tool file_tool = {
    "t", "a tool whose parameters name files, only in this test",
    "a description\n", test_usage, 1,
    file_params, (int)(sizeof file_params / sizeof file_params[0]),
    file_inputs, 1, NULL, 0, NULL, 0, 0, NULL, NULL
};

/* a device-capable stand-in: the [device] table would generate this
 * parameter and this registry field (docs/design/gpu-device-story.md). */
static const gb_param dev_params[] = {
    { "device", "string", "auto", "backend", NULL, NULL },
};

static const gb_tool dev_tool = {
    "t", "a device-capable tool that exists only in this test",
    "a description\n", test_usage, 1,
    dev_params, (int)(sizeof dev_params / sizeof dev_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 0, NULL, "cpu,cuda"
};

static int probe_none(const char **reason)
{
    *reason = "no cuda device found";
    return 0;
}

static int probe_two(const char **reason)
{
    (void)reason;
    return 2;
}

/* run gbcli_device_select under a given probe with stderr captured,
 * so the fallback notice (and its absence) is testable. no checks
 * happen inside the redirect window: a failing check logs to stderr
 * and would be swallowed. */
static int select_with(const char *kv, gb_device_probe probe,
                       gb_device *dev, char *msg, size_t cap)
{
    gb_args  a;
    gb_error err;
    char    *argv[2];
    int      argc = 1, rc, saved;
    size_t   n;
    FILE    *tmp  = tmpfile();
    gb_device_probe prev = gbcli_device_probe;

    argv[0] = (char *)"t";
    if (kv != NULL) {
        argv[argc++] = (char *)kv;
    }
    msg[0] = '\0';
    if (tmp == NULL) return -99;
    if (gbcli_parse(&a, &dev_tool, argc, argv, &err) != 0) {
        fclose(tmp);
        return -98;
    }
    gbcli_device_probe = probe;
    fflush(stderr);
    saved = dup(fileno(stderr));
    dup2(fileno(tmp), fileno(stderr));
    rc = gbcli_device_select(&a, dev);
    fflush(stderr);
    dup2(saved, fileno(stderr));
    close(saved);
    gbcli_device_probe = prev;
    fseek(tmp, 0, SEEK_SET);
    n = fread(msg, 1, cap - 1, tmp);
    msg[n] = '\0';
    fclose(tmp);
    gbcli_free(&a);
    return rc;
}

/* a stand-in with the one parameter of a memory budget, declared as
 * transp, detrend, ttfield and winselect declare it. */
static const gb_param mem_params[] = {
    { "mem", "float", NULL, "gigabytes", NULL, NULL },
};

static const gb_tool mem_tool = {
    "t", "a tool with a memory budget that exists only in this test",
    "a description\n", test_usage, 1,
    mem_params, (int)(sizeof mem_params / sizeof mem_params[0]),
    NULL, 0, NULL, 0, NULL, 0, 0, NULL, NULL
};

/* gbcli_mem_budget for one mem= value, or none when kv is null, with
 * stderr captured as select_with captures it, so a refusal's sentence
 * is testable. */
static int64_t budget_with(const char *kv, char *msg, size_t cap)
{
    gb_args  a;
    gb_error err;
    char    *argv[2];
    int      argc = (kv != NULL) ? 2 : 1;
    int      saved;
    int64_t  got;
    size_t   n;
    FILE    *tmp = tmpfile();

    argv[0] = (char *)"t";
    argv[1] = (char *)kv;
    msg[0]  = '\0';
    if (tmp == NULL) return -99;
    if (gbcli_parse(&a, &mem_tool, argc, argv, &err) != 0) {
        fclose(tmp);
        return -98;
    }
    fflush(stderr);
    saved = dup(fileno(stderr));
    dup2(fileno(tmp), fileno(stderr));
    got = gbcli_mem_budget(&a, "t");
    fflush(stderr);
    dup2(saved, fileno(stderr));
    close(saved);
    fseek(tmp, 0, SEEK_SET);
    n = fread(msg, 1, cap - 1, tmp);
    msg[n] = '\0';
    fclose(tmp);
    gbcli_free(&a);
    return got;
}

/* the variables the budget reads for a SLURM limit, in the order
 * slurm_env takes them. */
static const char *const slurm_names[3] = {
    "SLURM_MEM_PER_NODE", "SLURM_MEM_PER_CPU", "SLURM_CPUS_ON_NODE"
};

/* set each of the three to its value, or unset it when that is null. */
static void slurm_env(const char *node, const char *cpu, const char *ncpu)
{
    const char *val[3];
    int         i;

    val[0] = node;
    val[1] = cpu;
    val[2] = ncpu;
    for (i = 0; i < 3; i++) {
        if (val[i] != NULL) setenv(slurm_names[i], val[i], 1);
        else                unsetenv(slurm_names[i]);
    }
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
        CHECK_STR(output_of(&a, 1), "b.rsf");
        gbcli_free(&a);
    }
    {
        char *v[] = { "t", "in.rsf", "out=o.rsf" };

        parse(&a, 3, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_STR(output_of(&a, 1), "o.rsf");
        gbcli_free(&a);
    }

    /* `tool in.rsf out.rsf`: the second positional is the destination. */
    {
        char *v[] = { "t", "in.rsf", "out.rsf" };

        parse(&a, 3, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_STR(output_of(&a, 1), "out.rsf");
        gbcli_free(&a);
    }

    /* `tool -i in.rsf out.rsf`: with the input named, the one
     * positional is the destination, in either spelling; with two,
     * the last is, as it always was (the flow engine writes a plain
     * task so), and a third is one too many. */
    {
        char *v[] = { "t", "-i", "in.rsf", "out.rsf" };

        parse(&a, 4, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_STR(output_of(&a, 1), "out.rsf");
        gbcli_free(&a);
    }
    {
        char       *v[] = { "t", "out.rsf", "input=in.rsf" };
        char       *w[] = { "t", "-i", "in.rsf", "x.rsf", "out.rsf" };
        char       *z[] = { "t", "-i", "in.rsf", "x.rsf", "out.rsf", "extra.rsf" };
        const char *path;

        parse(&a, 3, v);
        CHECK_STR(output_of(&a, 1), "out.rsf");
        gbcli_free(&a);
        parse(&a, 5, w);
        CHECK_STR(output_of(&a, 1), "out.rsf");
        gbcli_free(&a);
        parse(&a, 6, z);
        CHECK_INT(gbcli_output(&a, 1, &path, &e), -1);
        gb_error_clear(&e);
        gbcli_free(&a);
    }

    /* the files a call names through parameters are held to the
     * same-file rule as it is parsed, by the file key of the registry
     * (issue #306), whether or not the tool calls anything: a file a
     * parameter reads is no destination of out=, -o or output=, a
     * file a parameter writes is no input, not the output and not a
     * file a parameter reads, in the sentences of gbcli_output and
     * gbcli_output_named. two files the call writes through parameters
     * are not one file: the later of the two in the table is named,
     * whichever the call gave first. a parameter with no key is no
     * file, a - is none either, a parameter named out is the
     * destination itself, and a call for the help is not looked at. */
    {
        char *bad[][5] = {
            { "t", "tab=v.rsf", "in.rsf", "out=v.rsf",    NULL },
            { "t", "tab=v.rsf", "in.rsf", "-o",           "v.rsf" },
            { "t", "tab=v.rsf", "in.rsf", "--output=v.rsf", NULL },
            { "t", "side=in.rsf", "in.rsf", "o.rsf",      NULL },
            { "t", "side=o.rsf",  "in.rsf", "o.rsf",      NULL },
            { "t", "more=in.rsf", "-i",     "in.rsf",     "o.rsf" },
            { "t", "side=v.rsf",  "tab=v.rsf", "in.rsf",  "o.rsf" },
            { "t", "side=o.rsf",  "in.rsf", "out=o.rsf",  NULL },
            { "t", "side=s.rsf",  "more=s.rsf", "in.rsf", "o.rsf" },
            { "t", "more=s.rsf",  "side=s.rsf", "in.rsf", "o.rsf" },
        };
        const char *said[] = {
            "output 'v.rsf' is also an input; a tool cannot read and "
            "overwrite one file. write to another name, then mv",
            "output 'v.rsf' is also an input; ",
            "output 'v.rsf' is also an input; ",
            "side='in.rsf' is also an input or the output; a tool cannot "
            "read and overwrite one file, or write one file twice. write "
            "to another name, then mv",
            "side='o.rsf' is also an input or the output; ",
            "more='in.rsf' is also an input or the output; ",
            "side='v.rsf' is also an input or the output; ",
            "side='o.rsf' is also an input or the output; ",
            "more='s.rsf' is also an input or the output; a tool cannot "
            "read and overwrite one file, or write one file twice. write "
            "to another name, then mv",
            "more='s.rsf' is also an input or the output; ",
        };
        char *good[][5] = {
            { "t", "tab=v.rsf",  "in.rsf", "out=o.rsf",   NULL },
            { "t", "tab=v.rsf",  "in.rsf", "v.rsf",       NULL },
            { "t", "tab=in.rsf", "in.rsf", "o.rsf",       NULL },
            { "t", "name=in.rsf", "in.rsf", "out=in2.rsf", NULL },
            { "t", "name=o.rsf", "in.rsf", "out=o.rsf",   NULL },
            { "t", "side=s.rsf", "tab=v.rsf", "in.rsf",   "o.rsf" },
            { "t", "side=s.rsf", "more=m.rsf", "in.rsf",  "o.rsf" },
            { "t", "side=s.rsf", "name=s.rsf", "in.rsf",  "o.rsf" },
            { "t", "side=-",     "more=-",  "in.rsf",     "o.rsf" },
            { "t", "side=-",     "-",      "o.rsf",       NULL },
            { "t", "side=",      "in.rsf", "o.rsf",       NULL },
            { "t", "side=in.rsf", "in.rsf", "--help",     NULL },
            { "t", "out=o.rsf",  "in.rsf", NULL,          NULL },
        };
        char       *empty[] = { "t", "side=", "in.rsf", "o.rsf" };
        size_t      k;
        const char *path;

        for (k = 0; k < sizeof bad / sizeof bad[0]; k++) {
            int n = 0;

            while (n < 5 && bad[k][n] != NULL) n++;
            CHECK_INT(gbcli_parse(&a, &file_tool, n, bad[k], &e), -1);
            CHECK(strstr(gb_error_msg(&e), said[k]) != NULL);
            gb_error_clear(&e);
            gbcli_free(&a);
        }
        for (k = 0; k < sizeof good / sizeof good[0]; k++) {
            int n = 0;

            while (n < 5 && good[k][n] != NULL) n++;
            CHECK_INT(gbcli_parse(&a, &file_tool, n, good[k], &e), 0);
            gb_error_clear(&e);
            gbcli_free(&a);
        }
        /* the destination a positional names is the tool's to find:
         * parsing lets `t tab=v.rsf in.rsf v.rsf` through, and
         * gbcli_output refuses it for a tool of the registry (nmo,
         * below). a side output of - or of no name is
         * gbcli_output_named's, as before. */
        CHECK_INT(gbcli_parse(&a, &file_tool, 4, empty, &e), 0);
        CHECK_INT(gbcli_output_named(&a, "side", &path, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "side= names no file") != NULL);
        gb_error_clear(&e);
        gbcli_free(&a);
    }

    /* a file a parameter names is an input where its [[param]] says
     * file = "in" (nmo's vel=): it is no destination and no side
     * output (found with issue #282). no tool of the tree has both
     * such a parameter and an output a parameter names, so the side
     * output is a key bound here by hand. winselect's drop= has the
     * key and no input row (issue #306), and math's bound files reach
     * the rule through gbcli_open_output_reads. */
    {
        char       *v[] = { "nmo", "vel=v.rsf", "in.rsf", "v.rsf" };
        char       *w[] = { "nmo", "vel=v.rsf", "in.rsf", "out.rsf" };
        char       *x[] = { "winselect", "drop=v.rsf", "in.rsf", "v.rsf" };
        char       *y[] = { "math", "in.rsf", "v.rsf" };
        const char *reads[] = { "u.rsf", "v.rsf" };
        const char *path;

        CHECK_INT(gbcli_parse(&a, gb_tool_find("nmo"), 4, v, &e), 0);
        CHECK_INT(gbcli_output(&a, 1, &path, &e), -1);
        CHECK(strstr(gb_error_msg(&e),
                     "output 'v.rsf' is also an input; ") != NULL);
        gb_error_clear(&e);
        gbcli_free(&a);

        CHECK_INT(gbcli_parse(&a, gb_tool_find("nmo"), 4, w, &e), 0);
        CHECK_STR(output_of(&a, 1), "out.rsf");
        CHECK_INT(gb_dict_set(&a.opt, "side", "v.rsf", 0, &e), 0);
        CHECK_INT(gbcli_output_named(&a, "side", &path, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "side='v.rsf' is also an input or "
                                       "the output; ") != NULL);
        gb_error_clear(&e);
        CHECK_INT(gb_dict_set(&a.opt, "side", "s.rsf", 0, &e), 0);
        CHECK_INT(gbcli_output_named(&a, "side", &path, &e), 0);
        CHECK_STR(path, "s.rsf");
        gbcli_free(&a);

        CHECK_INT(gbcli_parse(&a, gb_tool_find("winselect"), 4, x, &e), 0);
        CHECK_INT(gbcli_output(&a, 1, &path, &e), -1);
        CHECK(strstr(gb_error_msg(&e),
                     "output 'v.rsf' is also an input; ") != NULL);
        gb_error_clear(&e);
        CHECK_INT(gb_dict_set(&a.opt, "keepout", "v.rsf", 0, &e), 0);
        CHECK_INT(gbcli_output_named(&a, "keepout", &path, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "keepout='v.rsf' is also an input "
                                       "or the output; ") != NULL);
        gb_error_clear(&e);
        gbcli_free(&a);

        CHECK_INT(gbcli_parse(&a, gb_tool_find("math"), 3, y, &e), 0);
        CHECK_NULL(gbcli_open_output_reads(&a, 1, reads, 2, &e));
        CHECK(strstr(gb_error_msg(&e),
                     "output 'v.rsf' is also an input; ") != NULL);
        gb_error_clear(&e);
        CHECK_INT(access("v.rsf", F_OK), -1);
        gbcli_free(&a);
    }

    /* a dash in the destination slot is the standard stream, not a
     * file named "-". this is what makes `tool a.rsf - | tool -` work. */
    {
        char *v[] = { "t", "in.rsf", "-" };

        parse(&a, 3, v);
        CHECK_STR(gbcli_input(&a, 0), "in.rsf");
        CHECK_NULL(output_of(&a, 1));
        gbcli_free(&a);
    }

    /* an explicit -o wins over a positional. */
    {
        char *v[] = { "t", "in.rsf", "pos.rsf", "-o", "opt.rsf" };

        parse(&a, 5, v);
        CHECK_STR(output_of(&a, 1), "opt.rsf");
        gbcli_free(&a);
    }

    /* and it says so: the positional it wins over is read by nothing,
     * and one line on stderr names it, for a tool of one input, of
     * none and of two, with -i counted. a tool of two inputs keeps
     * both beside -o, the destination named again in its own place is
     * no other file, and a negative pos_idx counts no inputs: nothing
     * is said of those. the call is never refused for it. */
    {
        char *v[] = { "t", "in.rsf", "pos.rsf", "-o", "opt.rsf" };
        char *w[] = { "t", "-i", "in.rsf", "pos.rsf", "out=opt.rsf" };
        char *x[] = { "t", "in.rsf", "f.rsf", "pos.rsf", "output=opt.rsf" };
        char *y[] = { "t", "in.rsf", "f.rsf", "-o", "opt.rsf" };
        char *z[] = { "t", "in.rsf", "opt.rsf", "-o", "opt.rsf" };
        char  msg[512];

        parse(&a, 5, v);
        CHECK_STR(output_said(&a, 1, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "t: 'pos.rsf' is not read: the output is named by "
                  "-o or output=, and t reads one input\n");
        gbcli_free(&a);
        parse(&a, 5, w);
        CHECK_STR(output_said(&a, 1, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "t: 'pos.rsf' is not read: the output is named by "
                  "out=, and t reads one input, named by -i or input=\n");
        CHECK_STR(output_said(&a, 0, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "t: 'pos.rsf' is not read: the output is named by "
                  "out=, and t reads no input\n");
        gbcli_free(&a);
        parse(&a, 5, x);
        CHECK_STR(output_said(&a, 2, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "t: 'pos.rsf' is not read: the output is named by "
                  "-o or output=, and t reads two inputs\n");
        gbcli_free(&a);
        parse(&a, 5, y);
        CHECK_STR(output_said(&a, 2, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "");
        CHECK_STR(output_said(&a, -1, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "");
        gbcli_free(&a);
        parse(&a, 5, z);
        CHECK_STR(output_said(&a, 1, msg, sizeof msg), "opt.rsf");
        CHECK_STR(msg, "");
        gbcli_free(&a);
    }

    /* a bare dash and an absent argument both mean the standard
     * stream, which the tools represent as a null path. */
    {
        char *v[] = { "t", "-" };

        parse(&a, 2, v);
        CHECK_NULL(gbcli_input(&a, 0));
        CHECK_NULL(output_of(&a, -1));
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

    /* a bool is one of y, yes, true, 1, n, no, false, 0 in any case;
     * before this it was judged by its first character, so json=yellow
     * was true and json=nope was false. */
    {
        static const char *const yes[] = { "json=y", "json=YES", "json=True",
                                           "json=1" };
        static const char *const no[]  = { "json=n", "json=No", "json=FALSE",
                                           "json=0" };
        static const char *const bad[] = { "json=yellow", "json=nope",
                                           "json=maybe", "json=", "json=10" };
        size_t k;

        for (k = 0; k < sizeof yes / sizeof yes[0]; k++) {
            char *v[] = { "t", (char *)yes[k] };

            parse(&a, 2, v);
            CHECK_INT(gbcli_bool(&a, "json", 0), 1);
            gbcli_free(&a);
        }
        for (k = 0; k < sizeof no / sizeof no[0]; k++) {
            char *v[] = { "t", (char *)no[k] };

            parse(&a, 2, v);
            CHECK_INT(gbcli_bool(&a, "json", 1), 0);
            gbcli_free(&a);
        }
        for (k = 0; k < sizeof bad / sizeof bad[0]; k++) {
            char *v[] = { "t", (char *)bad[k] };

            CHECK_INT(gbcli_parse(&a, &test_tool, 2, v, &e), -1);
            CHECK(strstr(gb_error_msg(&e), "not y or n") != NULL);
            gbcli_free(&a);
            gb_error_clear(&e);
        }
    }

    /* help=, version=, describe= and verbose= are the flags in the
     * older spelling, never parameters: they set the flag and are not
     * bound, so a stamp cannot carry help:y. */
    {
        char *v[] = { "t", "n1=5", "help=y" };
        char *w[] = { "t", "--verbose=true", "describe=Y", "version=0" };
        char *x[] = { "t", "help=maybe" };

        parse(&a, 3, v);
        CHECK_INT(a.help, 1);
        CHECK_INT(gbcli_has(&a, "help"), 0);
        CHECK_INT(gbcli_int(&a, "n1", 0), 5);
        gbcli_free(&a);
        parse(&a, 4, w);
        CHECK_INT(a.verbose, 1);
        CHECK_INT(a.describe, 1);
        CHECK_INT(a.version, 0);
        CHECK_INT(gb_dict_count(&a.opt), 0);
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, x, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "help=maybe is not y or n") != NULL);
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* a flag followed by a boolean takes it as its value: --json y is
     * json=y and not a flag plus a file named y; a filename after a
     * flag is still a filename. */
    {
        char *v[] = { "t", "--json", "y", "a.rsf" };
        char *w[] = { "t", "--json", "No", "a.rsf" };

        parse(&a, 4, v);
        CHECK_INT(gbcli_bool(&a, "json", 0), 1);
        CHECK_INT(gbcli_npos(&a), 1);
        CHECK_STR(gbcli_pos(&a, 0), "a.rsf");
        gbcli_free(&a);
        parse(&a, 4, w);
        CHECK_INT(gbcli_bool(&a, "json", 1), 0);
        CHECK_INT(gbcli_npos(&a), 1);
        gbcli_free(&a);
    }

    /* a bare -- ends the options: what follows is positional, dashes
     * and equals signs included. */
    {
        char *v[] = { "t", "n1=5", "--", "--odd.rsf", "j1=2", "-" };

        parse(&a, 6, v);
        CHECK_INT(gbcli_int(&a, "n1", 0), 5);
        CHECK_INT(gbcli_has(&a, "j1"), 0);
        CHECK_INT(gbcli_npos(&a), 3);
        CHECK_STR(gbcli_pos(&a, 0), "--odd.rsf");
        CHECK_STR(gbcli_pos(&a, 1), "j1=2");
        CHECK_STR(gbcli_pos(&a, 2), "-");
        gbcli_free(&a);
    }

    /* an int is digits and an optional minus: +5 and a padded token
     * are refused like 1e2, since a header never carries either. */
    {
        char *v[] = { "t", "n1=+5" };
        char *w[] = { "t", "n1= 5" };
        char *x[] = { "t", "--n1", "5 " };

        CHECK_INT(gbcli_parse(&a, &test_tool, 2, v, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "not an integer") != NULL);
        gbcli_free(&a);
        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 2, w, &e), -1);
        gbcli_free(&a);
        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 3, x, &e), -1);
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* a value is one line: a newline would write a header whose rest
     * binds as keys, the separator one that ends early. refused at
     * parse, before any tool opens anything. */
    {
        char *v[] = { "t", "label1=a\nn1=1\nb" };
        char *w[] = { "t", "--label1", "a\014\014\004b" };

        CHECK_INT(gbcli_parse(&a, &test_tool, 2, v, &e), -1);
        CHECK(strstr(gb_error_msg(&e), "one line") != NULL);
        gbcli_free(&a);
        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 3, w, &e), -1);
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

    /* a key given twice is refused in either grammar, naming the key
     * and both values: a repeat is a typo more often than an override
     * (the 2026-09-26 review, U21). -i and input= are one key. */
    {
        char *v[] = { "t", "n1=1", "n1=2" };
        char *w[] = { "t", "n1=1", "--n1", "3" };
        char *x[] = { "t", "-i", "a.rsf", "input=b.rsf" };

        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 3, v, &e), -1);
        CHECK_INT(e.code, GB_E_USAGE);
        CHECK_STR(gb_error_msg(&e),
                  "n1= is given twice, as 1 and as 2; say it once");
        gbcli_free(&a);
        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 4, w, &e), -1);
        CHECK_STR(gb_error_msg(&e),
                  "n1= is given twice, as 1 and as 3; say it once");
        gbcli_free(&a);
        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &test_tool, 4, x, &e), -1);
        CHECK_STR(gb_error_msg(&e),
                  "input= is given twice, as a.rsf and as b.rsf; say it once");
        gbcli_free(&a);
        gb_error_clear(&e);
    }

    /* an alias binds as its target, in either grammar, a bool's alias
     * taking no value; a key and its alias are one key, and giving
     * both is a repeat that names the alias (the ruling on
     * dispersion's side=, 2026-09-26). */
    {
        char *v[] = { "t", "side=fold" };
        char *w[] = { "t", "--side", "causal", "--flag", "a.rsf" };
        char *x[] = { "t", "side=fold", "offsets=causal" };

        gb_error_clear(&e);
        CHECK_INT(gbcli_parse(&a, &alias_tool, 2, v, &e), 0);
        CHECK_STR(gbcli_str(&a, "offsets", NULL), "fold");
        CHECK_INT(gbcli_has(&a, "side"), 0);
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &alias_tool, 5, w, &e), 0);
        CHECK_STR(gbcli_str(&a, "offsets", NULL), "causal");
        CHECK_INT(gbcli_bool(&a, "json", 0), 1);
        CHECK_STR(gbcli_input(&a, 0), "a.rsf");
        gbcli_free(&a);
        CHECK_INT(gbcli_parse(&a, &alias_tool, 3, x, &e), -1);
        CHECK_STR(gb_error_msg(&e),
                  "offsets= is given twice, as fold and as causal "
                  "(side= is another name for it); say it once");
        gbcli_free(&a);
        gb_error_clear(&e);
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
        CHECK_STR(output_of(&a, -1), "out.rsf");
        CHECK_INT(a.verbose, 1);
        gbcli_free(&a);
    }

    /* the flag list is no longer hand-written: it comes from the
     * declared types, so json takes no value because it is a bool. */
    CHECK_NOT_NULL(gb_param_find(&test_tool, "json"));
    CHECK_STR(gb_param_find(&test_tool, "json")->type, "bool");
    CHECK_NOT_NULL(gb_param_find(&test_tool, "input"));    /* universal */
    CHECK_NULL(gb_param_find(&test_tool, "nosuchoption"));

    /* the device story: selection, refusal, and the one notice
     * (docs/design/gpu-device-story.md sect. 3, gate 1). */
    {
        gb_device dev;
        char      msg[256];

        /* auto with no card falls back, and says so, once, with the
         * reason. */
        dev = GB_DEVICE_CUDA;
        CHECK_INT(select_with(NULL, probe_none, &dev, msg, sizeof msg), 0);
        CHECK_INT(dev, GB_DEVICE_CPU);
        CHECK_STR(msg, "t: device=cpu (no cuda device found)\n");

        /* auto with a card takes it, silently. */
        dev = GB_DEVICE_CPU;
        CHECK_INT(select_with(NULL, probe_two, &dev, msg, sizeof msg), 0);
        CHECK_INT(dev, GB_DEVICE_CUDA);
        CHECK_STR(msg, "");

        /* forcing the cpu path is not a fallback: silent, even with
         * a card present. */
        dev = GB_DEVICE_CUDA;
        CHECK_INT(select_with("device=cpu", probe_two, &dev,
                              msg, sizeof msg), 0);
        CHECK_INT(dev, GB_DEVICE_CPU);
        CHECK_STR(msg, "");

        /* a hard requirement refuses before any output exists. */
        CHECK_INT(select_with("device=cuda", probe_none, &dev,
                              msg, sizeof msg), -1);
        CHECK_STR(msg, "t: device=cuda but no cuda device found\n");

        /* and is satisfied when a card is there. */
        dev = GB_DEVICE_CPU;
        CHECK_INT(select_with("device=cuda", probe_two, &dev,
                              msg, sizeof msg), 0);
        CHECK_INT(dev, GB_DEVICE_CUDA);
        CHECK_STR(msg, "");

        /* an unknown value is refused, naming the choices. */
        CHECK_INT(select_with("device=metal", probe_two, &dev,
                              msg, sizeof msg), -1);
        CHECK(strstr(msg, "not one of auto, cpu, cuda") != NULL);

        /* the shipped default probe reports this build's truth. */
        dev = GB_DEVICE_CUDA;
        CHECK_INT(select_with(NULL, gbcli_device_probe, &dev,
                              msg, sizeof msg), 0);
        CHECK_INT(dev, GB_DEVICE_CPU);
        CHECK_STR(msg, "t: device=cpu (not a cuda build)\n");
    }

    /* mem= is gigabytes, the budget bytes. a budget past what int64_t
     * holds (2^33 GB is 2^63 bytes, and inf) is no limit, the largest
     * count: the conversion was undefined, arm64 saturated and x86-64
     * gave INT64_MIN, which its tool took for a refusal and left
     * without a word (issue #174). 2^33 - 1 GB still converts, exactly.
     * nan, zero and a negative are refused in a sentence, as before. */
    {
        char msg[256];

        CHECK_INT(budget_with("mem=1", msg, sizeof msg), (int64_t)1 << 30);
        CHECK_INT(budget_with("mem=0.5", msg, sizeof msg), (int64_t)1 << 29);
        CHECK_INT(budget_with("mem=8589934591", msg, sizeof msg),
                  (int64_t)8589934591 << 30);
        CHECK_STR(msg, "");
        CHECK_INT(budget_with("mem=8589934592", msg, sizeof msg), INT64_MAX);
        CHECK_STR(msg, "");
        CHECK_INT(budget_with("mem=1e30", msg, sizeof msg), INT64_MAX);
        CHECK_STR(msg, "");
        CHECK_INT(budget_with("mem=inf", msg, sizeof msg), INT64_MAX);
        CHECK_STR(msg, "");
        CHECK_INT(budget_with("mem=nan", msg, sizeof msg), -1);
        CHECK_STR(msg, "t: mem=nan must be positive, in gigabytes\n");
        CHECK_INT(budget_with("mem=0", msg, sizeof msg), -1);
        CHECK_STR(msg, "t: mem=0 must be positive, in gigabytes\n");
        CHECK_INT(budget_with("mem=-1", msg, sizeof msg), -1);
        CHECK_STR(msg, "t: mem=-1 must be positive, in gigabytes\n");
    }

    /* with no mem=, SLURM's limit is one of those the budget takes the
     * tightest of, in megabytes: SLURM_MEM_PER_NODE, or SLURM_MEM_PER_CPU
     * times SLURM_CPUS_ON_NODE. one of 2^63 bytes or more (2^43 MB,
     * inf, a product past a double) reads as none, as an unset one
     * does, and the machine's own governs: its conversion to bytes was
     * undefined, as mem='s was (issue #174). arm64 saturated and
     * x86-64 gave a negative count, which the budget passed over, so
     * only a sanitizer build shows the difference, by halting. 100 MB,
     * under any machine's limit, governs [control]. the three are put
     * back. */
    {
        char    msg[256];
        char   *keep[3];
        int64_t mach;
        int     i;

        for (i = 0; i < 3; i++) {
            const char *v = getenv(slurm_names[i]);

            keep[i] = (v != NULL) ? strdup(v) : NULL;
        }
        slurm_env(NULL, NULL, NULL);
        mach = budget_with(NULL, msg, sizeof msg);
        CHECK(mach >= (int64_t)64 << 20);
        slurm_env("1e30", NULL, NULL);
        CHECK_INT(budget_with(NULL, msg, sizeof msg), mach);
        CHECK_STR(msg, "");
        slurm_env("inf", NULL, NULL);
        CHECK_INT(budget_with(NULL, msg, sizeof msg), mach);
        CHECK_STR(msg, "");
        slurm_env("8796093022208", NULL, NULL);
        CHECK_INT(budget_with(NULL, msg, sizeof msg), mach);
        CHECK_STR(msg, "");
        slurm_env(NULL, "1e300", "1e10");
        CHECK_INT(budget_with(NULL, msg, sizeof msg), mach);
        CHECK_STR(msg, "");
        slurm_env("100", NULL, NULL);
        CHECK_INT(budget_with(NULL, msg, sizeof msg),
                  (int64_t)(104857600.0 * 0.7));
        slurm_env(NULL, "50", "2");
        CHECK_INT(budget_with(NULL, msg, sizeof msg),
                  (int64_t)(104857600.0 * 0.7));
        CHECK_STR(msg, "");
        slurm_env(keep[0], keep[1], keep[2]);
        for (i = 0; i < 3; i++) free(keep[i]);
    }

    /* gb_copy_meta_moved (issue #367): to = {0, 3, 2} drops axis 1 and
     * swaps axes 2 and 3. epoch<i> and coord<i> are renamed with their
     * axis, coord_<name>_axis renumbered, the keys of the dropped axis
     * left behind (coord_lon with its axis key), and a key on an axis
     * past nto, one whose axis is no number and every other key stay
     * as they were, in their order. the output is packed, so no
     * GB_DATAPATH is needed. */
    {
        static const char *const want[][2] = {
            { "coord3", "c2.rsf" }, { "epoch2", "2017-09-18T00:00:00Z" },
            { "coord_lat", "lat.rsf" }, { "coord_lat_axis", "3" },
            { "coord_bad_axis", "abc" }, { "epoch9", "x" },
            { "note", "kept" },
        };
        char        dir[]  = "/tmp/gbt_movedXXXXXX";
        char        hpath[64], bpath[64], opath[64];
        const char *val;
        int         to[3] = { 0, 3, 2 };
        gb_layout   was   = gb_layout_get();
        gb_file    *in, *out;
        FILE       *fp;
        int         k, nfree = 0;

        CHECK_NOT_NULL(mkdtemp(dir));
        snprintf(hpath, sizeof hpath, "%s/in.rsf", dir);
        snprintf(bpath, sizeof bpath, "%s/in.rsf@", dir);
        snprintf(opath, sizeof opath, "%s/out.rsf", dir);
        fp = fopen(bpath, "wb");
        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            static const float zero[24];

            CHECK_INT(fwrite(zero, sizeof zero[0], 24, fp), 24);
            fclose(fp);
        }
        fp = fopen(hpath, "w");
        CHECK_NOT_NULL(fp);
        if (fp != NULL) {
            fprintf(fp, "epoch1=\"2017-01-01T00:00:00Z\"\ncoord2=\"c2.rsf\"\n"
                    "epoch3=\"2017-09-18T00:00:00Z\"\ncoord_lat=\"lat.rsf\"\n"
                    "coord_lat_axis=2\ncoord_lon=\"lon.rsf\"\n"
                    "coord_lon_axis=1\ncoord_bad_axis=abc\nepoch9=x\n"
                    "note=kept\nn1=2 n2=3 n3=4 esize=4\n"
                    "data_format=\"native_float\" in=\"%s\"\n", bpath);
            fclose(fp);
        }
        gb_layout_set(GB_LAYOUT_PACKED);
        in  = gb_open_read(hpath, &e);
        out = gb_open_write(opath, &e);
        CHECK_NOT_NULL(in);
        CHECK_NOT_NULL(out);
        if (in != NULL && out != NULL) {
            CHECK_INT(gb_copy_meta_moved(in, out, to, 3, NULL, &e), 0);
            for (k = 0; k < gb_key_count(out); k++) {
                const char *key = gb_key_at(out, k);

                if (strcmp(key, "in") == 0 || strcmp(key, "esize") == 0 ||
                    strcmp(key, "data_format") == 0 ||
                    ((key[0] == 'n' || key[0] == 'd' || key[0] == 'o') &&
                     key[1] >= '1' && key[1] <= '9' && key[2] == '\0'))
                    continue;
                if (nfree < (int)(sizeof want / sizeof want[0])) {
                    CHECK_STR(key, want[nfree][0]);
                    CHECK(gb_get_string(out, key, &val) &&
                          strcmp(val, want[nfree][1]) == 0);
                }
                nfree++;
            }
            CHECK_INT(nfree, (int)(sizeof want / sizeof want[0]));
            CHECK_INT(gb_get_string(out, "epoch1", &val), 0);
            CHECK_INT(gb_get_string(out, "coord_lon", &val), 0);
            CHECK_INT(gb_get_string(out, "coord_lon_axis", &val), 0);
        }
        gb_close(in, &e);
        gb_discard(out);
        gb_close(out, &e);
        gb_layout_set(was);
        gb_error_clear(&e);
        unlink(hpath);
        unlink(bpath);
        unlink(opath);
        rmdir(dir);
    }

    /* what a table is held to its record by (phase-picking-v1.md sect.
     * 2): gb_parse_epoch reads an epoch<i> value as whole seconds from
     * 1970 and nanoseconds, a fraction of nine digits at most, and any
     * other form is -1; gb_same_epoch compares instants, so .12 and
     * .120 are one, and the texts where either is not of the form;
     * gb_ids_differ names the first trace where two comma lists of ids
     * differ, with the id of each there, an empty one past the end of
     * a list, cut to the buffer. */
    {
        static const char *const bad[] = {
            "2026-12-13T06:00:00", "2026-12-13 06:00:00Z",
            "2026-12-13T06:00:00Zx", "2026-12-13T06:00:00.1234567890Z",
            "2026-13-01T00:00:00Z", "2026-12-32T00:00:00Z",
            "2026-12-13T24:00:00Z", "2026-12-13T06:60:00Z",
            "2026-12-13T06:00:61Z", "2026-1-13T06:00:00Z",
            " 2026-12-13T06:00:00Z", "",
        };
        long long sec  = 1;
        long      nsec = 1;
        char      ia[8], ib[8];
        size_t    k;

        CHECK_INT(gb_parse_epoch("1970-01-01T00:00:00Z", &sec, &nsec), 0);
        CHECK_INT(sec, 0);
        CHECK_INT(nsec, 0);
        CHECK_INT(gb_parse_epoch("2026-12-13T06:00:00.123456789Z", &sec,
                                 &nsec), 0);
        CHECK_INT(sec, 1797141600);
        CHECK_INT(nsec, 123456789);
        CHECK_INT(gb_parse_epoch("2000-02-29T12:00:00.12Z", &sec, &nsec), 0);
        CHECK_INT(sec, 951825600);
        CHECK_INT(nsec, 120000000);
        CHECK_INT(gb_parse_epoch("1969-12-31T23:59:59.25Z", &sec, &nsec), 0);
        CHECK_INT(sec, -1);
        CHECK_INT(nsec, 250000000);
        for (k = 0; k < sizeof bad / sizeof bad[0]; k++)
            CHECK_INT(gb_parse_epoch(bad[k], &sec, &nsec), -1);

        CHECK_INT(gb_same_epoch("2026-12-13T06:00:00.12Z",
                                "2026-12-13T06:00:00.120000000Z"), 1);
        CHECK_INT(gb_same_epoch("2026-12-13T06:00:00Z",
                                "2026-12-13T06:00:00.0Z"), 1);
        CHECK_INT(gb_same_epoch("2026-12-13T06:00:00.12Z",
                                "2026-12-13T06:00:01.12Z"), 0);
        CHECK_INT(gb_same_epoch("2026-12-13T06:00:00.12Z",
                                "2026-12-13T06:00:00.121Z"), 0);
        CHECK_INT(gb_same_epoch("day one", "day one"), 1);
        CHECK_INT(gb_same_epoch("day one", "day two"), 0);
        CHECK_INT(gb_same_epoch("2026-12-13T06:00:00",
                                "2026-12-13T06:00:00Z"), 0);

        CHECK_INT(gb_ids_differ("XX.A,XX.B,XX.C", "XX.A,XX.B,XX.C", ia, ib,
                                sizeof ia), -1);
        CHECK_INT(gb_ids_differ("XX.A,XX.B,XX.C", "XX.A,XX.C,XX.B", ia, ib,
                                sizeof ia), 1);
        CHECK_STR(ia, "XX.B");
        CHECK_STR(ib, "XX.C");
        CHECK_INT(gb_ids_differ("XX.A,XX.B,XX.C", "XX.A,XX.B", ia, ib,
                                sizeof ia), 2);
        CHECK_STR(ia, "XX.C");
        CHECK_STR(ib, "");
        CHECK_INT(gb_ids_differ("XX.A", "XX.A,XX.B", ia, ib, sizeof ia), 1);
        CHECK_STR(ia, "");
        CHECK_STR(ib, "XX.B");
        CHECK_INT(gb_ids_differ("XX.A", "XX.AB", ia, ib, sizeof ia), 0);
        CHECK_STR(ia, "XX.A");
        CHECK_STR(ib, "XX.AB");
        CHECK_INT(gb_ids_differ("XX.LONGER", "XX.OTHERS", ia, ib, sizeof ia),
                  0);
        CHECK_STR(ia, "XX.LONG");
        CHECK_STR(ib, "XX.OTHE");
        CHECK_INT(gb_ids_differ("XX.A", NULL, ia, ib, sizeof ia), 0);
        CHECK_STR(ia, "XX.A");
        CHECK_STR(ib, "");
        CHECK_INT(gb_ids_differ(NULL, NULL, ia, ib, sizeof ia), -1);
    }

    /* a cpu-only tool carries no device declaration; the whole
     * registry is cpu-only until the first device-capable tool. */
    CHECK_NULL(gb_tool_find("window")->device);
    CHECK_STR(dev_tool.device, "cpu,cuda");

    /* --describe reports the declaration and the build: kinds split
     * from the registry's comma list, cuda_built this build's truth
     * (this binary is not a cuda build). a cpu-only tool emits no
     * device key at all. */
    {
        char  out[16384];
        int   saved;
        size_t n;
        FILE *tmp = tmpfile();

        CHECK_NOT_NULL(tmp);
        fflush(stdout);
        saved = dup(fileno(stdout));
        dup2(fileno(tmp), fileno(stdout));
        gbcli_describe(&dev_tool);
        gbcli_describe(gb_tool_find("window"));
        gbcli_describe(&alias_tool);
        fflush(stdout);
        dup2(saved, fileno(stdout));
        close(saved);
        fseek(tmp, 0, SEEK_SET);
        n = fread(out, 1, sizeof out - 1, tmp);
        out[n] = '\0';
        fclose(tmp);
        CHECK_NOT_NULL(strstr(out,
            "\"device\":{\"kinds\":[\"cpu\",\"cuda\"],"
            "\"cuda_built\":false}"));
        /* exactly one describe carries the key: window's does not. */
        {
            const char *w = strstr(out, "\"name\":\"window\"");

            CHECK_NOT_NULL(w);
            if (w != NULL) CHECK_NULL(strstr(w, "\"device\""));
        }
        /* an alias reports its target's type, no default of its own,
         * and the target by name. */
        CHECK_NOT_NULL(strstr(out,
            "{\"name\":\"side\",\"type\":\"enum\",\"default\":null,"
            "\"doc\":\"its old name\",\"alias\":\"offsets\"}"));
    }

    /* gb doc sets each line of a multi-line example under the first,
     * past the prompt, and a line that continues a word mid-word at
     * the margin, so the text pasted runs as the example does. */
    {
        char  out[16384];
        int   saved;
        size_t n;
        FILE *tmp = tmpfile();

        CHECK_NOT_NULL(tmp);
        fflush(stdout);
        saved = dup(fileno(stdout));
        dup2(fileno(tmp), fileno(stdout));
        gbcli_doc(&doc_tool);
        fflush(stdout);
        dup2(saved, fileno(stdout));
        close(saved);
        fseek(tmp, 0, SEEK_SET);
        n = fread(out, 1, sizeof out - 1, tmp);
        out[n] = '\0';
        fclose(tmp);
        CHECK_NOT_NULL(strstr(out,
            "\n    $ gbspike n1=3 > a.rsf\n"
            "      gbspike n1=4 \\\n"
            "          k1=1,\\\n"
            "2,3 |\n"
            "      gbdisfil\n"
            "    prints:   0:   1\n"));
    }

    /* every registered tool resolves to its own row, in codegen's
     * alphabetical order, so no name is registered twice, and nothing
     * else resolves. the count is the registry's own: a new tool
     * moves it with no edit here. */
    CHECK(gb_tool_count > 0);
    {
        int i;

        for (i = 0; i < gb_tool_count; i++) {
            CHECK(gb_tool_find(gb_tools[i].name) == &gb_tools[i]);
            if (i > 0)
                CHECK(strcmp(gb_tools[i - 1].name, gb_tools[i].name) < 0);
        }
    }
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
