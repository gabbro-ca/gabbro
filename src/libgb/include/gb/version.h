/* the version: one number for the cli, the python package, and this library.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, November 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#ifndef GB_VERSION_H
#define GB_VERSION_H

/* the one source of the version (docs/versioning.md sect. 1): the
 * Makefile reads the string here, and scripts/check_version.py holds
 * the three numbers to it and the cmake and python copies to both. a
 * program built against libgb compares these at compile time; within
 * a major, a later minor or patch is a drop-in replacement. between
 * releases the string is the next release's with .dev0 on the end
 * (docs/versioning.md sect. 1), and the three numbers are the next
 * release's; scripts/set_version.py writes every copy. */
#define GB_VERSION_MAJOR 0
#define GB_VERSION_MINOR 2
#define GB_VERSION_PATCH 0
#define GB_VERSION       "0.2.0.dev0"

#endif
