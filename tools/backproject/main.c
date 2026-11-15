/* the backproject tool: Correlation envelopes stacked on a source grid at the lags a point source would produce.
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

/* the stack lives in the python package
 * (docs/specs/source-location-v1.md); this shim validates the call
 * against the registry and execs it. */
int gb_tool_backproject(int argc, char **argv)
{
    return gbcli_python_tool("backproject", "passive.backproject", 0, argc, argv);
}
