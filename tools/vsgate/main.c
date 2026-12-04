/* the vsgate tool: two shear-velocity volumes compared at elevations, the gates of a joint inversion.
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

/* the comparison lives in the python package
 * (docs/specs/joint-vs-v1.md sect. 4); this shim validates the call
 * against the registry and execs it. */
int gb_tool_vsgate(int argc, char **argv)
{
    return gbcli_python_tool("vsgate", "passive.vsgate", 0, argc, argv);
}
