/* the rayleigh tool: Rayleigh-wave phase and group velocity, ellipticity and the H/V peak of layered columns.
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

/* the kernel lives in the python package (docs/specs/joint-vs-v1.md);
 * this shim validates the call against the registry and execs it. */
int gb_tool_rayleigh(int argc, char **argv)
{
    return gbcli_python_tool("rayleigh", "passive.rayleigh", 0, argc, argv);
}
