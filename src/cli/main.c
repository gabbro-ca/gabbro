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
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

#include "buildhash.h"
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

/* doc is the tool's own --help: one renderer on stdout (gbcli_doc),
 * two entry points, so the pair cannot drift apart. */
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

/* how a tool matched a find: the lower, the nearer the tool is to
 * what was asked, and the earlier it is listed (issue #253). */
enum { BY_NAME_EXACT, BY_NAME, BY_SUMMARY, BY_PARAM, BY_DESCRIPTION, MISS };

static int matches(const regex_t *re, const char *text)
{
    return text != NULL && regexec(re, text, 0, NULL, 0) == 0;
}

static int find_rank(const regex_t *re, const char *pattern,
                     const gb_tool *t)
{
    char full[128];
    int  j;

    /* a name is searched as it is printed, prefix and all, so the word
     * a reader copies from this list finds its tool (issue #251). */
    snprintf(full, sizeof full, "%s%s", GB_CLI_PREFIX, t->name);
    if (strcasecmp(pattern, t->name) == 0 || strcasecmp(pattern, full) == 0)
        return BY_NAME_EXACT;
    if (matches(re, t->name) || matches(re, full)) return BY_NAME;
    if (matches(re, t->summary))                   return BY_SUMMARY;
    for (j = 0; j < t->nparams; j++)
        if (t->params[j].name != NULL &&
            (matches(re, t->params[j].name) || matches(re, t->params[j].doc)))
            return BY_PARAM;
    if (matches(re, t->description))               return BY_DESCRIPTION;
    return MISS;
}

/* the first line of the description that matches by itself; a match
 * that runs across a line break prints none. */
static void find_line(const regex_t *re, const char *text)
{
    char line[512];

    while (text != NULL && *text != '\0') {
        const char *nl  = strchr(text, '\n');
        size_t      len = nl ? (size_t)(nl - text) : strlen(text);

        if (len >= sizeof line) len = sizeof line - 1;
        memcpy(line, text, len);
        line[len] = '\0';
        if (matches(re, line)) {
            printf("  in the description: %s\n", line);
            return;
        }
        text = nl ? nl + 1 : NULL;
    }
}

/* gb find: the words joined by blanks are one case-insensitive
 * extended regular expression, matched against each tool's name,
 * summary, parameters and description. tools are listed by how they
 * matched, the name first; a parameter that matched prints its row
 * (an axis family once, as rect[1-9]=), a description its line. */
static int find_tools(int nword, char **words)
{
    regex_t re;
    char    pattern[1024];
    size_t  k = 0;
    int     rc, i, j, r, run, hits = 0;
    int    *rank;

    for (i = 0; i < nword; i++)
        k += (size_t)snprintf(pattern + k, k < sizeof pattern ?
                              sizeof pattern - k : 0, "%s%s",
                              i > 0 ? " " : "", words[i]);
    if (k >= sizeof pattern) {
        fprintf(stderr, "%s: the pattern is longer than %d characters\n",
                GB_CLI_PREFIX, (int)sizeof pattern - 1);
        return 2;
    }
    rc = regcomp(&re, pattern, REG_EXTENDED | REG_ICASE | REG_NOSUB);
    if (rc != 0) {
        char msg[128];

        regerror(rc, &re, msg, sizeof msg);
        fprintf(stderr, "%s: bad pattern '%s': %s\n",
                GB_CLI_PREFIX, pattern, msg);
        return 2;
    }
    rank = malloc((size_t)gb_tool_count * sizeof *rank);
    if (rank == NULL) {
        regfree(&re);
        fprintf(stderr, "%s: out of memory\n", GB_CLI_PREFIX);
        return 2;
    }
    for (i = 0; i < gb_tool_count; i++)
        rank[i] = find_rank(&re, pattern, &gb_tools[i]);

    for (r = BY_NAME_EXACT; r < MISS; r++) {
        for (i = 0; i < gb_tool_count; i++) {
            const gb_tool *t = &gb_tools[i];

            if (rank[i] != r) continue;
            hits++;
            printf("%s%-10s  %s\n", GB_CLI_PREFIX, t->name, t->summary);
            for (j = 0; j < t->nparams; j += run) {
                char head[64], doc[1024];
                int  m, hit = 0;

                if (t->params[j].name == NULL) { run = 1; continue; }
                run = gbcli_param_row(t, j, head, sizeof head,
                                      doc, sizeof doc);
                for (m = j; m < j + run && !hit; m++)
                    hit = matches(&re, t->params[m].name) ||
                          matches(&re, t->params[m].doc);
                if (hit) printf("  %s=  %s\n", head, doc);
            }
            if (r == BY_DESCRIPTION) find_line(&re, t->description);
        }
    }
    free(rank);
    regfree(&re);
    if (hits == 0)
        fprintf(stderr, "%s: no tool matches '%s'; the programs %s "
                "does not have are listed in "
                "docs/migrating/from-madagascar.md\n",
                GB_CLI_PREFIX, pattern, GB_NAME);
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
 * through untouched.
 * an interrupt is held from here on (issue #427): one that came
 * while python was starting ended in a traceback, of python's own
 * start or of an import, where nothing in the module could catch it.
 * the mask is kept across the exec, and the module lets the
 * interrupt in as the first act of its main, inside the try that
 * says it in a line (main of flow/cli.py). */
static int run_flow_verb(int argc, char **argv)
{
    sigset_t hold;

    sigemptyset(&hold);
    sigaddset(&hold, SIGINT);
    sigprocmask(SIG_BLOCK, &hold, NULL);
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

/* a tool, and then the one line it owes a user whose output was a
 * terminal: the binary held back, counted (gbcli_held_note). */
static int run_tool(const gb_tool *tool, int argc, char **argv)
{
    int rc = tool->run(argc, argv);

    gbcli_held_note(tool->name, rc);
    return rc;
}

/* the launcher's own usage. asked for (help, --help, -h) it is
 * output: on stdout at exit 0, as a tool's --help is (issue #257), so
 * a pipe to a pager pages it. as the answer to a bare call it is a
 * complaint: on stderr at exit 1, with nothing on stdout. */
static int usage(FILE *to)
{
    fprintf(to,
            "usage: %s <tool> [args]\n"
            "       %s<tool> [args]      (the same thing, via a symlink)\n"
            "\n"
            "  %s help              this text (also --help, -h)\n"
            "  %s list              every tool and what it does\n"
            "  %s doc <tool>        a tool's manual, on stdout: usage, inputs,\n"
            "                       parameters, examples and references\n"
            "  %s find <pattern>    search names, summaries, parameters and\n"
            "                       descriptions: the words are one extended\n"
            "                       regular expression, case ignored\n"
            "  %s <tool> --help     the same manual, from the tool itself\n"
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
    gbcli_build_hash = gb_tool_build_hash;

    /* a writer whose reader has gone is ended by SIGPIPE without a
     * word. a task of a slurm job starts with the signal ignored,
     * which no shell under it can undo, and the write then fails
     * with "Broken pipe" at exit 1: so the signal gets its default
     * action back here, and a pipeline reads the same inside a job
     * as outside one (issue #418). */
    signal(SIGPIPE, SIG_DFL);

    /* argv[0] dispatch: <prefix>in resolves to the `in` tool. a name
     * after no tool says so, rather than falling through to the
     * launcher and blaming argv[1]: it is a link left by a removed
     * tool, or the launcher of a tool tree outside the checkout that
     * was given a name with the prefix, and the message names both
     * (issue #308). */
    if (strncmp(base, GB_CLI_PREFIX, plen) == 0 && base[plen] != '\0') {
        tool = gb_tool_find(base + plen);
        if (tool != NULL) {
            if (strcmp(tool->name, "in") == 0 && wants_lineage(argc - 1, argv + 1))
                return run_lineage(argc - 1, argv + 1);
            return run_tool(tool, argc, argv);
        }
        fprintf(stderr, "%s: no tool named '%s': %s is a stale link, or a "
                "tool tree's launcher, whose name must not begin with %s. "
                "try `%s list`.\n", GB_CLI_PREFIX, base + plen, base,
                GB_CLI_PREFIX, GB_CLI_PREFIX);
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
                fprintf(stderr, "usage: %s find <pattern ...>\n",
                        GB_CLI_PREFIX);
                return 1;
            }
            return find_tools(argc - 2, argv + 2);
        }
        if (strcmp(argv[1], "--version") == 0 || strcmp(argv[1], "-V") == 0) {
            printf("%s %s\n", GB_CLI_PREFIX, GB_VERSION);
            return 0;
        }
        if (strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0 ||
            strcmp(argv[1], "help") == 0) {
            usage(stdout);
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
            return run_tool(tool, argc - 1, argv + 1);
        }

        fprintf(stderr, "%s: no tool named '%s'. try `%s list`.\n",
                GB_CLI_PREFIX, argv[1], GB_CLI_PREFIX);
        return 1;
    }

    return usage(stderr);
}
