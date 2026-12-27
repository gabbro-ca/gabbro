// window: keep a regular subset of every axis, by index or by coordinate.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/window/main.c and gbcli_axis_window in
// src/cli/gbcli.c.

use std::num::NonZeroUsize;

use crate::axis::{Axis, snap, snap_sum};
use crate::{Meta, Result, bail};

/// How close to a sample, in samples, a coordinate counts as on it, at
/// the least. The rounding of `(c - o) / d` raises this (see
/// [`coord_index`]), never past `COORD_TOL_MAX`.
const COORD_EPS: f64 = 1e-9;
const COORD_ULPS: f64 = 4.0;
const COORD_TOL_MAX: f64 = 1e-2;

/// What was asked of one axis. Indices are 0-based; a negative `f`
/// counts from the end. An explicit `f` or `n` wins over `min`/`max`.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct AxisSel {
    pub f: Option<isize>,
    pub j: Option<NonZeroUsize>,
    pub n: Option<NonZeroUsize>,
    pub min: Option<f64>,
    pub max: Option<f64>,
}

impl AxisSel {
    pub fn is_empty(&self) -> bool {
        *self == AxisSel::default()
    }
}

/// One axis of a window: first index, stride, and samples kept.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Win {
    pub f: usize,
    pub j: usize,
    pub n: usize,
}

fn coord_index(ax: usize, key: &str, c: f64, a: &Axis, up: bool) -> Result<isize> {
    if a.d == 0.0 {
        bail!(
            "{key}{ax}= on axis {ax}, whose d{ax}=0 gives no coordinate to select by; use f{ax}= and n{ax}="
        );
    }
    if c.is_nan() {
        bail!("{key}{ax}={c} is not a coordinate");
    }
    let t = (c - a.o) / a.d;
    if t.is_nan() {
        bail!("{key}{ax}={c} cannot be placed on axis {ax}");
    }
    // c and o carry a rounding of their own size, which the division
    // scales by 1/d: far from zero on a fine axis (eastings in meters at a
    // millimeter, or late in a day of 250 Hz samples, main's #480) that is
    // far more than COORD_EPS of a sample. it is allowed for, but never
    // more than a hundredth of a sample (a NaN or infinite one too)
    let tol = COORD_ULPS * f64::EPSILON * c.abs().max(a.o.abs()) / a.d.abs();
    let tol = if tol <= COORD_TOL_MAX {
        tol.max(COORD_EPS)
    } else {
        COORD_TOL_MAX
    };
    let t = if up {
        (t - tol).ceil()
    } else {
        (t + tol).floor()
    };
    // `as` saturates a coordinate far off the axis to isize's range
    Ok(t as isize)
}

/// Settle the window on axis `ax` (1-based) of an input axis `a`.
pub fn axis_window(ax: usize, a: &Axis, s: &AxisSel) -> Result<Win> {
    let n_in = a.n;
    // the last index, signed since an empty axis has none (a header's
    // count fits an int, so the cast is exact)
    let last = n_in as isize - 1;
    let j = s.j.map_or(1, NonZeroUsize::get);
    let (lo_key, lo, hi_key, hi) = if a.d >= 0.0 {
        ("min", s.min, "max", s.max)
    } else {
        ("max", s.max, "min", s.min)
    };
    let mut f = 0usize;
    if let Some(given) = s.f {
        // a negative first index counts from the end
        let at = if given < 0 {
            n_in.checked_sub(given.unsigned_abs())
        } else {
            Some(given.unsigned_abs())
        };
        f = match at {
            Some(i) if i < n_in => i,
            _ => bail!("f{ax}={given} outside the axis of {n_in}"),
        };
    } else if let Some(c) = lo.filter(|_| !(a.d < 0.0 && s.n.is_some())) {
        // an explicit f or n wins over min or max whatever the sign of d
        // (main's #484): on d < 0, max sets the start, and n leaves it unread
        let i = coord_index(ax, lo_key, c, a, true)?;
        if i > last {
            bail!("{lo_key}{ax} selects nothing on axis {ax}");
        }
        f = i.max(0).unsigned_abs();
    }
    let n = if let Some(n) = s.n {
        let n = n.get();
        // the last index kept, f + (n - 1) j, without wrapping
        let end = (n - 1).checked_mul(j).and_then(|k| k.checked_add(f));
        if !end.is_some_and(|e| e < n_in) {
            bail!("n{ax}={n} wants more than the axis holds");
        }
        n
    } else {
        let mut last = last;
        // and on d < 0 min sets the end, which f leaves unread
        if let Some(c) = hi.filter(|_| !(a.d < 0.0 && s.f.is_some())) {
            let i = coord_index(ax, hi_key, c, a, false)?;
            if i < f as isize {
                bail!("{hi_key}{ax} selects nothing on axis {ax}");
            }
            last = last.min(i);
        }
        // an empty axis keeps nothing (the C tool's truncating division
        // made this 1 and invented samples)
        if last < f as isize {
            0
        } else {
            (last.unsigned_abs() - f) / j + 1
        }
    };
    Ok(Win { f, j, n })
}

/// The windows and output header of `gb window` on `m`: `sels` per axis
/// (missing ones keep everything), `rows` a gather on axis 1 in place of
/// its window, and squeeze moving length-1 axes behind the others.
pub fn window_meta(
    m: &Meta,
    sels: &[AxisSel],
    rows: Option<&[usize]>,
    squeeze_ones: bool,
) -> Result<(Vec<Win>, Meta)> {
    let nd = m.axes.len();
    if nd == 0 {
        bail!("a window needs at least one axis");
    }
    if let Some((i, _)) = sels
        .iter()
        .enumerate()
        .skip(nd)
        .find(|(_, s)| !s.is_empty())
    {
        bail!("axis {} outside the input's {nd}", i + 1);
    }
    let none = AxisSel::default();
    let mut wins = Vec::with_capacity(nd);
    for (i, a) in m.axes.iter().enumerate() {
        wins.push(axis_window(i + 1, a, sels.get(i).unwrap_or(&none))?);
    }
    if let Some(r) = rows {
        if r.is_empty() {
            bail!("--rows names nothing");
        }
        wins[0] = Win {
            f: r[0],
            j: 1,
            n: r.len(),
        };
    }
    let mut axes = window_axes(&m.axes, &wins);
    // the names key1..keyN belong to the rows of axis 1: a window of axis
    // 1 (or a gather by name) names the kept rows key1..keym in output
    // order, and where squeeze moves a single kept row behind the other
    // axes, axis 1 holds no rows and no name is written
    let moved = squeeze_ones && axes[0].n == 1 && axes[1..].iter().any(|a| a.n != 1);
    let w = &wins[0];
    let cut = rows.is_some() || w.f != 0 || w.j != 1 || w.n != m.axes[0].n;
    let mut meta = Meta {
        axes: Vec::new(),
        ..m.clone()
    };
    if (rows.is_some() || m.has_row_names()) && (cut || moved) {
        let kept: Vec<usize> = match rows {
            _ if moved => Vec::new(),
            Some(r) => r.to_vec(),
            None => (0..w.n).map(|k| w.f + k * w.j).collect(),
        };
        let names: Vec<_> = kept
            .iter()
            .map(|r| m.get(&format!("key{}", r + 1)).cloned())
            .collect();
        meta.rename_rows(&names);
    }
    if squeeze_ones {
        meta.move_axis_keys(&squeeze_map(&axes));
        axes = squeeze(axes);
    }
    meta.axes = axes;
    Ok((wins, meta))
}

/// The samples a window keeps from one trace of `unit`-wide elements,
/// appended to `out`: a contiguous run when the stride is 1, else every
/// j-th element walked as a chunk iterator, so a regular window checks
/// no index per sample. `rows` (named rows, any order) is a gather and
/// checks each one.
pub fn pick<T: Copy>(trace: &[T], unit: usize, w: &Win, rows: Option<&[usize]>, out: &mut Vec<T>) {
    match rows {
        Some(r) => {
            for &p in r {
                out.extend_from_slice(&trace[p * unit..(p + 1) * unit]);
            }
        }
        None if w.j == 1 => out.extend_from_slice(&trace[w.f * unit..(w.f + w.n) * unit]),
        None => {
            let before = out.len();
            for c in trace[w.f * unit..]
                .chunks_exact(unit)
                .step_by(w.j)
                .take(w.n)
            {
                out.extend_from_slice(c);
            }
            // the walk stops at the trace's end: a window past it would be short
            debug_assert_eq!(
                out.len() - before,
                w.n * unit,
                "window: picks past the trace"
            );
        }
    }
}

/// The output axes of a window, before any squeeze.
pub fn window_axes(axes: &[Axis], wins: &[Win]) -> Vec<Axis> {
    axes.iter()
        .zip(wins)
        .map(|(a, w)| Axis {
            n: w.n,
            // what the window does not change is written as it was read
            // (issue #294), and a derived origin is the decimal it names
            // (issue #268)
            o: if w.f == 0 {
                a.o
            } else {
                snap_sum(a.o, w.f as f64 * a.d)
            },
            d: if w.j == 1 {
                a.d
            } else {
                snap(a.d * w.j as f64)
            },
            ..a.clone()
        })
        .collect()
}

/// Length-1 axes moved behind the others, order otherwise kept; when
/// every axis is length 1 the first keeps its place.
pub fn squeeze(axes: Vec<Axis>) -> Vec<Axis> {
    let (mut keep, ones): (Vec<_>, Vec<_>) = axes.into_iter().partition(|a| a.n != 1);
    keep.extend(ones);
    keep
}

/// Where [`squeeze`] puts each axis (1-based, input order): the axes
/// kept first, numbered in order, then the length-1 ones.
pub fn squeeze_map(axes: &[Axis]) -> Vec<usize> {
    let kept = axes.iter().filter(|a| a.n != 1).count();
    let (mut k, mut o) = (0, kept);
    axes.iter()
        .map(|a| {
            let c = if a.n != 1 { &mut k } else { &mut o };
            *c += 1;
            *c
        })
        .collect()
}

/// The window applied to a binary of `esize`-byte elements with input
/// counts `nin` (axis 1 first). `rows`, when given, replaces axis 1's
/// window with a gather of those row indices.
pub fn window_bytes(
    src: &[u8],
    esize: usize,
    nin: &[usize],
    wins: &[Win],
    rows: Option<&[usize]>,
) -> Vec<u8> {
    let n1 = nin[0];
    let out_n1 = rows.map(|r| r.len()).unwrap_or(wins[0].n);
    let nout: usize = out_n1 * wins[1..].iter().map(|w| w.n).product::<usize>();
    let mut out = Vec::with_capacity(nout * esize);
    // every kept row of axes 2.., in output order
    let mut idx = vec![0usize; nin.len()];
    if nout == 0 {
        return out;
    }
    loop {
        let mut row = 0usize;
        let mut stride = 1usize;
        for ((w, &i), &n) in wins.iter().zip(&idx).zip(nin).skip(1) {
            row += (w.f + i * w.j) * stride;
            stride *= n;
        }
        let trace = &src[row * n1 * esize..(row + 1) * n1 * esize];
        pick(trace, esize, &wins[0], rows, &mut out);
        // odometer over axes 2..
        let mut ax = 1;
        loop {
            if ax == nin.len() {
                return out;
            }
            idx[ax] += 1;
            if idx[ax] < wins[ax].n {
                break;
            }
            idx[ax] = 0;
            ax += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn nz(n: usize) -> Option<NonZeroUsize> {
        NonZeroUsize::new(n)
    }

    #[test]
    fn a_squeeze_moves_the_keys_of_the_axes_it_moves() {
        let ax = |n| Axis {
            n,
            ..Axis::default()
        };
        assert_eq!(squeeze_map(&[ax(1), ax(4), ax(1), ax(3)]), [3, 1, 4, 2]);
        assert_eq!(squeeze_map(&[ax(1), ax(1)]), [1, 2]);
        let mut m = Meta {
            axes: vec![ax(5), ax(4)],
            ..Meta::default()
        };
        m.set("epoch2", "t").unwrap();
        m.set("coord1", "c.rsf").unwrap();
        let sels = [
            AxisSel {
                f: Some(2),
                n: nz(1),
                ..AxisSel::default()
            },
            AxisSel::default(),
        ];
        let (_, out) = window_meta(&m, &sels, None, true).unwrap();
        assert_eq!(out.get("epoch1").and_then(|v| v.as_str()), Some("t"));
        assert_eq!(out.get("coord2").and_then(|v| v.as_str()), Some("c.rsf"));
    }

    #[test]
    fn a_coordinate_on_a_sample_picks_it_far_from_the_origin() {
        // eastings in meters at a millimeter (and tenth of a millimeter)
        // spacing: (c - o) / d is off by more than 1e-9 of a sample
        for (o, d, lo, hi, f, last) in [
            (1e6, 0.001, 1000000.001, 1000000.004, 1, 4),
            (5e5, 0.01, 500000.02, 500000.05, 2, 5),
            (1e7, 0.1, 10000000.1, 10000000.3, 1, 3),
            (1e6, 1e-4, 1000000.0001, 1000000.0007, 1, 7),
        ] {
            let a = Axis {
                n: 100,
                d,
                o,
                ..Axis::default()
            };
            let w = axis_window(
                1,
                &a,
                &AxisSel {
                    min: Some(lo),
                    max: Some(hi),
                    ..AxisSel::default()
                },
            )
            .unwrap();
            assert_eq!((w.f, w.f + w.n - 1), (f, last), "o={o} d={d}");
        }
    }

    #[test]
    fn a_bound_on_a_sample_late_in_a_day_keeps_it() {
        // main's #480: the last 80 ms of a 250 Hz day, samples 5 and 10 on
        // 86388.02 and 86388.04
        let a = Axis {
            n: 20,
            d: 0.004,
            o: 86388.0,
            ..Axis::default()
        };
        let w = |min, max| {
            axis_window(
                1,
                &a,
                &AxisSel {
                    min,
                    max,
                    ..AxisSel::default()
                },
            )
            .unwrap()
        };
        assert_eq!(w(Some(86388.02), Some(86388.04)), Win { f: 5, j: 1, n: 6 });
        assert_eq!(w(None, Some(86388.04)), Win { f: 0, j: 1, n: 11 });
        assert_eq!(w(Some(86388.02), None), Win { f: 5, j: 1, n: 15 });
    }

    #[test]
    fn the_rounding_allowed_is_never_more_than_a_hundredth_of_a_sample() {
        // o = 1e11 at d = 1e-4: one step of a double near o is 0.15 of a
        // sample, which a bound one step past o lands on. the rounding of
        // doubles that size, uncapped, would be most of a sample and pull
        // the start back onto sample 0
        let o = 1e11;
        let a = Axis {
            n: 10,
            d: 1e-4,
            o,
            ..Axis::default()
        };
        let c = o + 1.52587890625e-5;
        let w = axis_window(
            1,
            &a,
            &AxisSel {
                min: Some(c),
                ..AxisSel::default()
            },
        )
        .unwrap();
        assert_eq!(w.f, 1);
    }

    #[test]
    fn f_or_n_wins_over_min_or_max_on_a_falling_axis() {
        // main's #484: on d < 0 max sets the start and min the end, so an
        // explicit n leaves max unread and an explicit f leaves min unread
        let a = Axis {
            n: 10,
            d: -1.0,
            o: 9.0,
            ..Axis::default()
        };
        let w = |s: AxisSel| axis_window(1, &a, &s).unwrap();
        assert_eq!(
            w(AxisSel {
                n: nz(3),
                max: Some(5.0),
                ..AxisSel::default()
            }),
            Win { f: 0, j: 1, n: 3 }
        );
        assert_eq!(
            w(AxisSel {
                f: Some(2),
                min: Some(5.0),
                ..AxisSel::default()
            }),
            Win { f: 2, j: 1, n: 8 }
        );
        // with neither f nor n, both bounds count
        assert_eq!(
            w(AxisSel {
                max: Some(5.0),
                min: Some(2.0),
                ..AxisSel::default()
            }),
            Win { f: 4, j: 1, n: 4 }
        );
    }

    #[test]
    fn index_and_coordinate_windows() {
        let a = Axis::new(10, 0.5, 1.0);
        let w = axis_window(
            1,
            &a,
            &AxisSel {
                f: Some(-3),
                ..Default::default()
            },
        )
        .unwrap();
        assert_eq!(w, Win { f: 7, j: 1, n: 3 });
        let w = axis_window(
            1,
            &a,
            &AxisSel {
                min: Some(2.0),
                max: Some(3.0),
                ..Default::default()
            },
        )
        .unwrap();
        assert_eq!(w, Win { f: 2, j: 1, n: 3 });
        assert!(
            axis_window(
                1,
                &a,
                &AxisSel {
                    n: nz(11),
                    ..Default::default()
                }
            )
            .is_err()
        );
        let empty = Axis::new(0, 1.0, 0.0);
        let w = axis_window(
            1,
            &empty,
            &AxisSel {
                j: nz(2),
                ..Default::default()
            },
        )
        .unwrap();
        assert_eq!(w.n, 0);
    }

    #[test]
    fn counts_too_big_to_index_are_refused_not_wrapped() {
        let a = Axis::new(10, 1.0, 0.0);
        // (n - 1) j would wrap a usize, and f past either end is outside
        assert!(
            axis_window(
                1,
                &a,
                &AxisSel {
                    n: nz(usize::MAX),
                    j: nz(2),
                    ..Default::default()
                }
            )
            .is_err()
        );
        assert!(
            axis_window(
                1,
                &a,
                &AxisSel {
                    n: nz(2),
                    j: nz(usize::MAX),
                    ..Default::default()
                }
            )
            .is_err()
        );
        assert!(
            axis_window(
                1,
                &a,
                &AxisSel {
                    f: Some(isize::MIN),
                    ..Default::default()
                }
            )
            .is_err()
        );
        assert!(
            axis_window(
                1,
                &a,
                &AxisSel {
                    f: Some(-11),
                    ..Default::default()
                }
            )
            .is_err()
        );
        assert_eq!(
            axis_window(
                1,
                &a,
                &AxisSel {
                    f: Some(-10),
                    ..Default::default()
                }
            )
            .unwrap()
            .f,
            0
        );
    }

    #[test]
    fn bytes() {
        let src: Vec<u8> = (0..12u8).collect(); // n1=4, n2=3, esize 1
        let wins = [Win { f: 1, j: 2, n: 2 }, Win { f: 0, j: 2, n: 2 }];
        assert_eq!(
            window_bytes(&src, 1, &[4, 3], &wins, None),
            vec![1, 3, 9, 11]
        );
    }
}
