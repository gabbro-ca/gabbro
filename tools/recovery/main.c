/* the recovery tool: The anomaly of a recovered field in disks against a ring, and the share of the true anomaly it holds.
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

/* the metric lives in the python package
 * (docs/specs/noise-synthetics-v1.md); this shim validates the call
 * against the registry and execs it. */
int gb_tool_recovery(int argc, char **argv)
{
    return gbcli_python_tool("recovery", "passive.recovery", 0, argc, argv);
}
