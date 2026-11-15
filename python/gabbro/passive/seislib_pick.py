# the two-station picker of seislib, translated onto numpy: velocity filter, zero crossings, kernel-density picking.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: derived from seislib (Fabrizio Magrini), MIT, see third_party/seislib/MANIFEST.toml
# Algorithm:  Magrini, Lauro, Kastle and Boschi (2022), Geophysical
#             Journal International 231(2):1011-1030,
#             doi:10.1093/gji/ggac236; after Kastle, Soomro, Weemstra,
#             Boschi and Meier (2016), Geophysical Journal International
#             207(3):1493-1512, doi:10.1093/gji/ggw341; the velocity
#             filter after Sadeghisorkhani and others (2018), Computers
#             and Geosciences 110:41-53.
# Notice:     the translation carries seislib's MIT notice beside the
#             Apache licence above, as REUSE.toml states for this file
#             and NOTICE records:
#             SPDX-FileCopyrightText: 2022 Fabrizio Magrini
#             SPDX-License-Identifier: MIT
#             Copyright (c) 2022 Fabrizio Magrini
#             Permission is hereby granted, free of charge, to any
#             person obtaining a copy of this software and associated
#             documentation files (the "Software"), to deal in the
#             Software without restriction, including without
#             limitation the rights to use, copy, modify, merge,
#             publish, distribute, sublicense, and/or sell copies of
#             the Software, and to permit persons to whom the Software
#             is furnished to do so, subject to the following
#             conditions: The above copyright notice and this
#             permission notice shall be included in all copies or
#             substantial portions of the Software. THE SOFTWARE IS
#             PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
#             OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
#             OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
#             NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
#             COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR
#             OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT
#             OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH
#             THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
'''
seislib.an's two-station picker, translated (docs/specs/two-station-v1.md
sect. 3, tier 2). Units are seislib's: distances in km, velocities in
km/s, frequencies in Hz; several of the picker's thresholds are
kilometre numbers and are kept as they are. scipy, obspy, and the
plotting are replaced or dropped: linear interpolation with
extrapolation, peak finding, the line fit, and the Bessel zeros are
numpy here; the cosine taper is a plain Tukey taper of our own.
seislib's horizontal_polarization branch (J0 - J2 for Love and radial
Rayleigh waves, after Kastle and others 2016) is carried since
November 2026 (ADR 0072), with the zeros of J0 - J2 found to 2e-8
(the Bessel evaluation's own accuracy) where seislib interpolates
them linearly on a grid of five points a zero, good there to 2e-3.
'''
import numpy as np


## ---- small replacements for the scipy and obspy calls -----------------

def interp_extrap(xp, yp):
    '''a callable like scipy's interp1d(..., fill_value="extrapolate"),
    linear inside and along the end segments outside.'''
    xp = np.asarray(xp, dtype='=f8')
    yp = np.asarray(yp, dtype='=f8')

    def f(x):
        x = np.asarray(x, dtype='=f8')
        y = np.interp(x, xp, yp)
        if len(xp) >= 2:
            lo = x < xp[0]
            hi = x > xp[-1]
            if np.any(lo):
                s = (yp[1] - yp[0]) / (xp[1] - xp[0])
                y = np.where(lo, yp[0] + s * (x - xp[0]), y)
            if np.any(hi):
                s = (yp[-1] - yp[-2]) / (xp[-1] - xp[-2])
                y = np.where(hi, yp[-1] + s * (x - xp[-1]), y)
        return y if y.ndim else float(y)
    return f


def find_peaks(y):
    '''indices of strict local maxima, as scipy.signal.find_peaks with
    no options: y[i-1] < y[i] and y[i] > y[i+1], plateaus at their
    midpoint.'''
    y = np.asarray(y, dtype='=f8')
    out = []
    i = 1
    n = len(y)
    while i < n - 1:
        if y[i - 1] < y[i]:
            j = i
            while j + 1 < n and y[j + 1] == y[i]:
                j += 1
            if j + 1 < n and y[j + 1] < y[i]:
                out.append((i + j) // 2)
            i = j + 1
        else:
            i += 1
    return np.array(out, dtype=int)


def running_mean(x, N):
    '''seislib.utils.running_mean: a moving average of odd width N with
    shrinking windows at the ends.'''
    x = np.asarray(x, dtype='=f8')
    if N % 2 == 0:
        N += 1
    idx0 = int((N - 1) / 2)
    runmean = np.zeros(len(x))
    cumsum = np.cumsum(np.insert(x, 0, 0))
    if idx0 > 0:
        runmean[idx0:-idx0] = (cumsum[N:] - cumsum[:-N]) / N
    else:
        runmean[:] = x
    for i in range(idx0):
        runmean[i] = np.mean(x[:2 * i + 1])
        runmean[-i - 1] = np.mean(x[-2 * i - 1:])
    return runmean


def linregress_slope(x, y):
    '''the slope of the least-squares line, scipy.stats.linregress's.'''
    x = np.asarray(x, dtype='=f8')
    y = np.asarray(y, dtype='=f8')
    xm, ym = x.mean(), y.mean()
    d = np.sum((x - xm) ** 2)
    return float(np.sum((x - xm) * (y - ym)) / d) if d > 0 else 0.0


def tukey_taper(n, p=0.05):
    '''a flat window of n samples with half-cosine ends, p of the
    length tapered in total (p/2 at each end); our own, not obspy's.'''
    w = np.ones(n)
    m = int(round(0.5 * p * n))
    if m > 0 and n > 1:
        ramp = 0.5 * (1.0 - np.cos(np.pi * np.arange(m) / m))
        w[:m] *= ramp
        w[n - m:] *= ramp[::-1]
    return w


def bessel_j0(x):
    '''J0 by its power series below 12 and Hankel's asymptotic form above.'''
    x = np.asarray(x, dtype='=f8')
    out = np.empty_like(x)
    small = np.abs(x) < 12.0
    xs = x[small]
    term = np.ones_like(xs)
    acc = np.ones_like(xs)
    q = -(xs * xs) / 4.0
    for k in range(1, 60):
        term = term * q / (k * k)
        acc = acc + term
    out[small] = acc
    xl = x[~small]
    p = np.ones_like(xl)
    qq = np.zeros_like(xl)
    a = 1.0
    for k in range(1, 6):
        a = a * (0.0 - (2 * k - 1) ** 2) / (k * 8.0)
        if k % 2 == 1:
            qq = qq + (-1) ** ((k - 1) // 2) * a / xl ** k
        else:
            p = p + (-1) ** (k // 2) * a / xl ** k
    out[~small] = np.sqrt(2.0 / (np.pi * xl)) * (
        p * np.cos(xl - np.pi / 4.0) - qq * np.sin(xl - np.pi / 4.0))
    return out


def bessel_j1(x):
    x = np.asarray(x, dtype='=f8')
    out = np.empty_like(x)
    small = np.abs(x) < 12.0
    xs = x[small]
    term = xs / 2.0
    acc = term.copy()
    q = -(xs * xs) / 4.0
    for k in range(1, 60):
        term = term * q / (k * (k + 1))
        acc = acc + term
    out[small] = acc
    xl = x[~small]
    p = np.ones_like(xl)
    qq = np.zeros_like(xl)
    a = 1.0
    for k in range(1, 6):
        a = a * (4.0 - (2 * k - 1) ** 2) / (k * 8.0)
        if k % 2 == 1:
            qq = qq + (-1) ** ((k - 1) // 2) * a / xl ** k
        else:
            p = p + (-1) ** (k // 2) * a / xl ** k
    out[~small] = np.sqrt(2.0 / (np.pi * xl)) * (
        p * np.cos(xl - 3 * np.pi / 4.0) - qq * np.sin(xl - 3 * np.pi / 4.0))
    return out


def j0_zeros(n):
    '''the first n zeros of J0: McMahon's expansion, then four Newton
    steps (J0' = -J1); within 1e-8 of scipy's.'''
    k = np.arange(1, n + 1, dtype='=f8')
    b = (k - 0.25) * np.pi
    z = b - 1.0 / (8 * b) + 124.0 / (3 * (8 * b) ** 3) \
        - 120928.0 / (15 * (8 * b) ** 5)
    for _ in range(4):
        z = z + bessel_j0(z) / bessel_j1(z)
    return z


def bessel_j02(x):
    '''J0 - J2 = 2 J0 - 2 J1 / x (the recurrence for J2), one at zero:
    the horizontal-polarization kernel of seislib, twice J1'.'''
    x = np.asarray(x, dtype='=f8')
    xs = np.where(x == 0.0, 1.0, x)
    return np.where(x == 0.0, 1.0, 2.0 * bessel_j0(x) - 2.0 * bessel_j1(x) / xs)


def j02_zeros(n):
    '''the first n positive zeros of J0 - J2: its sign changes on a grid
    0.05 apart, bracketing one zero each since they lie about pi apart,
    then 60 bisections; within 2e-8 of scipy's jnp_zeros(1, n), the
    accuracy of the Bessel evaluation the bisection runs on.'''
    x = np.arange(0.5, (n + 1) * np.pi + 1.0, 0.05)
    g = bessel_j02(x)
    i = np.flatnonzero(g[:-1] * g[1:] < 0)[:n]
    a, b, ga = x[i], x[i + 1], g[i]
    for _ in range(60):
        c = 0.5 * (a + b)
        gc = bessel_j02(c)
        left = ga * gc <= 0
        b = np.where(left, c, b)
        a = np.where(left, a, c)
        ga = np.where(left, ga, gc)
    return 0.5 * (a + b)


## ---- the three routines, translated ------------------------------------

def velocity_filter(freq, corr_spectrum, dist, cmin=1.0, cmax=5.0, p=0.05):
    '''seislib.an.velocity_filter: keep the lags between dist/cmax and
    dist/cmin of the cross-correlation, cosine ends, mirrored to the
    negative lags, and return the filtered spectrum.'''
    dt = 1 / (2 * freq[-1])
    idx_tmin = int((dist / cmax) / dt * (1 - p / 2))
    idx_tmax = int((dist / cmin) / dt * (1 + p / 2))
    tcorr = np.fft.irfft(corr_spectrum)
    vel_filt = np.zeros(len(tcorr))
    if idx_tmax > idx_tmin:
        win = tukey_taper(idx_tmax - idx_tmin, p=p)
        vel_filt[idx_tmin:idx_tmax] = win
        if idx_tmin == 0:
            vel_filt[-idx_tmax:] = win
        else:
            vel_filt[-idx_tmax:-idx_tmin] = win
    tcorr = tcorr * vel_filt
    return np.fft.rfft(tcorr)


def get_zero_crossings(freq, xcorr, dist, freqmin=0, freqmax=1, cmin=1,
                       cmax=5, horizontal_polarization=False, return_indexes=False):
    '''seislib.an.get_zero_crossings: rows (frequency, velocity[, branch]),
    the crossings matched to the zeros of J0, or of J0 - J2 under
    horizontal_polarization (Love and radial Rayleigh waves, Kastle
    and others 2016).'''
    def get_crossings(x, y):
        icross = np.flatnonzero(y[:-1] * y[1:] < 0)
        x_cross = x[icross]
        y_icross = y[icross]
        dx = x[icross + 1] - x_cross
        dy = y[icross + 1] - y_icross
        crossings = -y_icross * dx / dy + x_cross
        return crossings[y_icross < 0], crossings[y_icross > 0]

    ifreq = np.flatnonzero((freq >= freqmin) & (freq <= freqmax))
    freq = freq[ifreq]
    xcorr = np.real(xcorr)[ifreq]
    omega = 2 * np.pi * freq[-1]
    pos_crossings, neg_crossings = get_crossings(freq, xcorr)
    no_bessel_zeros = int(omega * dist / cmin / np.pi)
    j_zeros = (j02_zeros if horizontal_polarization else j0_zeros)(max(no_bessel_zeros, 2))
    pos_bessel_zeros = j_zeros[1::2]
    neg_bessel_zeros = j_zeros[0::2]
    crossings1, crossings2 = [], []
    for j, pcross in enumerate(pos_crossings):
        velocities = pcross * 2 * np.pi * dist / pos_bessel_zeros
        branch_indices = np.arange(len(velocities)) - j
        idx_valid = (velocities > cmin) * (velocities < cmax)
        crossings1.append(np.column_stack((np.full(idx_valid.sum(), pcross),
                                           velocities[idx_valid],
                                           branch_indices[idx_valid])))
    for j, ncross in enumerate(neg_crossings):
        velocities = ncross * 2 * np.pi * dist / neg_bessel_zeros
        branch_indices = np.arange(len(velocities)) - j
        idx_valid = (velocities > cmin) * (velocities < cmax)
        crossings2.append(np.column_stack((np.full(idx_valid.sum(), ncross),
                                           velocities[idx_valid],
                                           branch_indices[idx_valid])))
    crossings1 = np.vstack(crossings1) if crossings1 else np.zeros((0, 3))
    crossings2 = np.vstack(crossings2) if crossings2 else np.zeros((0, 3))
    if len(crossings1) and len(crossings2):
        teststd = []
        for j in range(-1, 2):
            testcross = np.vstack((crossings1[crossings1[:, 2] == 0],
                                   crossings2[crossings2[:, 2] + j == 0]))
            testcross = testcross[testcross[:, 0].argsort(), 1]
            teststd.append(np.std(np.diff(testcross)) if len(testcross) > 1 else np.inf)
        shift_index = int(np.argmin(teststd)) - 1
        crossings2[:, 2] += shift_index
    crossings = np.vstack((crossings1, crossings2))
    if len(crossings) == 0:
        return crossings if return_indexes else crossings[:, :2]
    crossings[:, 2] += np.abs(np.min(crossings[:, 2]))
    crossings = crossings[crossings[:, 0].argsort(kind='stable')]
    return crossings if return_indexes else crossings[:, :2]


def dv_cycle_jump(frequency, velocity, dist):
    return np.abs(velocity - 1. / (1. / (dist * frequency) + 1. / velocity))


def extract_dispcurve(frequencies, corr_spectrum, dist, ref_curve,
                      freqmin=0, freqmax=1, cmin=1, cmax=5, filt_width=3,
                      filt_height=1.0, x_step=None, pick_threshold=2,
                      horizontal_polarization=False):
    '''seislib.an.extract_dispcurve without plotting or manual picking:
    returns (crossings used, dispersion curve (k, 2)).'''

    def get_slope(picks, freq, x_step, reference_curve_func):
        npicks = np.max([3, int(3 / x_step)])
        slope_ref = ((reference_curve_func(freq + 0.02)
                      - reference_curve_func(freq - 0.02)) / 0.04)
        if len(picks) > npicks:
            arr = np.array(picks)[-npicks:]
            curveslope = linregress_slope(arr[:, 0], arr[:, 1])
        else:
            curveslope = slope_ref
        if len(picks) > 3:
            slope_history = np.diff(np.array(picks), axis=0)
            slope_history = slope_history[:, 1] / slope_history[:, 0]
            average_slope_change = np.mean(np.diff(slope_history[-10:]))
            slope_pred = np.mean(slope_history[-10:]) + average_slope_change
        else:
            slope_history = []
            slope_pred = slope_ref
        slope = 0.25 * slope_pred + 0.25 * curveslope + 0.5 * slope_ref
        if len(slope_history) > 3:
            if np.abs(slope) > np.mean(np.abs(slope_history[-3:])):
                slope = np.mean(slope_history[-3:])
        if slope > 0 or np.isnan(slope):
            slope = 0.
        return slope

    def get_zero_crossing_slopes(crossings, freq, reference_velocity, slope,
                                 width, reference_curve_func, dist, bad_freqs):
        crossfreq, uniqueidx = np.unique(crossings[:, 0], return_inverse=True)
        freq_idx = np.where(crossfreq == freq)[0]
        cross_idx = np.where(uniqueidx == freq_idx)[0]
        cross = crossings[cross_idx]
        fstep = reference_velocity / (2 * dist)
        dvcycle = dv_cycle_jump(freq, reference_velocity, dist)
        closest_idx = np.abs(cross[:, 1] - reference_velocity).argmin()
        vel = cross[closest_idx, 1]
        if np.abs(vel - reference_velocity) > 1.:
            return np.zeros(len(cross_idx)), cross_idx, reference_velocity, 0.
        best_slope = 0.
        cycle_count = (cross[:, 1] - vel) / dvcycle
        dvcycle1 = dv_cycle_jump(freq - width / 2. * fstep, reference_velocity, dist)
        dvcycle2 = dv_cycle_jump(freq + width / 2. * fstep, reference_velocity, dist)
        dv = ((vel + cycle_count * dvcycle2) - (vel + cycle_count * dvcycle1))
        cross_slopes = dv / (width * fstep) + best_slope
        maxslope = (dv_cycle_jump(freq, cross[:, 1], dist) / (3. * fstep))
        mod_idx = np.abs(cross_slopes) > np.abs(maxslope)
        cross_slopes[mod_idx] = maxslope[mod_idx] * np.sign(cross_slopes[mod_idx])
        cross_slopes[cross_slopes > 0] *= 0.5
        cross_slopes[closest_idx] = best_slope
        return cross_slopes, cross_idx, vel, best_slope

    def get_kernel(X, Y, freq, vel, slope, dist, fstep, filt_width, filt_height):
        width = fstep * filt_width
        freqax = np.unique(X[(X <= freq + width / 2.) * (X >= freq - width / 2.)])
        if len(freqax) < 2 or freqax[-1] <= freqax[0]:
            return np.empty((0,), dtype=int), np.empty((0,))
        factor = width / (freqax[-1] - freqax[0])
        xweights = np.abs(np.cos((freq - freqax) / (width / 2.) * np.pi / 2.))
        v_predicted = vel + slope * (freqax - freq)
        dv_cycle = dv_cycle_jump(freqax, vel, dist)
        dv_cycle[dv_cycle > 1] = 1.
        heights = dv_cycle * filt_height * xweights
        poly_weight_ind = np.empty((0,), dtype=int)
        poly_weights = np.empty((0,))
        for f_ind, f in enumerate(freqax):
            x_ind = np.where(X == f)[0]
            y = (Y[x_ind] - v_predicted[f_ind]) / (heights[f_ind] / 2.)
            y_ind = np.where(np.abs(y) < 1.)[0]
            yweights = np.zeros(len(y))
            yweights[y_ind] = np.cos(y * np.pi / 2.)[y_ind] * xweights[f_ind]
            poly_weight_ind = np.append(poly_weight_ind, x_ind)
            poly_weights = np.append(poly_weights, yweights)
        poly_weights *= (1 + factor) / 2.
        return poly_weight_ind, poly_weights

    def update_density_field(X, Y, density, crossings, fstep, filt_width,
                             filt_height, dist):
        for freq, vel, slope in crossings:
            ind, w = get_kernel(X, Y, freq, vel, slope, dist, fstep,
                                filt_width, filt_height)
            density[ind] += w
        return density

    def check_previous_picks(picks, picks_backup, frequency, slope, minvel,
                             maxvel, reference_curve_func, freqax_picks, dist):
        total_picks_jumped = 0
        no_test_picks = np.max([5, int(4 / x_step)])
        if len(picks_backup) > 1 and len(picks) >= 1:
            if (np.abs(picks_backup[-1][1] - picks[0][1]) >
                    dv_cycle_jump(picks[0][0], picks[0][1], dist)):
                picks = []
                return picks, picks_backup, slope, total_picks_jumped
        if len(picks) > no_test_picks:
            ref_dv = reference_curve_func(picks[-1][0]) - reference_curve_func(picks[-no_test_picks][0])
            pickarray = np.array(picks)
            slope_history = np.diff(pickarray, axis=0)
            slope_history = slope_history[:, 1] / slope_history[:, 0]
            testslope = np.mean(slope_history[-no_test_picks - 5:-no_test_picks + 1])
            testpicks = pickarray[-no_test_picks:]
            dfreq, dv, _ = testpicks[-1] - testpicks[0]
            dv_cycle = np.mean([dv_cycle_jump(testpicks[-1, 0], testpicks[-1, 1], dist),
                                dv_cycle_jump(testpicks[0, 0], testpicks[0, 1], dist)])
            allowed_vel_reduction = -0.6 * dv_cycle + np.min([
                testslope * (picks[-1][0] - picks[-no_test_picks][0]), ref_dv])
            allowed_vel_increase = 0.3 * dv_cycle + slope * (picks[-1][0] - picks[-no_test_picks][0])
            dv_max = np.max([np.max(pickarray[:, 1]) - np.min(pickarray[:, 1]),
                             np.abs(ref_dv), dv_cycle, (maxvel - minvel) / 4.])
            if dv < allowed_vel_reduction and dv < 0.:
                for i in range(int(no_test_picks / 3)):
                    picks.remove(picks[-1])
            elif (dv > allowed_vel_increase or dv > 0.2 * dv_max) and dv > 0.:
                for i in range(int(no_test_picks / 3)):
                    picks.remove(picks[-1])
        if len(picks) > 0:
            idx0 = np.where(picks[0][0] == freqax_picks)[0][0]
            idxpick = np.where(frequency == freqax_picks)[0][0]
            missing_indices = np.isin(freqax_picks[idx0:idxpick],
                                      np.array(picks)[:, 0], assume_unique=True,
                                      invert=True)
            total_picks_jumped = np.sum(missing_indices)
            if ((total_picks_jumped > no_test_picks) or
                    (total_picks_jumped > no_test_picks / 3. and len(picks) < no_test_picks) or
                    (total_picks_jumped >= 1 and len(picks) <= 1) or
                    (missing_indices[-int(np.ceil(no_test_picks / 1.5)):]).all()):
                if len(picks_backup) * 2 < len(picks):
                    picks_backup = picks[:-1]
                picks = []
                return picks, picks_backup, slope, total_picks_jumped
        return picks, picks_backup, slope, total_picks_jumped

    def pick_velocity(picks, frequency, densities, slope, x_step, minvel,
                      maxvel, dvcycle, reference_curve_func, pick_threshold,
                      no_start_picks=3):
        if len(picks) <= no_start_picks:
            pick_threshold *= 1.25
        velocities, weights = densities
        weights = running_mean(weights, 7)
        idxmax = find_peaks(weights)
        idxmax = idxmax[weights[idxmax] > 0.5 * np.max(weights)] if len(idxmax) else idxmax
        if len(idxmax) == 0:
            return picks
        if np.max(velocities[idxmax]) < 0.8 * reference_curve_func(frequency):
            return picks
        no_start_picks /= x_step
        if len(picks) >= no_start_picks:
            dv_ref = reference_curve_func(frequency) - reference_curve_func(picks[-1][0])
            dv_predicted = slope * (frequency - picks[-1][0])
            v_predicted = picks[-1][1] + dv_predicted
        elif len(picks) >= 1:
            dv_ref = reference_curve_func(frequency) - reference_curve_func(picks[-1][0])
            dv_predicted = 0.
            v_predicted = picks[-1][1] + dv_ref
        else:
            v_predicted = reference_curve_func(frequency)
        idxpick1 = idxmax[np.abs(velocities[idxmax] - v_predicted).argmin()]
        vpick = velocities[idxpick1]
        if len(idxmax) > 1:
            idxpick2 = idxmax[np.abs(velocities[idxmax] - v_predicted).argsort()[1]]
            vpick2 = velocities[idxpick2]
            if (np.abs((vpick2 - v_predicted) / (vpick - v_predicted + 1e-5)) < 1.5 or
                    np.abs(vpick2 - vpick) < 0.4 * dvcycle or
                    np.abs(vpick2 - vpick) > 2.5 * dvcycle):
                return picks
        maxamp = weights[idxpick1]
        idxmin = find_peaks(weights * -1)
        minamp1 = minamp2 = np.min(weights[(velocities > vpick - dvcycle) *
                                           (velocities < vpick + dvcycle)])
        if len(idxmin) > 0:
            if (idxpick1 > idxmin).all():
                minamp2 = weights[idxmin[-1]]
            elif (idxpick1 < idxmin).all():
                minamp1 = weights[idxmin[0]]
            else:
                minamp1 = weights[idxmin[idxmin > idxpick1][0]]
                minamp2 = weights[idxmin[idxmin < idxpick1][-1]]
        minamp = np.mean([minamp1, minamp2])
        if maxamp > pick_threshold * minamp and maxamp > 0.5 * np.max(weights):
            if len(picks) > 0:
                if (maxamp / np.mean(np.array(picks)[-int(4 / x_step):, 2]) < 0.5 and
                        len(picks) > no_start_picks):
                    return picks
                maximum_allowed_velocity_reduction = (-0.3 * dvcycle + np.min([dv_ref, dv_predicted]))
                maximum_allowed_velocity_increase = (0.05 * dvcycle + np.max([dv_ref, dv_predicted]))
                maximum_allowed_velocity_reduction = np.min([
                    -(maxvel - minvel) / 100., maximum_allowed_velocity_reduction])
                maximum_allowed_velocity_increase = np.max([
                    (maxvel - minvel) / 100., maximum_allowed_velocity_increase])
                if len(picks) <= no_start_picks and frequency < 1. / 30:
                    maximum_allowed_velocity_increase *= 0.05
                if vpick - picks[-1][1] < maximum_allowed_velocity_reduction:
                    return picks
                if vpick - picks[-1][1] > maximum_allowed_velocity_increase:
                    return picks
            else:
                if np.abs(v_predicted - vpick) / dvcycle > 0.45:
                    return picks
            picks.append([frequency, vpick, maxamp])
        return picks

    ## main
    zero_crossings = get_zero_crossings(frequencies, corr_spectrum, dist,
                                        freqmin=freqmin, freqmax=freqmax,
                                        cmin=cmin, cmax=cmax,
                                        horizontal_polarization=horizontal_polarization,
                                        return_indexes=True)
    if len(zero_crossings) < 3:
        return (zero_crossings[:, :2] if len(zero_crossings) else np.zeros((0, 2)),
                np.zeros((0, 3)))
    w_axis = np.unique(zero_crossings[:, 0])
    w_axis = w_axis[(np.min(ref_curve[:, 0]) < w_axis) * (w_axis < np.max(ref_curve[:, 0]))]
    if len(w_axis) < 3:
        return zero_crossings[:, :2], np.zeros((0, 3))
    maxfreq = np.max(w_axis)
    crossings = np.column_stack((zero_crossings[:, :2], np.zeros(len(zero_crossings))))
    reference_curve_func = interp_extrap(ref_curve[:, 0], ref_curve[:, 1])

    bad_quality = np.zeros(len(w_axis), dtype=bool)
    crossamps = np.zeros(len(w_axis))
    peakamps = np.zeros(len(w_axis))
    real_spec = np.real(corr_spectrum)
    for i in range(1, len(w_axis) - 1):
        idx = np.where((frequencies > w_axis[i - 1]) * (frequencies < w_axis[i + 1]))[0]
        if len(idx) == 0:
            bad_quality[i] = True
            continue
        maxpeak = np.abs(np.max(real_spec[idx]))
        minpeak = np.abs(np.min(real_spec[idx]))
        crossamps[i] = np.mean([maxpeak, minpeak])
        peakamps[i] = np.max([maxpeak, minpeak])
        peak_ratio = maxpeak / minpeak if maxpeak > minpeak else minpeak / maxpeak
        if not np.isfinite(peak_ratio) or peak_ratio > 3.:
            bad_quality[i] = True
    crossamps[0] = crossamps[1]
    crossamps[-1] = crossamps[-2]
    peakamps[0] = peakamps[1]
    peakamps[-1] = peakamps[-2]
    expected_fstep = reference_curve_func(w_axis[:-1] + np.diff(w_axis)) / (2 * dist)
    grid = np.append(w_axis[0], w_axis[0] + np.cumsum(expected_fstep))
    peakamps = np.interp(grid, w_axis, peakamps)
    peakamps = running_mean(peakamps, 7)
    peakamps = np.interp(w_axis, grid, peakamps)
    bad_quality[np.append(False, np.diff(w_axis) > 1.5 * expected_fstep)] = True
    bad_quality[crossamps < 0.5 * peakamps] = True
    for i in range(1, len(bad_quality) - 1):
        if bad_quality[i - 1] and bad_quality[i + 1]:
            bad_quality[i] = True

    freq_pick_start = w_axis[~bad_quality * (w_axis >= freqmin)]
    freq_pick_start = freq_pick_start[0] if len(freq_pick_start) > 1 else freqmin

    npts = 2
    f_max = np.max(ref_curve[:, 0])
    f_min = np.min(ref_curve[:, 0])
    while 1.05 ** npts * f_min <= f_max:
        npts += 1
    logspaced_frequencies = np.logspace(np.log10(f_min), np.log10(f_max), npts)
    dfl = np.abs(logspaced_frequencies[1] - logspaced_frequencies[0])
    n_round = 1 if dfl > 1 else int(np.abs(np.log10(dfl))) + 2
    logspaced_frequencies = np.around(logspaced_frequencies, n_round)
    valid_range = np.where((logspaced_frequencies > np.min(w_axis)) *
                           (logspaced_frequencies < np.max(w_axis)))[0]
    if len(valid_range) == 0:
        return zero_crossings[:, :2], np.zeros((0, 3))
    idx0 = valid_range[0]
    idx1 = np.min([valid_range[-1] + 2, len(logspaced_frequencies)])
    logspaced_frequencies = logspaced_frequencies[idx0:idx1]

    if x_step is None:
        inside = np.sum((ref_curve[:, 0] > np.min(w_axis)) * (ref_curve[:, 0] < np.max(w_axis)))
        x_step = np.around(len(w_axis) / max(inside, 1), 1)
        x_step = np.min([x_step, 0.9])
        x_step = np.max([x_step, 0.3])

    picks = []
    picks_backup = []
    X = np.array([])
    Y = np.array([])
    density = np.array([])
    sampling = 20
    slope = None
    cross_slope = None
    gridaxis = []
    freq = np.min(w_axis)
    while freq <= np.max(w_axis):
        gridaxis.append(freq)
        freq += x_step * reference_curve_func(freq) / (2 * dist)
    gridaxis = np.array(gridaxis)

    idx_gridpoints = 0
    idx_kernel = 0
    idx_pick = 0
    while idx_pick <= idx_gridpoints and idx_pick < len(gridaxis):
        freq_pick = gridaxis[idx_pick]
        if freq_pick > maxfreq:
            break
        while idx_kernel < len(w_axis):
            freq_kernel = w_axis[idx_kernel]
            fstep_kernel = reference_curve_func(freq_kernel) / (2 * dist)
            if freq_kernel > freq_pick + 0.6 * filt_width * fstep_kernel or freq_kernel > gridaxis[-1]:
                break
            if idx_kernel > 1 and maxfreq > w_axis[idx_kernel]:
                if ((w_axis[idx_kernel] - w_axis[idx_kernel - 1]) / fstep_kernel > 1.5 and
                        (w_axis[idx_kernel - 1] - w_axis[idx_kernel - 2]) / fstep_kernel > 1.5):
                    maxfreq = w_axis[idx_kernel]
            kernel_upper_boundary = freq_kernel + filt_width * fstep_kernel
            while idx_gridpoints < len(gridaxis):
                freq_gridpoints = gridaxis[idx_gridpoints]
                if freq_gridpoints > kernel_upper_boundary:
                    break
                if len(picks) > 3:
                    dv = dv_cycle_jump(freq_gridpoints, picks[-1][1], dist)
                    dy = np.min([0.05, dv / sampling])
                    lower_vlim = np.min([picks[-1][1] - 8 * dv,
                                         reference_curve_func(freq_gridpoints) - dv])
                    upper_vlim = np.max([picks[-1][1] + 2 * dv,
                                         reference_curve_func(freq_gridpoints) + dv])
                    Ypoints = np.arange(np.max((lower_vlim, cmin)), np.min((upper_vlim, cmax)), dy)
                else:
                    dv = dv_cycle_jump(freq_gridpoints, reference_curve_func(freq_gridpoints), dist)
                    dy = np.min([0.05, dv / sampling])
                    Ypoints = np.arange(cmin, cmax, dy)
                X = np.append(X, np.ones(len(Ypoints)) * freq_gridpoints)
                Y = np.append(Y, Ypoints)
                density = np.append(density, np.zeros(len(Ypoints)))
                idx_gridpoints += 1
            if len(picks) < 5:
                reference_velocity = reference_curve_func(freq_kernel)
            else:
                reference_velocity = (picks[-1][1] + np.mean([
                    slope * (freq_kernel - picks[-1][0]),
                    reference_curve_func(freq_kernel) - reference_curve_func(picks[-1][0])]))
            cross_slopes, cross_idx, cross_vel, cross_slope = get_zero_crossing_slopes(
                crossings, freq_kernel, reference_velocity, cross_slope, filt_width,
                reference_curve_func, dist, w_axis[bad_quality])
            crossings[cross_idx, 2] = cross_slopes
            if not bad_quality[idx_kernel]:
                density = update_density_field(X, Y, density, crossings[cross_idx],
                                               reference_velocity / (2 * dist),
                                               filt_width, filt_height, dist)
            idx_kernel += 1
        reference_velocity = reference_curve_func(freq_pick) if len(picks) < 3 else picks[-1][1]
        dv_cycle = dv_cycle_jump(freq_pick, reference_velocity, dist)
        slope = get_slope(picks, freq_pick, x_step, reference_curve_func)
        picks, picks_backup, slope, picks_jumped = check_previous_picks(
            picks, picks_backup, freq_pick, slope, cmin, cmax, reference_curve_func,
            gridaxis, dist)
        if len(picks) == 0 and picks_jumped > 0:
            idx_pick -= picks_jumped
            continue
        if len(picks) < 3:
            cross_freq = w_axis[np.abs(w_axis - freq_pick).argmin()]
            if (np.sum(crossings[:, 0] == cross_freq) > 20 or
                    (dv_cycle < np.max([reference_curve_func(w_axis[0]) - reference_velocity,
                                        (cmax - cmin) / 10.]))):
                break
        pick_density = (Y[freq_pick == X], density[freq_pick == X])
        if (freq_pick >= freq_pick_start and len(pick_density[0]) and
                not (bad_quality[np.abs(w_axis - freq_pick).argsort()][:2]).all()):
            picks = pick_velocity(picks, freq_pick, pick_density, slope, x_step,
                                  cmin, cmax, dv_cycle, reference_curve_func,
                                  pick_threshold)
        if len(picks) > 1:
            if np.sum(bad_quality[(w_axis <= freq_pick) * (w_axis >= picks[int(len(picks) / 2)][0])]) > 6:
                break
        idx_pick += 1

    if len(picks_backup) * 2 > len(picks):
        picks = picks_backup
    picks = np.array(picks)
    smooth_picks, smooth_picks_x, smooth_amp = [], [], []
    if (len(picks) > 3 and np.max(picks[:, 0]) - np.min(picks[:, 0]) >
            (np.max(w_axis) - np.min(w_axis)) / 8.):
        bad_pick_idx = []
        maxv = 0.
        for freq in w_axis:
            cross = crossings[freq == crossings[:, 0]]
            maxv = np.max(np.append(cross[:, 1], maxv))
            if maxv > np.max(picks[:, 1]):
                break
            bad_pick_idx.append(np.where((picks[:, 0] < freq) * (picks[:, 1] > maxv))[0])
        if len(bad_pick_idx) > 0:
            bad_pick_idx = np.unique(np.hstack(bad_pick_idx))
        picks_smoothed = np.delete(picks, bad_pick_idx, axis=0)
        if len(picks_smoothed) > 2:
            picks_smoothed[:, 1] = running_mean(
                picks_smoothed[:, 1], np.min([len(picks_smoothed), int(3 / x_step)]))
            picks_interpolated = np.interp(logspaced_frequencies, picks_smoothed[:, 0],
                                           picks_smoothed[:, 1], left=np.nan, right=np.nan)
            keep = ~np.isnan(picks_interpolated)
            smoothingpicks = picks_interpolated[keep]
            smooth_picks = running_mean(smoothingpicks, 7)[1:]
            smooth_picks_x = logspaced_frequencies[keep][1:]
            ## the pick's kernel-density amplitude rides the same path.
            ## it is already column 2 of picks (pick_velocity's maxamp,
            ## which the threshold test uses); upstream drops it here and
            ## two-station D6 asks for it back.
            amp_interpolated = np.interp(logspaced_frequencies, picks_smoothed[:, 0],
                                         picks_smoothed[:, 2], left=np.nan, right=np.nan)
            smooth_amp = running_mean(amp_interpolated[keep], 7)[1:]
    if len(smooth_picks) < len(logspaced_frequencies) / 5.:
        smooth_picks, smooth_picks_x, smooth_amp = [], [], []
    curve = (np.column_stack((smooth_picks_x, smooth_picks, smooth_amp))
             if len(smooth_picks) else np.zeros((0, 3)))
    return zero_crossings[:, :2], curve
