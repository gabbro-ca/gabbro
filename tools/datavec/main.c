/* the datavec tool: The data vector of the joint inversion: eikonal and tomography phase agreed cell by cell, H/V peaks and array rows.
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

/* the work lives in the python package (docs/specs/data-vector-v1.md);
 * this shim validates the call against the registry and execs it. */
int gb_tool_datavec(int argc, char **argv)
{
    return gbcli_python_tool("datavec", "passive.datavec", 0, argc, argv);
}
