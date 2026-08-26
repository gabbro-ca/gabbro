/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 */
#ifndef GB_TOOLS_H
#define GB_TOOLS_H

/* one binary holds every tool and dispatches on argv[0], so that
 * <prefix>in and `<prefix> in` are the same code path and 120 tools do
 * not mean 120 copies of libc. see PLAN.md sect. 5.3.
 *
 * each tool declares its parameters once, in tools/<name>/tool.toml,
 * and scripts/codegen.py generates the tables (tools.c), the
 * prototypes (tools_decl.h), and the tool list for both build systems
 * from them. that one declaration is the source for the --describe
 * schema, the rejection of options a tool does not have, and the
 * knowledge of which options take no value. ci fails if the generated
 * files drift from the toml. */

typedef struct {
    const char *name;
    const char *type;       /* int, float, string, bool, or enum      */
    const char *def;        /* default as text; null when derived     */
    const char *doc;
} gb_param;

typedef int (*gb_tool_fn)(int argc, char **argv);

/* tagged, so that gbcli.h can forward-declare it without pulling this
 * header in and without the tag naming a different, incomplete type. */
typedef struct gb_tool {
    const char     *name;
    const char     *summary;
    const gb_param *params;
    int             nparams;
    int             open_params;    /* accepts keys it does not declare */
    gb_tool_fn      run;
} gb_tool;

extern const gb_tool gb_tools[];
extern const int     gb_tool_count;

const gb_tool  *gb_tool_find (const char *name);

/* a parameter of this tool, or of the universal set every tool
 * accepts. null when the name belongs to neither, which is how an
 * unknown option is detected rather than silently bound. */
const gb_param *gb_param_find(const gb_tool *tool, const char *name);

/* the options every tool accepts, per PLAN.md sect. 5.2. */
extern const gb_param gb_universal_params[];
extern const int      gb_universal_count;

#include "tools_decl.h"

#endif /* GB_TOOLS_H */
