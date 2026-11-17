# bridges to programs gabbro runs at arm's length: SPECFEM3D, SPECFEM2D and MTUQ.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
bridges to programs gabbro runs at arm's length: SPECFEM3D, SPECFEM2D
and MTUQ.

A bridge writes the files an outside program reads, runs that program
as a separate process from the user's own installation, and reads its
output back as RSF. Nothing of the outside program is linked,
vendored, bundled or imported (docs/design/dependency-policy.md, the
SPECFEM and MTUQ rows; ADR 0074, proposed).

- gabbro.bridge.specfem3d: SPECFEM3D Cartesian decks from RSF models,
  the mesher and solver runs, and the seismograms back as RSF Green's
  functions.
- gabbro.bridge.mtuq: those Green's functions as SAC for an MTUQ
  client, a moment-tensor driver run in its own environment, and its
  posterior on the lune back as RSF.
- gabbro.bridge.geodesy: the azimuths and UTM coordinates both need.
- gabbro.bridge.specfem2d: SPECFEM2D decks from RSF marine models, the
  mesher and solver runs, and the seismograms back as RSF gathers.

docs/specs/specfem3d-bridge-v1.md states every convention: frame,
axes, units, signs, time zero, and the driver contract;
docs/specs/specfem2d-bridge-v1.md states the 2-D bridge's.
'''
