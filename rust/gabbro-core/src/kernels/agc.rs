// agc: each sample scaled to a level over the rms of the box around it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/agc/main.c (its clipped box sums by prefix
// sums along each line, and its slide along the highest windowed axis).

use rayon::prelude::*;

use crate::{Real, Result};

/// The gain of a sample `x` whose box holds the squares summing to `ss`
/// over `cnt` samples: `x level / sqrt(ss / cnt)`, and zero where the box
/// holds only zeros (or a NaN).
#[inline]
fn gain(x: f64, ss: f64, cnt: f64, level: f64) -> f64 {
    if ss > 0.0 { x * level / (ss / cnt).sqrt() } else { 0.0 }
}

/// Automatic gain control over boxes of half-width `rect[k] - 1` on axis
/// k+1 of a cube of `counts`, clipped at the ends of each axis, to the
/// rms `level`. Everything is double; a float sample is widened on the
/// way in and narrowed once on the way out.
#[derive(Debug, Clone, PartialEq)]
pub struct Agc {
    counts: Vec<usize>,
    rect: Vec<usize>,
    level: f64,
    /// the highest axis (0-based) with a box wider than one sample
    top: usize,
    /// the box's count of samples on a slab, from boxing ones
    cnt: Vec<f64>,
}

impl Agc {
    /// The gain of a cube of `counts` (none empty) with the boxes `rect`
    /// (one an axis, each at least 1 and at least one above 1, none wider
    /// than its axis).
    pub fn new(counts: &[usize], rect: &[usize], level: f64) -> Agc {
        let top = rect.iter().rposition(|&r| r > 1).unwrap_or(0);
        let mut a = Agc { counts: counts.to_vec(), rect: rect.to_vec(), level, top, cnt: Vec::new() };
        let mut cnt = vec![1.0; a.slab()];
        a.box_block(&mut cnt, &mut Vec::new());
        a.cnt = cnt;
        a
    }

    /// The box is on axis 1 alone, so every trace is its own.
    pub fn along_1(&self) -> bool {
        self.top == 0
    }

    /// Samples of a slab, the block of the axes below the highest
    /// windowed one (a trace when that is axis 1).
    pub fn slab(&self) -> usize {
        self.counts[..self.top.max(1)].iter().product()
    }

    /// The axes a slab is boxed on in place: those below the highest
    /// windowed one, or axis 1 when that is it.
    fn nbox(&self) -> usize {
        self.top.max(1)
    }

    /// One slab's box sums on its own axes, in place, axis by axis: each
    /// line's clipped sums as differences of its prefix sums.
    fn box_block(&self, v: &mut [f64], pfx: &mut Vec<f64>) {
        let size = v.len();
        for ax in 0..self.nbox() {
            let r = self.rect[ax];
            if r == 1 {
                continue;
            }
            let n = self.counts[ax];
            let stride: usize = self.counts[..ax].iter().product();
            pfx.resize(n + 1, 0.0);
            for line in 0..size / n {
                let base = (line / stride) * stride * n + line % stride;
                pfx[0] = 0.0;
                for i in 0..n {
                    pfx[i + 1] = pfx[i] + v[base + i * stride];
                }
                for i in 0..n {
                    let lo = (i + 1).saturating_sub(r);
                    let hi = (i + r - 1).min(n - 1);
                    v[base + i * stride] = pfx[hi + 1] - pfx[lo];
                }
            }
        }
    }

    /// With the box on axis 1 alone: every trace of `v` in place.
    pub fn traces<T: Real>(&self, v: &mut [T]) {
        let n1 = self.slab();
        v.par_chunks_mut(n1).for_each_init(
            || (vec![0.0f64; n1], Vec::new()),
            |(ss, pfx), x| {
                for (s, &x) in ss.iter_mut().zip(x.iter()) {
                    let x: f64 = x.as_();
                    *s = x * x;
                }
                self.box_block(ss, pfx);
                for ((x, &s), &c) in x.iter_mut().zip(ss.iter()).zip(&self.cnt) {
                    *x = T::of_f64(gain(x.as_(), s, c, self.level));
                }
            },
        );
    }

    /// With a box on a slower axis: the cube a slab at a time, in order,
    /// `read` filling the next input slab and `write` taking the next
    /// output one. Along each line of the highest windowed axis the box
    /// sum is a difference of running prefix sums, so the last r slabs
    /// of input and 2r of prefix sums are held, and slab j goes out once
    /// the sums have reached r - 1 slabs past it: the sums the whole line
    /// gives, added in the same order.
    pub fn slide(&self, mut read: impl FnMut(&mut [f64]) -> Result<()>, mut write: impl FnMut(&[f64]) -> Result<()>) -> Result<()> {
        let slab = self.slab();
        let (nk, r) = (self.counts[self.top], self.rect[self.top]);
        let lines = self.counts.iter().product::<usize>() / (slab * nk);
        let mut xs = vec![0.0f64; r * slab];
        let mut ps = vec![0.0f64; 2 * r * slab];
        let mut pfx = Vec::new();
        let mut emit = |xs: &mut [f64], ps: &[f64], jo: usize| {
            let lo = (jo + 1).saturating_sub(r);
            let hi = (jo + r - 1).min(nk - 1);
            let x = &mut xs[(jo % r) * slab..][..slab];
            let up = &ps[((hi + 1) % (2 * r)) * slab..][..slab];
            let dn = &ps[(lo % (2 * r)) * slab..][..slab];
            let w = (hi - lo + 1) as f64;
            for (((x, &u), &d), &c) in x.iter_mut().zip(up).zip(dn).zip(&self.cnt) {
                *x = gain(*x, u - d, c * w, self.level);
            }
            write(x)
        };
        for _ in 0..lines {
            ps[..slab].fill(0.0);
            for j in 0..nk {
                let x = &mut xs[(j % r) * slab..][..slab];
                read(x)?;
                let (a, b) = ((j % (2 * r)) * slab, ((j + 1) % (2 * r)) * slab);
                let (prev, next) = if a < b {
                    let (lo, hi) = ps.split_at_mut(b);
                    (&lo[a..a + slab], &mut hi[..slab])
                } else {
                    let (lo, hi) = ps.split_at_mut(a);
                    (&hi[..slab], &mut lo[b..b + slab])
                };
                for (n, &x) in next.iter_mut().zip(x.iter()) {
                    *n = x * x;
                }
                self.box_block(next, &mut pfx);
                for (n, &p) in next.iter_mut().zip(prev) {
                    *n += p;
                }
                if j + 1 >= r {
                    emit(&mut xs, &ps, j + 1 - r)?;
                }
            }
            for j in nk + 1 - r..nk {
                emit(&mut xs, &ps, j)?;
            }
        }
        Ok(())
    }

    /// The whole cube `v` (with a box on a slower axis), its gain into a
    /// new array of the same type.
    pub fn whole<T: Real>(&self, v: &[T]) -> Result<Vec<T>> {
        let mut src = v.chunks_exact(self.slab());
        let mut out = Vec::with_capacity(v.len());
        self.slide(
            |x| {
                let s = src.next().expect("one slab for each read");
                x.iter_mut().zip(s).for_each(|(a, &b)| *a = b.as_());
                Ok(())
            },
            |x| {
                out.extend(x.iter().map(|&a| T::of_f64(a)));
                Ok(())
            },
        )?;
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// the gain straight from its definition: every sample over the rms
    /// of the samples within r - 1 of it on each axis, clipped at the ends
    fn brute(x: &[f64], counts: &[usize], rect: &[usize], level: f64) -> Vec<f64> {
        let total = x.len();
        let idx = |mut p: usize| {
            counts
                .iter()
                .map(|&n| {
                    let i = p % n;
                    p /= n;
                    i
                })
                .collect::<Vec<_>>()
        };
        (0..total)
            .map(|p| {
                let ip = idx(p);
                let (mut ss, mut cnt) = (0.0, 0.0);
                for (q, &xq) in x.iter().enumerate() {
                    let iq = idx(q);
                    if ip.iter().zip(&iq).zip(rect).all(|((&a, &b), &r)| a.abs_diff(b) < r) {
                        ss += xq * xq;
                        cnt += 1.0;
                    }
                }
                if ss > 0.0 { x[p] * level / (ss / cnt).sqrt() } else { 0.0 }
            })
            .collect()
    }

    #[test]
    fn a_lone_spike_is_raised_by_its_window() {
        let mut v = [0.0f32, 0.0, 1.0, 0.0, 0.0];
        Agc::new(&[5], &[2], 1.0).traces(&mut v);
        assert_eq!(v, [0.0, 0.0, 3.0f64.sqrt() as f32, 0.0, 0.0]);
    }

    #[test]
    fn traces_and_slides_match_the_definition() {
        let counts = [9, 6, 5];
        let x: Vec<f64> = (0..270).map(|k| if k % 17 < 3 { 0.0 } else { ((k * 7919) % 101) as f64 * 0.11 - 5.0 }).collect();
        for rect in [vec![3, 1, 1], vec![1, 2, 1], vec![4, 3, 1], vec![2, 1, 3], vec![1, 1, 2], vec![5, 3, 3]] {
            let a = Agc::new(&counts, &rect, 2.5);
            let got = if a.along_1() {
                let mut v = x.clone();
                a.traces(&mut v);
                v
            } else {
                a.whole(&x).unwrap()
            };
            for (g, w) in got.iter().zip(brute(&x, &counts, &rect, 2.5)) {
                assert!((g - w).abs() < 1e-12 * w.abs().max(1.0), "{rect:?}: {g} vs {w}");
            }
        }
    }

    #[test]
    fn zeros_stay_zero() {
        let a = Agc::new(&[10, 3], &[3, 2], 1.0);
        assert!(a.whole(&[0.0f32; 30]).unwrap().iter().all(|&v| v == 0.0));
    }
}
