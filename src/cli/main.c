/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 */
#include <regex.h>
#include <stdio.h>
#include <string.h>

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

/* the parameter reference, straight from the registry the toml
 * generated: the machine-readable twin is --describe, the curated
 * shape and examples are the tool's own --help. */
static void param_rows(const gb_param *params, int nparams)
{
    int i;
    int w = 0;

    for (i = 0; i < nparams; i++) {
        int n;

        if (params[i].name == NULL) continue;
        n = (int)strlen(params[i].name);
        if (params[i].def != NULL) n += 1 + (int)strlen(params[i].def);
        if (n > w) w = n;
    }
    for (i = 0; i < nparams; i++) {
        char head[64];

        if (params[i].name == NULL) continue;
        if (params[i].def != NULL)
            snprintf(head, sizeof head, "%s=%s",
                     params[i].name, params[i].def);
        else
            snprintf(head, sizeof head, "%s", params[i].name);
        printf("  %-*s  [%s] %s\n", w, head, params[i].type,
               params[i].doc);
    }
}

static int doc_tool(const char *name)
{
    const gb_tool *tool = gb_tool_find(name);

    if (tool == NULL) {
        fprintf(stderr, "%s: no tool named '%s'. try `%s list`.\n",
                GB_CLI_PREFIX, name, GB_CLI_PREFIX);
        return 1;
    }
    printf("%s%s: %s\n", GB_CLI_PREFIX, tool->name, tool->summary);
    if (tool->nparams > 0 && tool->params[0].name != NULL) {
        printf("\nparameters:\n");
        param_rows(tool->params, tool->nparams);
    }
    if (tool->open_params)
        printf("\nany other key is accepted; %s%s --help says what "
               "they mean here.\n", GB_CLI_PREFIX, tool->name);
    printf("\nuniversal options:\n");
    param_rows(gb_universal_params, gb_universal_count);
    printf("\n`%s%s --help` shows usage and examples; `%s%s "
           "--describe` is this as json.\n",
           GB_CLI_PREFIX, tool->name, GB_CLI_PREFIX, tool->name);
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
                             regexec(&re, t->summary, 0, NULL, 0) == 0;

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

static int usage(void)
{
    fprintf(stderr,
            "usage: %s <tool> [args]\n"
            "       %s<tool> [args]      (the same thing, via a symlink)\n"
            "\n"
            "  %s list              every tool and what it does\n"
            "  %s doc <tool>        the parameter reference for one\n"
            "  %s find <pattern>    search names, summaries, parameters\n"
            "  %s <tool> --help     usage for one tool\n"
            "  %s --version\n",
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
        if (tool != NULL) return tool->run(argc, argv);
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

        tool = gb_tool_find(argv[1]);
        if (tool != NULL) return tool->run(argc - 1, argv + 1);

        fprintf(stderr, "%s: no tool named '%s'. try `%s list`.\n",
                GB_CLI_PREFIX, argv[1], GB_CLI_PREFIX);
        return 1;
    }

    return usage();
}
