/* each tool's build hash, from the table the build writes.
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
#ifndef BUILDHASH_H
#define BUILDHASH_H

/* the hash of what the named tool is built from, as 32 hex digits,
 * or NULL for a name the table does not hold. src/toolhash/toolhash.c
 * writes the table into the build folder (tool_hashes.c), and only
 * the core's launcher links it; see docs/design/per-tool-hash.md. */
const char *gb_tool_build_hash(const char *name);

#endif
