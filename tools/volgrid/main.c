/* the volgrid tool: a field of a joint inversion's cells gridded and hung from the ground, on samples of elevation.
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

/* the gridding lives in the python package
 * (docs/specs/joint-vs-v1.md sect. 4); this shim validates the call
 * against the registry and execs it. */
int gb_tool_volgrid(int argc, char **argv)
{
    return gbcli_python_tool("volgrid", "passive.volgrid", 0, argc, argv);
}
