/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 */
#include <string.h>

#include "tools.h"

/* the parameter tables. Phase 2 generates this file from the tool.toml
 * files (PLAN.md sect. 5.1); the shape below is what that codegen has
 * to emit, which is why the tables live together rather than beside
 * each tool's implementation. */

const gb_param gb_universal_params[] = {
    { "input",   "string", NULL,    "read from this file instead of stdin"  },
    { "output",  "string", NULL,    "write to this file instead of stdout"  },
    { "out",     "string", NULL,    "same as output, in the older grammar"  },
    { "help",    "bool",   "false", "print usage and exit"                  },
    { "version", "bool",   "false", "print the tool version and exit"       },
    { "describe","bool",   "false", "print this schema as json and exit"    },
    { "verbose", "bool",   "false", "report more about what is happening"   },
};
const int gb_universal_count =
    (int)(sizeof gb_universal_params / sizeof gb_universal_params[0]);

static const gb_param params_in[] = {
    { "json", "bool", "false",
      "emit one json object per file instead of the text report" },
};

static const gb_param params_attr[] = {
    { "want", "enum", NULL,
      "print one statistic bare: rms, mean, norm, variance, stddev, "
      "min, max, nonzero, or total" },
    { "json", "bool", "false", "emit a json object instead" },
};

static const gb_param params_disfil[] = {
    { "number", "int", NULL,
      "values per line; 5 for real data, 3 for complex" },
    { "count",  "int", "0", "stop after this many elements; 0 means all" },
};

static const gb_param params_cp[] = {
    { NULL, NULL, NULL, NULL }      /* placeholder, see nparams below */
};

static const gb_param params_dd[] = {
    { "type",        "enum",   NULL, "float, complex, int, or uchar" },
    { "form",        "enum",   NULL, "native, ascii, or xdr"         },
    { "data_format", "string", NULL,
      "name the type and form together, e.g. xdr_float"              },
};

#define NP(a) (int)(sizeof (a) / sizeof (a)[0])

const gb_tool gb_tools[] = {
    { "in",     "Report the shape, format, and size of a file.",
      params_in,     NP(params_in),     gb_tool_in     },
    { "attr",   "Report statistics over the values in a file.",
      params_attr,   NP(params_attr),   gb_tool_attr   },
    { "disfil", "Print element values with their indices.",
      params_disfil, NP(params_disfil), gb_tool_disfil },
    { "cp",     "Copy a file, header and payload.",
      params_cp,     0,                 gb_tool_cp     },
    { "dd",     "Convert between element types and forms.",
      params_dd,     NP(params_dd),     gb_tool_dd     },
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

const gb_param *gb_param_find(const gb_tool *tool, const char *name)
{
    int i;

    if (name == NULL) return NULL;

    if (tool != NULL) {
        for (i = 0; i < tool->nparams; i++) {
            if (tool->params[i].name != NULL &&
                strcmp(tool->params[i].name, name) == 0)
                return &tool->params[i];
        }
    }
    for (i = 0; i < gb_universal_count; i++) {
        if (strcmp(gb_universal_params[i].name, name) == 0)
            return &gb_universal_params[i];
    }
    return NULL;
}
