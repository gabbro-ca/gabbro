/* convert: validate the call, then hand it to the python converter.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md
 */
#include "gbcli.h"
#include "tools.h"

/* the storage backends live in the python package (PLAN sect. 5.6:
 * pure python, a C fast path when a profile demands one), so this
 * tool is the registry's face on the io.convert module: it parses,
 * refuses what the registry refuses, prints the generated help, and
 * then execs the module through the same seam the flow verbs use. */
int gb_tool_convert(int argc, char **argv)
{
    return gbcli_python_tool("convert", "io.convert", 0, argc, argv);
}
