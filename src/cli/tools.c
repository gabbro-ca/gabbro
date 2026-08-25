/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 */
#include <string.h>

#include "tools.h"

const gb_tool gb_tools[] = {
    { "in",     "Report the shape, format, and size of a file.", gb_tool_in     },
    { "attr",   "Report statistics over the values in a file.",  gb_tool_attr   },
    { "disfil", "Print element values with their indices.",      gb_tool_disfil },
    { "cp",     "Copy a file, header and payload.",              gb_tool_cp     },
    { "dd",     "Convert between element types and forms.",      gb_tool_dd     }
};

const int gb_tool_count = (int)(sizeof gb_tools / sizeof gb_tools[0]);

const gb_tool *gb_tool_find(const char *name)
{
    int i;

    if (name == NULL) return NULL;
    for (i = 0; i < gb_tool_count; i++) {
        if (strcmp(gb_tools[i].name, name) == 0) return &gb_tools[i];
    }
    return NULL;
}
