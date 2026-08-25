/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 */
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

static int usage(void)
{
    fprintf(stderr,
            "usage: %s <tool> [args]\n"
            "       %s<tool> [args]      (the same thing, via a symlink)\n"
            "\n"
            "  %s list              every tool and what it does\n"
            "  %s <tool> --help     usage for one tool\n"
            "  %s --version\n",
            GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX, GB_CLI_PREFIX,
            GB_CLI_PREFIX);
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
