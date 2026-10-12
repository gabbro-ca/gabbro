/* grey: validate the call, then hand it to the python plotter.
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

/* the drawing lives in the python package's plot module (PLAN sect.
 * 5.7: graphics is matplotlib's problem, not ours); the three plot
 * tools share one python entry point, which receives the tool name
 * as its first argument. */
int gb_tool_grey(int argc, char **argv)
{
    return gbcli_python_tool("grey", "plot.cli", 1, argc, argv);
}
