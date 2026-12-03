/* the GB_DATAPATH mirror's rule, apart from the writer that uses it.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Decision:   docs/adr/0013-binary-layout.md (the mirror, and its
 *             amendment of 2026-12-02).
 */
#ifndef GB_MIRROR_H
#define GB_MIRROR_H

#include <stddef.h>

/* where the binary of a header named base, in the resolved directory
 * dir, goes under the resolved root, the first rlen bytes of root
 * (ADR 0013): <root>/myhome<rest>/<base>@ for a directory under the
 * resolved home, <root><dir>/<base>@ for any other, except that a
 * directory outside the home whose first component is myhome, alone
 * or followed by underscores, takes one underscore more there
 * (/myhome/x goes to <root>/myhome_/x, /myhome_/x to
 * <root>/myhome__/x), so no two directories share a place on a root
 * that tells names apart as their own filesystem does (issue #174;
 * ADR 0013 says what a root that folds case does). a directory is
 * under the home when it is the home or has a slash after it, so a
 * home of / holds only /. home may be null (no passwd entry).
 * malloc'd, null when out of memory. the python writer states the
 * same rule (place, in the package's datapath module), and test_file.c
 * and tests/flow/test_recovery.py hold the two to one table. */
char *gb_mirror_path(const char *root, size_t rlen, const char *home,
                     const char *dir, const char *base);

#endif /* GB_MIRROR_H */
