/* the noisesrc tool: The sources of a synthetic noise field: an annulus per seed and a local source.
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

/* the draw lives in the python package
 * (docs/specs/noise-synthetics-v1.md); this shim validates the call
 * against the registry and execs it. */
int gb_tool_noisesrc(int argc, char **argv)
{
    return gbcli_python_tool("noisesrc", "passive.noisesrc", 0, argc, argv);
}
