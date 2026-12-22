// taper: the ends of chosen axes tapered with a raised cosine or a ramp.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/taper/main.c.

use std::f64::consts::PI;
use std::str::FromStr;

use crate::{Error, Real};

/// The shape of a taper.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Shape {
    /// sin^2(pi u / 2)
    #[default]
    Hann,
    /// u
    Linear,
}

impl Shape {
    pub const NAMES: [&'static str; 2] = ["hann", "linear"];
}

impl FromStr for Shape {
    type Err = Error;

    fn from_str(s: &str) -> crate::Result<Shape> {
        match s {
            "hann" => Ok(Shape::Hann),
            "linear" => Ok(Shape::Linear),
            _ => Err(Error::new(format!("--type={s} is not one of hann or linear"))),
        }
    }
}

/// The weight `i` samples in from an end, 0-based, of a taper of `len`:
/// u = (i + 1)/(len + 1), as u or sin^2(pi u / 2).
pub fn weight(shape: Shape, i: usize, len: usize) -> f64 {
    let u = (i + 1) as f64 / (len + 1) as f64;
    match shape {
        Shape::Linear => u,
        Shape::Hann => (PI * u / 2.0).sin() * (PI * u / 2.0).sin(),
    }
}

/// The taper of one axis of `n` samples: the weights of its end samples
/// (as many as the taper is long, at most `n`), and which ends it takes.
#[derive(Debug, Clone, PartialEq)]
struct AxisTaper {
    n: usize,
    w: Vec<f64>,
    beg: bool,
    end: bool,
}

impl AxisTaper {
    /// The factors sample `p` is multiplied by, in the C tool's order:
    /// its loop over i = 0..len takes the near end's sample i and then the
    /// far end's, so a sample in both tapers meets the one of the smaller
    /// i first.
    fn factors(&self, p: usize) -> [Option<f64>; 2] {
        let len = self.w.len();
        let q = self.n - 1 - p;
        let b = (self.beg && p < len).then(|| self.w[p]);
        let e = (self.end && q < len).then(|| self.w[q]);
        if p <= q { [b, e] } else { [e, b] }
    }

    /// The samples a taper reaches: the first `len` and the last `len`.
    fn reach(&self) -> impl Iterator<Item = usize> {
        let len = self.w.len();
        (0..len).chain(len.max(self.n - len)..self.n)
    }
}

/// Every factor of `fs` into `x` in turn, each product rounded to `T`
/// once, as the C tool stores one.
#[inline]
fn mul<T: Real>(x: &mut T, fs: [Option<f64>; 2]) {
    for w in fs.into_iter().flatten() {
        *x = T::of_f64(x.as_() * w);
    }
}

/// The taper of a cube of the given axis counts (axis 1 first).
#[derive(Debug, Clone, PartialEq)]
pub struct Taper {
    counts: Vec<usize>,
    axes: Vec<Option<AxisTaper>>,
}

impl Taper {
    /// `lens[k]` samples tapered at the ends of axis k+1 (0 or absent
    /// leaves it alone, and none is longer than its axis), at the near
    /// end with `beg` and the far end with `end`.
    pub fn new(shape: Shape, counts: &[usize], lens: &[usize], beg: bool, end: bool) -> Taper {
        let axes = counts
            .iter()
            .enumerate()
            .map(|(k, &n)| {
                let len = lens.get(k).copied().unwrap_or(0).min(n);
                (len > 0).then(|| AxisTaper { n, w: (0..len).map(|i| weight(shape, i, len)).collect(), beg, end })
            })
            .collect();
        Taper { counts: counts.to_vec(), axes }
    }

    /// The traces of `v` in place, `first` the index of its first among
    /// all of them. Each sample meets its factors in the order the C
    /// tool's passes over the whole cube give them: axis 1's, then axis
    /// 2's, and so on, the product rounded to `T` after each.
    pub fn apply<T: Real>(&self, v: &mut [T], first: usize) {
        let n1 = self.counts.first().copied().unwrap_or(1).max(1);
        for (k, tr) in v.chunks_exact_mut(n1).enumerate() {
            if let Some(Some(a)) = self.axes.first() {
                for p in a.reach() {
                    mul(&mut tr[p], a.factors(p));
                }
            }
            // the trace's index on each slower axis
            let mut rest = first + k;
            for (a, &n) in self.axes.iter().zip(&self.counts).skip(1) {
                let i = rest % n.max(1);
                rest /= n.max(1);
                let Some(a) = a else { continue };
                let fs = a.factors(i);
                if fs.iter().any(Option::is_some) {
                    tr.iter_mut().for_each(|x| mul(x, fs));
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// the C tool's passes, straight: each axis in turn over the whole
    /// cube, and on each line i = 0..len, the near end then the far end
    fn passes<T: Real>(v: &mut [T], counts: &[usize], lens: &[usize], shape: Shape, beg: bool, end: bool) {
        let total = v.len();
        for (ax, &len) in lens.iter().enumerate() {
            if len == 0 {
                continue;
            }
            let n = counts[ax];
            let w: Vec<f64> = (0..len).map(|i| weight(shape, i, len)).collect();
            let stride: usize = counts[..ax].iter().product();
            for line in 0..total / n {
                let base = (line / stride) * stride * n + line % stride;
                for (i, &wi) in w.iter().enumerate() {
                    let (lo, hi) = (base + i * stride, base + (n - 1 - i) * stride);
                    if beg {
                        v[lo] = T::of_f64(v[lo].as_() * wi);
                    }
                    if end {
                        v[hi] = T::of_f64(v[hi].as_() * wi);
                    }
                }
            }
        }
    }

    #[test]
    fn a_ramp_of_a_quarter_per_sample() {
        let mut v = [1.0f32; 7];
        Taper::new(Shape::Linear, &[7], &[3], true, true).apply(&mut v, 0);
        assert_eq!(v, [0.25, 0.5, 0.75, 1.0, 0.75, 0.5, 0.25]);
    }

    #[test]
    fn every_sample_meets_its_factors_in_the_order_c_gives_them() {
        let counts = [9, 4, 3];
        let x: Vec<f64> = (0..108).map(|k| ((k * 7919) % 101) as f64 * 0.37 - 17.0 + 1e-9).collect();
        for (lens, shape, beg, end) in [
            (vec![9, 4, 3], Shape::Hann, true, true),
            (vec![5, 0, 2], Shape::Linear, true, false),
            (vec![0, 3, 1], Shape::Hann, false, true),
            (vec![8, 2], Shape::Linear, true, true),
        ] {
            let t = Taper::new(shape, &counts, &lens, beg, end);
            let mut want: Vec<f32> = x.iter().map(|&v| v as f32).collect();
            passes(&mut want, &counts, &lens, shape, beg, end);
            // a block that starts part-way, as the pipeline hands them
            let mut got: Vec<f32> = x.iter().map(|&v| v as f32).collect();
            let (a, b) = got.split_at_mut(5 * 9);
            t.apply(a, 0);
            t.apply(b, 5);
            assert!(got.iter().zip(&want).all(|(g, w)| g.to_bits() == w.to_bits()), "{lens:?}");
            let mut want = x.clone();
            passes(&mut want, &counts, &lens, shape, beg, end);
            let mut got = x.clone();
            t.apply(&mut got, 0);
            assert!(got.iter().zip(&want).all(|(g, w)| g.to_bits() == w.to_bits()), "{lens:?} double");
        }
    }

    #[test]
    fn the_shape_by_name() {
        assert_eq!("linear".parse::<Shape>().unwrap(), Shape::Linear);
        assert_eq!("tukey".parse::<Shape>().unwrap_err().message(), "--type=tukey is not one of hann or linear");
        assert!((weight(Shape::Hann, 0, 1) - 0.5).abs() < 1e-15);
    }
}
