/* the launcher: argv[0] dispatch to a tool, list, doc, find, and the flow verbs.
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
#include <regex.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "gbcli.h"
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
    const gb_tool *tool = gb_tool_find(name);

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
        int            hit = regexec(&re, t->name, 0, NULL, 0) == 0 ||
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
 * the same seam. the launcher's whole job is to find the interpreter
 * and the package. */
static const char *const flow_verbs[] = { "plan", "why", "run", "clean",
                                          "status", "cancel", "resources",
                                          "lineage", "orphans" };

static int is_flow_verb(const char *name)
{
    size_t i;

    for (i = 0; i < sizeof flow_verbs / sizeof flow_verbs[0]; i++) {
        if (strcmp(name, flow_verbs[i]) == 0) return 1;
    }
    return 0;
}

/* the file argv[0] named: itself when it carries a slash, else the
 * first executable match on PATH, which is what execvp resolved. */
static const char *find_self(const char *argv0, char *buf, size_t n)
{
    const char *p    = getenv("PATH");
    size_t      alen = strlen(argv0);

    if (strchr(argv0, '/') != NULL || p == NULL) return argv0;
    for (;;) {
        const char *colon = strchr(p, ':');
        size_t      len   = (colon != NULL) ? (size_t)(colon - p)
                                            : strlen(p);

        /* explicit copies rather than snprintf: the length guard is
         * ours, and gcc's truncation analysis cannot see it. */
        if (len > 0 && len + alen + 2 <= n) {
            memcpy(buf, p, len);
            buf[len] = '/';
            memcpy(buf + len + 1, argv0, alen + 1);
            if (access(buf, X_OK) == 0) return buf;
        }
        if (colon == NULL) break;
        p = colon + 1;
    }
    return argv0;
}

/* prepend the package directory to PYTHONPATH so a clean checkout
 * works with nothing installed: $GB_PYTHONPATH wins, else walk up
 * from the binary's real location looking for the package in either
 * layout, <root>/python (a checkout) or <prefix>/lib/<name>/python
 * (make install, cmake --install). quietly does nothing when neither
 * is found; a pip-installed package serves. */
static void flow_pythonpath(const char *argv0)
{
    static char self[4096];
    static char root[4096];
    static char probe[4400];
    static char merged[8800];
    const char *pkg = getenv("GB_PYTHONPATH");
    const char *old = getenv("PYTHONPATH");
    int         depth;

    if (pkg == NULL || pkg[0] == '\0') {
        pkg = NULL;
        if (realpath(find_self(argv0, self, sizeof self), root) != NULL) {
            for (depth = 0; depth < 4; depth++) {
                char *slash = strrchr(root, '/');

                if (slash == NULL || slash == root) break;
                *slash = '\0';
                snprintf(probe, sizeof probe,
                         "%s/python/%s/flow/cli.py", root, GB_NAME);
                if (access(probe, R_OK) == 0) {
                    snprintf(probe, sizeof probe, "%s/python", root);
                    pkg = probe;
                    break;
                }
                snprintf(probe, sizeof probe,
                         "%s/lib/%s/python/%s/flow/cli.py",
                         root, GB_NAME, GB_NAME);
                if (access(probe, R_OK) == 0) {
                    snprintf(probe, sizeof probe, "%s/lib/%s/python",
                             root, GB_NAME);
                    pkg = probe;
                    break;
                }
            }
        }
        if (pkg == NULL) return;
    }
    if (old != NULL && old[0] != '\0')
        snprintf(merged, sizeof merged, "%s:%s", pkg, old);
    else
        snprintf(merged, sizeof merged, "%s", pkg);
    setenv("PYTHONPATH", merged, 1);
}

static int run_flow_verb(int argc, char **argv, const char *argv0)
{
    /* argv[0] is the verb; the python module receives it unchanged,
     * so exit codes and streams pass through untouched. */
    const char *py = getenv("GB_PYTHON");
    char        module[64];
    char      **pargs;
    int         i;

    if (py == NULL || py[0] == '\0') py = "python3";
    snprintf(module, sizeof module, "%s.flow.cli", GB_NAME);

    pargs = malloc(((size_t)argc + 5) * sizeof *pargs);
    if (pargs == NULL) {
        fprintf(stderr, "%s %s: out of memory\n", GB_CLI_PREFIX, argv[0]);
        return 127;
    }
    pargs[0] = (char *)py;
    pargs[1] = (char *)"-B";
    pargs[2] = (char *)"-m";
    pargs[3] = module;
    for (i = 0; i < argc; i++) pargs[4 + i] = argv[i];
    pargs[4 + argc] = NULL;

    /* the engine resolves pipeline tool names to binaries; the
     * launcher knows where its own tools live and what they are
     * called, so it says so. */
    {
        static char self[4096];
        static char bin[4096];

        if (realpath(find_self(argv0, self, sizeof self), bin) != NULL) {
            char *slash = strrchr(bin, '/');

            if (slash != NULL && slash != bin) {
                *slash = '\0';
                setenv("GB_BIN", bin, 1);
            }
        }
        setenv("GB_PREFIX", GB_CLI_PREFIX, 1);
    }

    flow_pythonpath(argv0);
    execvp(py, pargs);
    fprintf(stderr, "%s %s: cannot exec %s: the flow verbs need a "
            "python3 on PATH (or $GB_PYTHON)\n",
            GB_CLI_PREFIX, argv[0], py);
    free(pargs);
    return 127;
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

static int run_lineage(int argc, char **argv, const char *argv0)
{
    char **v = malloc(((size_t)argc + 2) * sizeof *v);
    int    i, rc;

    if (v == NULL) return 127;
    v[0] = (char *)"lineage";
    for (i = 0; i < argc; i++) v[i + 1] = argv[i];
    v[argc + 1] = NULL;
    rc = run_flow_verb(argc + 1, v, argv0);
    free(v);
    return rc;
}

static int usage(void)
{
    fprintf(stderr,
            "usage: %s <tool> [args]\n"
            "       %s<tool> [args]      (the same thing, via a symlink)\n"
            "\n"
            "  %s list              every tool and what it does\n"
            "  %s doc <tool>        a tool's --help text, on stdout\n"
            "  %s find <pattern>    search names, summaries, parameters\n"
            "  %s <tool> --help     usage for one tool\n"
            "  %s plan | why | run | clean | status | cancel | resources\n"
            "                       the flow verbs, on ./flow.py\n"
            "  %s lineage <file>    where a file came from, from its sidecars\n"
            "                       (also %sin --tree|--boxy|--dot <file>)\n"
            "  %s orphans           binaries under GB_DATAPATH whose header is gone\n"
            "  %s --version\n",
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX,
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX,
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX);
    return 1;
}

int main(int argc, char **argv)
{
    const char    *base = base_of(argv[0]);
    const size_t   plen = strlen(GB_CLI_PREFIX);
    const gb_tool *tool;

    /* argv[0] dispatch: <prefix>in resolves to the `in` tool. */
    if (strncmp(base, GB_CLI_PREFIX, plen) == 0 && base[plen] != '\0') {
        tool = gb_tool_find(base + plen);
        if (tool != NULL) {
            if (strcmp(tool->name, "in") == 0 && wants_lineage(argc - 1, argv + 1))
                return run_lineage(argc - 1, argv + 1, argv[0]);
            return tool->run(argc, argv);
        }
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
        if (strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0) {
            usage();
            return 0;
        }

        if (is_flow_verb(argv[1]))
            return run_flow_verb(argc - 1, argv + 1, argv[0]);

        tool = gb_tool_find(argv[1]);
        if (tool != NULL) {
            if (strcmp(tool->name, "in") == 0 && wants_lineage(argc - 2, argv + 2))
                return run_lineage(argc - 2, argv + 2, argv[0]);
            return tool->run(argc - 1, argv + 1);
        }

        fprintf(stderr, "%s: no tool named '%s'. try `%s list`.\n",
                GB_CLI_PREFIX, argv[1], GB_CLI_PREFIX);
        return 1;
    }

    return usage();
}
