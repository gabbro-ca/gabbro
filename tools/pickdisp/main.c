/* the pickdisp tool: Two-station phase-velocity curves from a correlation volume.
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

/* the picking lives in the python package (docs/specs/two-station-v1.md);
 * this shim validates the call against the registry and execs it. */
int gb_tool_pickdisp(int argc, char **argv)
{
    return gbcli_python_tool("pickdisp", "passive.pickdisp", 0, argc, argv);
}
