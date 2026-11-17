# geodesy for the bridges: ellipsoidal azimuths and distances, and UTM.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  Vincenty (1975), Survey Review 23(176):88-93, the inverse
#             problem on the ellipsoid; Karney (2011), Journal of
#             Geodesy 85(8):475-485, Kruger's series for the transverse
#             Mercator projection to fourth order in n.
'''
geodesy for the bridges: ellipsoidal azimuths and distances, and UTM.

Two published methods on the WGS84 ellipsoid, numpy only, so that the
SPECFEM3D and MTUQ bridges place stations and rotate components
without pyproj or ObsPy:

- inverse(lat1, lon1, lat2, lon2): the distance and the azimuths
  between two points by the iteration of Vincenty (1975). The azimuth
  from a station toward a source is the angle the radial component
  of gabbro.bridge.specfem3d is rotated by.
- utm(lat, lon, zone): easting and northing in a UTM zone by Kruger's
  series as Karney (2011) states it, kept to fourth order in the
  third flattening n, which is well below a millimetre inside a zone.

    from gabbro.bridge import geodesy
    dist, az12, az21 = geodesy.inverse(19.42, -155.27, 19.40, -155.28)
    e, n = geodesy.utm(19.42, -155.27, zone=5)
'''
import math

import numpy as np

A_WGS84 = 6378137.0                 # [m] semi-major axis
F_WGS84 = 1.0 / 298.257223563       # flattening
K0_UTM  = 0.9996                    # scale on the central meridian
E0_UTM  = 500000.0                  # [m] false easting
N0_SOUTH = 10000000.0               # [m] false northing, southern zones


def inverse(lat1, lon1, lat2, lon2, a=A_WGS84, f=F_WGS84, tol=1e-12,
            itmax=200):
    '''
    Distance and azimuths between two points on the ellipsoid
    (Vincenty, 1975).

    Args:
        lat1, lon1 (float): [deg] the first point
        lat2, lon2 (float): [deg] the second point
        a          (float): [m] semi-major axis
        f          (float): flattening
        tol        (float): [rad] convergence of the longitude on the
                            auxiliary sphere
        itmax      (int)  : iterations before a nearly antipodal pair
                            is refused

    Returns:
        tuple: distance [m], azimuth at point 1 toward point 2 [deg,
        clockwise from north, 0 to 360], azimuth at point 2 toward
        point 1 [deg].
    '''
    b    = (1.0 - f) * a
    L    = math.radians(lon2 - lon1)
    u1   = math.atan((1.0 - f) * math.tan(math.radians(lat1)))
    u2   = math.atan((1.0 - f) * math.tan(math.radians(lat2)))
    su1, cu1 = math.sin(u1), math.cos(u1)
    su2, cu2 = math.sin(u2), math.cos(u2)
    lam  = L
    for _ in range(itmax):
        sl, cl = math.sin(lam), math.cos(lam)
        ss   = math.hypot(cu2 * sl, cu1 * su2 - su1 * cu2 * cl)
        if ss == 0.0:
            return 0.0, 0.0, 0.0
        cs   = su1 * su2 + cu1 * cu2 * cl
        sig  = math.atan2(ss, cs)
        sa   = cu1 * cu2 * sl / ss
        c2a  = 1.0 - sa * sa
        c2m  = cs - 2.0 * su1 * su2 / c2a if c2a != 0.0 else 0.0
        C    = f / 16.0 * c2a * (4.0 + f * (4.0 - 3.0 * c2a))
        prev = lam
        lam  = L + (1.0 - C) * f * sa * (
            sig + C * ss * (c2m + C * cs * (-1.0 + 2.0 * c2m * c2m)))
        if abs(lam - prev) < tol:
            break
    else:
        raise ValueError(f'the inverse problem did not converge between '
                         f'({lat1}, {lon1}) and ({lat2}, {lon2}); the '
                         f'points are nearly antipodal')
    u2s  = c2a * (a * a - b * b) / (b * b)
    A    = 1.0 + u2s / 16384.0 * (4096.0 + u2s * (-768.0 + u2s * (320.0 - 175.0 * u2s)))
    B    = u2s / 1024.0 * (256.0 + u2s * (-128.0 + u2s * (74.0 - 47.0 * u2s)))
    dsig = B * ss * (c2m + B / 4.0 * (cs * (-1.0 + 2.0 * c2m * c2m)
                     - B / 6.0 * c2m * (-3.0 + 4.0 * ss * ss) * (-3.0 + 4.0 * c2m * c2m)))
    dist = b * A * (sig - dsig)
    az12 = math.degrees(math.atan2(cu2 * sl, cu1 * su2 - su1 * cu2 * cl))
    az21 = math.degrees(math.atan2(cu1 * sl, -su1 * cu2 + cu1 * su2 * cl)) + 180.0
    return dist, az12 % 360.0, az21 % 360.0


def utm(lat, lon, zone, south=False, a=A_WGS84, f=F_WGS84):
    '''
    Easting and northing in a UTM zone (Kruger's series, Karney 2011,
    to fourth order in n).

    Args:
        lat   (float or array): [deg] latitude
        lon   (float or array): [deg] longitude
        zone  (int)           : the UTM zone, 1 to 60
        south (bool)          : a southern-hemisphere zone (false
                                northing 10,000 km)
        a     (float)         : [m] semi-major axis
        f     (float)         : flattening

    Returns:
        tuple: easting [m], northing [m], arrays shaped as the input.
    '''
    if not 1 <= int(zone) <= 60:
        raise ValueError(f'zone {zone} is not a UTM zone (1 to 60)')
    lat  = np.radians(np.asarray(lat, dtype=np.float64))
    lam  = np.radians(np.asarray(lon, dtype=np.float64) - (6.0 * int(zone) - 183.0))
    n    = f / (2.0 - f)
    big  = a / (1.0 + n) * (1.0 + n**2 / 4.0 + n**4 / 64.0)
    alp  = (n / 2.0 - 2.0 * n**2 / 3.0 + 5.0 * n**3 / 16.0 + 41.0 * n**4 / 180.0,
            13.0 * n**2 / 48.0 - 3.0 * n**3 / 5.0 + 557.0 * n**4 / 1440.0,
            61.0 * n**3 / 240.0 - 103.0 * n**4 / 140.0,
            49561.0 * n**4 / 161280.0)
    k    = 2.0 * math.sqrt(n) / (1.0 + n)
    ## the conformal latitude, through its tangent
    t    = np.sinh(np.arctanh(np.sin(lat)) - k * np.arctanh(k * np.sin(lat)))
    xi0  = np.arctan2(t, np.cos(lam))
    eta0 = np.arctanh(np.sin(lam) / np.sqrt(1.0 + t * t))
    xi   = xi0.copy()
    eta  = eta0.copy()
    for j, aj in enumerate(alp, start=1):
        xi  = xi + aj * np.sin(2 * j * xi0) * np.cosh(2 * j * eta0)
        eta = eta + aj * np.cos(2 * j * xi0) * np.sinh(2 * j * eta0)
    east  = E0_UTM + K0_UTM * big * eta
    north = (N0_SOUTH if south else 0.0) + K0_UTM * big * xi
    return east, north
