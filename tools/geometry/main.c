/* the geometry tool: station and source coordinates from a table, a line fitted through the stations, and the distances between them.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include "gbcli.h"
#include "tools.h"

/* the work lives in the python package (python/gabbro/geometry.py),
 * which reads the tables and, with epsg=, projects through pyproj;
 * this shim validates the call against the registry and execs it. */
int gb_tool_geometry(int argc, char **argv)
{
    return gbcli_python_tool("geometry", "geometry", 0, argc, argv);
}
