/* wiggle: validate the call, then hand it to the python plotter.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 * Updated October 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include "gbcli.h"
#include "tools.h"

/* see tools/grey/main.c: the plot tools share one python entry
 * point, named by the first argument. */
int gb_tool_wiggle(int argc, char **argv)
{
    return gbcli_python_tool("wiggle", "plot.cli", 1, argc, argv);
}
