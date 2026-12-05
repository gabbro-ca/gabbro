/* the launcher: argv[0] dispatch to a tool, list, doc, find, and the flow verbs.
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
#include <regex.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

static const char *base_of(const char *path)
{
    const char *slash = strrchr(path, '/');

    return (slash == NULL) ? path : slash + 1;
}

static int list_tools(void)
{
    int i;
    int w = 0;

    for (i = 0; i < gb_tool_count; i++) {
        int n = (int)strlen(gb_tools[i].name);

        if (n > w) w = n;
    }
    for (i = 0; i < gb_tool_count; i++) {
        printf("%s%-*s  %s\n", GB_CLI_PREFIX, w, gb_tools[i].name,
               gb_tools[i].summary);
    }
    return 0;
}

/* doc is the tool's own --help rendered to stdout, plus the examples
 * and references: one renderer, two entry points, so the pair cannot
 * drift apart (gbcli_doc). */
static int doc_tool(const char *name)
{
    const size_t   plen = strlen(GB_CLI_PREFIX);
    const gb_tool *tool = gb_tool_find(name);

    /* the name as list and find print it, and as the tool is typed:
     * the prefix and the tool's name (issue #251). */
    if (tool == NULL && strncmp(name, GB_CLI_PREFIX, plen) == 0)
        tool = gb_tool_find(name + plen);
    if (tool == NULL) {
        fprintf(stderr, "%s: no tool named '%s'. try `%s list`.\n",
                GB_CLI_PREFIX, name, GB_CLI_PREFIX);
        return 1;
    }
    gbcli_doc(tool);
    return 0;
}

/* grep-like: matches print, the exit status says whether there were
 * any. names, summaries, parameter names, and parameter docs all
 * count, so `gb find triangle` lands on smooth's rects. */
static int find_tools(const char *pattern)
{
    regex_t re;
    int     rc, i, j, hits = 0;

    rc = regcomp(&re, pattern, REG_EXTENDED | REG_ICASE | REG_NOSUB);
    if (rc != 0) {
        char msg[128];

        regerror(rc, &re, msg, sizeof msg);
        fprintf(stderr, "%s: bad pattern '%s': %s\n",
                GB_CLI_PREFIX, pattern, msg);
        return 2;
    }
    for (i = 0; i < gb_tool_count; i++) {
        const gb_tool *t   = &gb_tools[i];
        char           full[128];
        int            hit;

        /* a name is searched as it is printed below, prefix and all,
         * so the word a reader copies from this list finds its tool
         * (issue #251). */
        snprintf(full, sizeof full, "%s%s", GB_CLI_PREFIX, t->name);
        hit = regexec(&re, t->name, 0, NULL, 0) == 0 ||
              regexec(&re, full, 0, NULL, 0) == 0 ||
              regexec(&re, t->summary, 0, NULL, 0) == 0 ||
              regexec(&re, t->description, 0, NULL, 0) == 0;

        for (j = 0; !hit && j < t->nparams; j++) {
            if (t->params[j].name == NULL) continue;
            hit = regexec(&re, t->params[j].name, 0, NULL, 0) == 0 ||
                  regexec(&re, t->params[j].doc,  0, NULL, 0) == 0;
        }
        if (!hit) continue;
        hits++;
        printf("%s%-10s  %s\n", GB_CLI_PREFIX, t->name, t->summary);
        for (j = 0; j < t->nparams; j++) {
            if (t->params[j].name == NULL) continue;
            if (regexec(&re, t->params[j].name, 0, NULL, 0) == 0 ||
                regexec(&re, t->params[j].doc,  0, NULL, 0) == 0)
                printf("  %s=  %s\n", t->params[j].name,
                       t->params[j].doc);
        }
    }
    regfree(&re);
    return hits > 0 ? 0 : 1;
}

/* the flow verbs (ADR 0010): gb plan/why/run/clean exec the python
 * engine, which owns the task-key semantics and the why chain; the
 * cluster's reporting verbs status/cancel/resources (ADR 0012) ride
 * the same seam, and so does repro (ADR 0021). the launcher's whole
 * job is to find the interpreter and the package. */
static const char *const flow_verbs[] = { "plan", "why", "run", "clean",
                                          "status", "cancel", "resources",
                                          "lineage", "orphans", "repro" };

static int is_flow_verb(const char *name)
{
    size_t i;

    for (i = 0; i < sizeof flow_verbs / sizeof flow_verbs[0]; i++) {
        if (strcmp(name, flow_verbs[i]) == 0) return 1;
    }
    return 0;
}

/* the exec itself (interpreter, package path, GB_BIN and friends)
 * lives in gbutil.c as gbcli_exec_python, shared with the
 * python-backed tools; argv[0] here is the verb, and the python
 * module receives it unchanged, so exit codes and streams pass
 * through untouched. */
static int run_flow_verb(int argc, char **argv)
{
    return gbcli_exec_python("flow.cli", argc, argv);
}

/* `in --tree|--boxy|--dot FILE` is the lineage drawing, which lives
 * with the flow verbs: the same argv with the verb in front. */
static int wants_lineage(int argc, char **argv)
{
    int i;

    for (i = 0; i < argc; i++) {
        if (strcmp(argv[i], "--tree") == 0 ||
            strcmp(argv[i], "--boxy") == 0 ||
            strcmp(argv[i], "--dot")  == 0) return 1;
    }
    return 0;
}

static int run_lineage(int argc, char **argv)
{
    char **v = malloc(((size_t)argc + 2) * sizeof *v);
    int    i, rc;

    if (v == NULL) return 127;
    v[0] = (char *)"lineage";
    for (i = 0; i < argc; i++) v[i + 1] = argv[i];
    v[argc + 1] = NULL;
    rc = run_flow_verb(argc + 1, v);
    free(v);
    return rc;
}

static int usage(void)
{
    fprintf(stderr,
            "usage: %s <tool> [args]\n"
            "       %s<tool> [args]      (the same thing, via a symlink)\n"
            "\n"
            "  %s help              this text (also --help, -h)\n"
            "  %s list              every tool and what it does\n"
            "  %s doc <tool>        a tool's --help text, on stdout\n"
            "  %s find <pattern>    search names, summaries, parameters\n"
            "  %s <tool> --help     usage for one tool\n"
            "  %s plan | why | run | clean | status | cancel | resources\n"
            "                       the flow verbs, on ./flow.py\n"
            "  %s lineage <file>    where a file came from, from its sidecars\n"
            "                       (also %sin --tree|--boxy|--dot <file>)\n"
            "  %s orphans           binaries under GB_DATAPATH whose header is gone\n"
            "  %s orphans --headers DIR\n"
            "                       split headers under DIR whose binary is gone\n"
            "                       (exits 1 if any)\n"
            "  %s repro             rerun ./flow.py in a scratch tree, compare\n"
            "                       every output with its sidecar\n"
            "  %s --version\n",
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX,
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX,
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX,
            GB_CLI_PREFIX, GB_CLI_PREFIX);
    return 1;
}

int main(int argc, char **argv)
{
    const char    *base = base_of(argv[0]);
    const size_t   plen = strlen(GB_CLI_PREFIX);
    const gb_tool *tool;
    int            i;

    gbcli_set_argv0(argv[0]);

    /* argv[0] dispatch: <prefix>in resolves to the `in` tool. a link
     * named after no tool (stale, from a removed one) says so, rather
     * than falling through to the launcher and blaming argv[1]. */
    if (strncmp(base, GB_CLI_PREFIX, plen) == 0 && base[plen] != '\0') {
        tool = gb_tool_find(base + plen);
        if (tool != NULL) {
            if (strcmp(tool->name, "in") == 0 && wants_lineage(argc - 1, argv + 1))
                return run_lineage(argc - 1, argv + 1);
            return tool->run(argc, argv);
        }
        fprintf(stderr, "%s: no tool named '%s' (this link is stale). "
                "try `%s list`.\n", GB_CLI_PREFIX, base + plen, GB_CLI_PREFIX);
        return 1;
    }

    if (argc > 1) {
        if (strcmp(argv[1], "list") == 0)   return list_tools();
        if (strcmp(argv[1], "doc") == 0) {
            if (argc < 3) {
                fprintf(stderr, "usage: %s doc <tool>\n", GB_CLI_PREFIX);
                return 1;
            }
            return doc_tool(argv[2]);
        }
        if (strcmp(argv[1], "find") == 0) {
            if (argc < 3) {
                fprintf(stderr, "usage: %s find <pattern>\n",
                        GB_CLI_PREFIX);
                return 1;
            }
            return find_tools(argv[2]);
        }
        if (strcmp(argv[1], "--version") == 0 || strcmp(argv[1], "-V") == 0) {
            printf("%s %s\n", GB_CLI_PREFIX, GB_VERSION);
            return 0;
        }
        if (strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0 ||
            strcmp(argv[1], "help") == 0) {
            usage();
            return 0;
        }

        if (is_flow_verb(argv[1]))
            return run_flow_verb(argc - 1, argv + 1);

        /* an option before the verb (`gb -f flow.py plan`): the verb
         * is found further on and the order is said, instead of
         * blaming the option as a tool name. */
        if (argv[1][0] == '-') {
            int k;

            for (k = 2; k < argc; k++) {
                if (!is_flow_verb(argv[k]) && gb_tool_find(argv[k]) == NULL)
                    continue;
                fprintf(stderr, "%s: options follow the verb: %s %s",
                        GB_CLI_PREFIX, GB_CLI_PREFIX, argv[k]);
                for (i = 1; i < argc; i++) {
                    if (i != k) fprintf(stderr, " %s", argv[i]);
                }
                fputc('\n', stderr);
                return 1;
            }
            fprintf(stderr, "%s: no verb or tool named '%s'. try `%s help`.\n",
                    GB_CLI_PREFIX, argv[1], GB_CLI_PREFIX);
            return 1;
        }

        tool = gb_tool_find(argv[1]);
        if (tool != NULL) {
            if (strcmp(tool->name, "in") == 0 && wants_lineage(argc - 2, argv + 2))
                return run_lineage(argc - 2, argv + 2);
            return tool->run(argc - 1, argv + 1);
        }

        fprintf(stderr, "%s: no tool named '%s'. try `%s list`.\n",
                GB_CLI_PREFIX, argv[1], GB_CLI_PREFIX);
        return 1;
    }

    return usage();
}
