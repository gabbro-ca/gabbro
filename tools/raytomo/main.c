/* the raytomo tool: Straight-ray phase-velocity tomography on a grid, one inversion per frequency.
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

/* the inversion lives in the python package (docs/specs/tomography-v1.md);
 * this shim validates the call against the registry and execs it. */
int gb_tool_raytomo(int argc, char **argv)
{
    return gbcli_python_tool("raytomo", "passive.raytomo", 0, argc, argv);
}
