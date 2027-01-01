// cut: zero a regular subset of every axis, the complement of window.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/cut/main.c.

use crate::kernels::window::{AxisSel, Win, axis_window};
use crate::{Meta, Real, Result, bail};

/// What a cut erases: on each axis the samples window would keep, so an
/// element is zeroed only where every axis selects it.
#[derive(Debug, Clone, PartialEq)]
pub struct Cut {
    nin: Vec<usize>,
    wins: Vec<Win>,
}

impl Cut {
    /// The cut `sels` asks of `m` (axis 1 first; an axis not named is
    /// selected whole), settled and checked as window settles its own.
    pub fn new(m: &Meta, sels: &[AxisSel]) -> Result<Cut> {
        let nd = m.axes.len();
        if let Some((i, _)) = sels
            .iter()
            .enumerate()
            .skip(nd)
            .find(|(_, s)| !s.is_empty())
        {
            bail!("axis {} outside the input's {nd}", i + 1);
        }
        let none = AxisSel::default();
        let wins = m
            .axes
            .iter()
            .enumerate()
            .map(|(i, a)| axis_window(i + 1, a, sels.get(i).unwrap_or(&none)))
            .collect::<Result<_>>()?;
        Ok(Cut {
            nin: m.counts(),
            wins,
        })
    }

    /// Whether trace `g` (counting from 0 over axes 2..) is selected on
    /// every axis but the first.
    fn hits(&self, g: usize) -> bool {
        let mut rest = g;
        self.nin.iter().zip(&self.wins).skip(1).all(|(&n, w)| {
            let i = rest % n.max(1);
            rest /= n.max(1);
            i >= w.f && (i - w.f).is_multiple_of(w.j) && (i - w.f) / w.j < w.n
        })
    }

    /// The selected samples of axis 1 zeroed in each trace of `v` that
    /// is selected, `first` the index among all traces of its first.
    pub fn apply<T: Real>(&self, first: usize, v: &mut [T]) {
        let (Some(&n1), Some(w)) = (self.nin.first(), self.wins.first()) else {
            return;
        };
        if n1 == 0 {
            return;
        }
        assert!(v.len().is_multiple_of(n1), "a partial trace");
        for (t, trace) in v.chunks_exact_mut(n1).enumerate() {
            if self.hits(first + t) {
                for x in trace[w.f..].iter_mut().step_by(w.j).take(w.n) {
                    *x = T::zero();
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::num::NonZeroUsize;

    fn nz(n: usize) -> Option<NonZeroUsize> {
        NonZeroUsize::new(n)
    }

    #[test]
    fn zeroes_where_every_axis_selects() {
        let m = Meta::of_shape(&[6, 4]);
        let sels = [
            AxisSel {
                f: Some(1),
                j: nz(2),
                n: nz(2),
                ..AxisSel::default()
            },
            AxisSel {
                f: Some(1),
                n: nz(2),
                ..AxisSel::default()
            },
        ];
        let cut = Cut::new(&m, &sels).unwrap();
        let mut v: Vec<f32> = (1..=24).map(|x| x as f32).collect();
        cut.apply(0, &mut v);
        let mut want: Vec<f32> = (1..=24).map(|x| x as f32).collect();
        for t in 1..3 {
            for i in [1, 3] {
                want[t * 6 + i] = 0.0;
            }
        }
        assert_eq!(v, want);
    }

    #[test]
    fn a_block_counts_its_traces_from_first() {
        let m = Meta::of_shape(&[2, 3]);
        let cut = Cut::new(
            &m,
            &[
                AxisSel::default(),
                AxisSel {
                    f: Some(2),
                    ..AxisSel::default()
                },
            ],
        )
        .unwrap();
        let mut v = [1.0f64; 2];
        cut.apply(1, &mut v);
        assert_eq!(v, [1.0, 1.0]);
        cut.apply(2, &mut v);
        assert_eq!(v, [0.0, 0.0]);
    }

    #[test]
    fn an_axis_past_the_input_is_refused() {
        let m = Meta::of_shape(&[4]);
        let err = Cut::new(
            &m,
            &[
                AxisSel::default(),
                AxisSel {
                    n: nz(1),
                    ..AxisSel::default()
                },
            ],
        )
        .unwrap_err();
        assert_eq!(err.to_string(), "axis 2 outside the input's 1");
    }
}
