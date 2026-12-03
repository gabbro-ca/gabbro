// window: keep a regular subset of every axis, by index or by coordinate.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/window/main.c and gbcli_axis_window in
// src/cli/gbcli.c.

use crate::fmt::snap;
use crate::axis::Axis;
use crate::{bail, Meta, Result};

const COORD_EPS: f64 = 1e-9;

/// What was asked of one axis. Indices are 0-based; a negative `f`
/// counts from the end. An explicit `f` or `n` wins over `min`/`max`.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct AxisSel {
    pub f: Option<i64>,
    pub j: Option<i64>,
    pub n: Option<i64>,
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

fn coord_index(ax: usize, key: &str, c: f64, a: &Axis, up: bool) -> Result<i64> {
    if a.d == 0.0 {
        bail!("{key}{ax}= on axis {ax}, whose d{ax}=0 gives no coordinate to select by; use f{ax}= and n{ax}=");
    }
    if c.is_nan() {
        bail!("{key}{ax}={c} is not a coordinate");
    }
    let t = (c - a.o) / a.d;
    if t.is_nan() {
        bail!("{key}{ax}={c} cannot be placed on axis {ax}");
    }
    let t = if up { (t - COORD_EPS).ceil() } else { (t + COORD_EPS).floor() };
    Ok(t.clamp(i32::MIN as f64, i32::MAX as f64) as i64)
}

/// Settle the window on axis `ax` (1-based) of an input axis `a`.
pub fn axis_window(ax: usize, a: &Axis, s: &AxisSel) -> Result<Win> {
    let n_in = a.n as i64;
    let mut last = n_in - 1;
    let j = s.j.unwrap_or(1);
    if j < 1 {
        bail!("j{ax}={j} must be positive");
    }
    let (lo_key, lo, hi_key, hi) = if a.d >= 0.0 {
        ("min", s.min, "max", s.max)
    } else {
        ("max", s.max, "min", s.min)
    };
    let mut f = 0i64;
    if let Some(given) = s.f {
        f = if given < 0 { given + n_in } else { given };
        if f < 0 || f >= n_in {
            bail!("f{ax}={given} outside the axis of {n_in}");
        }
    } else if let Some(c) = lo {
        let i = coord_index(ax, lo_key, c, a, true)?;
        if i > last {
            bail!("{lo_key}{ax} selects nothing on axis {ax}");
        }
        f = f.max(i);
    }
    let n = if let Some(n) = s.n {
        if n < 1 {
            bail!("n{ax}={n} must be positive");
        }
        if f + (n - 1) * j > last {
            bail!("n{ax}={n} wants more than the axis holds");
        }
        n
    } else {
        if let Some(c) = hi {
            let i = coord_index(ax, hi_key, c, a, false)?;
            if i < f {
                bail!("{hi_key}{ax} selects nothing on axis {ax}");
            }
            last = last.min(i);
        }
        // an empty axis keeps nothing (the C tool's truncating division
        // made this 1 and invented samples)
        if last < f {
            0
        } else {
            (last - f) / j + 1
        }
    };
    Ok(Win { f: f as usize, j: j as usize, n: n as usize })
}

/// The windows and output header of `gb window` on `m`: `sels` per axis
/// (missing ones keep everything), `rows` a gather on axis 1 in place of
/// its window, and squeeze moving length-1 axes behind the others.
pub fn window_meta(m: &Meta, sels: &[AxisSel], rows: Option<&[usize]>, squeeze_ones: bool) -> Result<(Vec<Win>, Meta)> {
    let nd = m.axes.len();
    if nd == 0 {
        bail!("a window needs at least one axis");
    }
    if let Some((i, _)) = sels.iter().enumerate().skip(nd).find(|(_, s)| !s.is_empty()) {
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
        wins[0] = Win { f: r[0], j: 1, n: r.len() };
    }
    let mut axes = window_axes(&m.axes, &wins);
    if squeeze_ones {
        axes = squeeze(axes);
    }
    Ok((wins, Meta { axes, ..m.clone() }))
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
            for c in trace[w.f * unit..].chunks_exact(unit).step_by(w.j).take(w.n) {
                out.extend_from_slice(c);
            }
            // the walk stops at the trace's end: a window past it would be short
            debug_assert_eq!(out.len() - before, w.n * unit, "window: picks past the trace");
        }
    }
}

/// The output axes of a window, before any squeeze.
pub fn window_axes(axes: &[Axis], wins: &[Win]) -> Vec<Axis> {
    axes.iter()
        .zip(wins)
        .map(|(a, w)| Axis {
            n: w.n as i32,
            o: snap(a.o + w.f as f64 * a.d),
            d: snap(a.d * w.j as f64),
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

/// The window applied to a binary of `esize`-byte elements with input
/// counts `nin` (axis 1 first). `rows`, when given, replaces axis 1's
/// window with a gather of those row indices.
pub fn window_bytes(src: &[u8], esize: usize, nin: &[usize], wins: &[Win], rows: Option<&[usize]>) -> Vec<u8> {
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

    #[test]
    fn index_and_coordinate_windows() {
        let a = Axis::new(10, 0.5, 1.0);
        let w = axis_window(1, &a, &AxisSel { f: Some(-3), ..Default::default() }).unwrap();
        assert_eq!(w, Win { f: 7, j: 1, n: 3 });
        let w = axis_window(1, &a, &AxisSel { min: Some(2.0), max: Some(3.0), ..Default::default() }).unwrap();
        assert_eq!(w, Win { f: 2, j: 1, n: 3 });
        assert!(axis_window(1, &a, &AxisSel { n: Some(11), ..Default::default() }).is_err());
        let empty = Axis::new(0, 1.0, 0.0);
        let w = axis_window(1, &empty, &AxisSel { j: Some(2), ..Default::default() }).unwrap();
        assert_eq!(w.n, 0);
    }

    #[test]
    fn bytes() {
        let src: Vec<u8> = (0..12u8).collect(); // n1=4, n2=3, esize 1
        let wins = [Win { f: 1, j: 2, n: 2 }, Win { f: 0, j: 2, n: 2 }];
        assert_eq!(window_bytes(&src, 1, &[4, 3], &wins, None), vec![1, 3, 9, 11]);
    }
}
