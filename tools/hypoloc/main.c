/* the hypoloc tool: Absolute earthquake locations in 3D travel-time fields, from one start or several.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, November 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include "gbcli.h"
#include "tools.h"

/* the location lives in the python package (docs/specs/earthquake-location-v1.md);
 * this shim validates the call against the registry and execs it. */
int gb_tool_hypoloc(int argc, char **argv)
{
    return gbcli_python_tool("hypoloc", "passive.hypoloc", 0, argc, argv);
}
