/* the srclocate tool: A point source and velocity fitted by grid search to the peak lags of one-sided pairs.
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

/* the grid search lives in the python package
 * (docs/specs/source-location-v1.md); this shim validates the call
 * against the registry and execs it. */
int gb_tool_srclocate(int argc, char **argv)
{
    return gbcli_python_tool("srclocate", "passive.srclocate", 0, argc, argv);
}
