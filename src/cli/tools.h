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
 * Phase 2 generates this table from the tool.toml files. until then it
 * is written out by hand, in the same order as PLAN.md sect. 5.4. */

typedef int (*gb_tool_fn)(int argc, char **argv);

typedef struct {
    const char *name;
    const char *summary;
    gb_tool_fn  run;
} gb_tool;

extern const gb_tool gb_tools[];
extern const int     gb_tool_count;

const gb_tool *gb_tool_find(const char *name);

int gb_tool_in    (int argc, char **argv);
int gb_tool_attr  (int argc, char **argv);
int gb_tool_disfil(int argc, char **argv);
int gb_tool_cp    (int argc, char **argv);
int gb_tool_dd    (int argc, char **argv);

#endif /* GB_TOOLS_H */
