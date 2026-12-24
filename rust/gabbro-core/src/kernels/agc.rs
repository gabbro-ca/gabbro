// agc: each sample scaled to a level over the rms of the box around it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/agc/main.c (its clipped boxes along each
// line, and its slide along the highest windowed axis); the box sums are
// blocked, as dip's and smooth's are, where C's are prefix sums.

use rayon::prelude::*;

use crate::kernels::dip::box_line;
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

/// The scratch of [`box_line`]: a line's prefix and suffix sums.
#[derive(Default)]
struct Lines {
    pre: Vec<f64>,
    suf: Vec<f64>,
}

impl Agc {
    /// The gain of a cube of `counts` (none empty) with the boxes `rect`
    /// (one an axis, each at least 1 and at least one above 1, none wider
    /// than its axis).
    pub fn new(counts: &[usize], rect: &[usize], level: f64) -> Agc {
        let top = rect.iter().rposition(|&r| r > 1).unwrap_or(0);
        let mut a = Agc { counts: counts.to_vec(), rect: rect.to_vec(), level, top, cnt: Vec::new() };
        let mut cnt = vec![1.0; a.slab()];
        a.box_block(&mut cnt, &mut Lines::default());
        a.cnt = cnt;
        a
    }

    /// The box is on axis 1 alone, so every trace is its own.
    pub fn along_1(&self) -> bool {
        self.top == 0
    }

    /// The axes of one line: up to the box's slowest axis.
    pub fn axes(&self) -> usize {
        self.top + 1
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
    /// line's clipped sums from the samples in each box alone (dip's
    /// blocked sums), so a NaN or a loud sample reaches only the boxes
    /// that hold it.
    fn box_block(&self, v: &mut [f64], lines: &mut Lines) {
        let size = v.len();
        for ax in 0..self.nbox() {
            let r = self.rect[ax];
            if r == 1 {
                continue;
            }
            let n = self.counts[ax];
            let stride: usize = self.counts[..ax].iter().product();
            lines.pre.resize(n, 0.0);
            lines.suf.resize(n, 0.0);
            for line in 0..size / n {
                let base = (line / stride) * stride * n + line % stride;
                box_line(v, base, stride, n, r, &mut lines.pre, &mut lines.suf);
            }
        }
    }

    /// With the box on axis 1 alone: every trace of `v` in place.
    pub fn traces<T: Real>(&self, v: &mut [T]) {
        let n1 = self.slab();
        v.par_chunks_mut(n1).for_each_init(
            || (vec![0.0f64; n1], Lines::default()),
            |(ss, lines), x| {
                for (s, &x) in ss.iter_mut().zip(x.iter()) {
                    let x: f64 = x.as_();
                    *s = x * x;
                }
                self.box_block(ss, lines);
                for ((x, &s), &c) in x.iter_mut().zip(ss.iter()).zip(&self.cnt) {
                    *x = T::of_f64(gain(x.as_(), s, c, self.level));
                }
            },
        );
    }

    /// With a box on a slower axis: the cube a slab at a time, in order,
    /// `read` filling the next input slab and `write` taking the next
    /// output one. Along each line of the highest windowed axis the box
    /// sums are blocked as on any line: blocks of w = 2r - 1 slabs, a box
    /// the suffix sums of the block its first slab is in plus the prefix
    /// sums of the next, so each adds the slabs in its own box alone. The
    /// last r slabs of input, w of sums and one of the running prefix are
    /// held, and slab j goes out once slab j + r - 1 is in. Slot k of the
    /// sums takes the block being read at its k-th slab once the block
    /// before has given its suffix there, and a whole block turns into
    /// its suffix sums in place.
    pub fn slide(&self, read: impl FnMut(&mut [f64]) -> Result<()>, write: impl FnMut(&[f64]) -> Result<()>) -> Result<()> {
        let lines = self.counts.iter().product::<usize>() / self.line();
        self.slide_lines(lines, read, write)
    }

    /// Samples in one line along the box's slowest axis: its slabs, every
    /// one of them.
    pub fn line(&self) -> usize {
        self.slab() * self.counts[self.top]
    }

    /// [`slide`](Agc::slide) over `lines` lines of it.
    fn slide_lines(
        &self,
        lines: usize,
        mut read: impl FnMut(&mut [f64]) -> Result<()>,
        mut write: impl FnMut(&[f64]) -> Result<()>,
    ) -> Result<()> {
        let slab = self.slab();
        let (nk, r) = (self.counts[self.top], self.rect[self.top]);
        let w = 2 * r - 1;
        let mut xs = vec![0.0f64; r * slab];
        let mut sums = vec![0.0f64; w * slab];
        let mut run = vec![0.0f64; slab];
        let mut scratch = Lines::default();
        // the suffix sums of the slots 0..len, the block before them
        // holding its own past len
        let suffix = |sums: &mut [f64], len: usize| {
            for k in (0..len - 1).rev() {
                let (here, next) = sums[k * slab..(k + 2) * slab].split_at_mut(slab);
                for (h, &n) in here.iter_mut().zip(next.iter()) {
                    *h += n;
                }
            }
        };
        // slab jo of a line whose slabs are in up to its box's last
        let mut emit = |xs: &mut [f64], sums: &[f64], run: &[f64], jo: usize| {
            let lo = (jo + 1).saturating_sub(r);
            let hi = (jo + r - 1).min(nk - 1);
            let x = &mut xs[(jo % r) * slab..][..slab];
            let suf = &sums[(lo % w) * slab..][..slab];
            let (two, head) = (lo / w != hi / w, lo.is_multiple_of(w));
            let span = (hi - lo + 1) as f64;
            for (((x, &s), &p), &c) in x.iter_mut().zip(suf).zip(run).zip(&self.cnt) {
                let ss = if two {
                    s + p
                } else if head {
                    p
                } else {
                    s
                };
                *x = gain(*x, ss, c * span, self.level);
            }
            write(x)
        };
        for _ in 0..lines {
            for j in 0..nk {
                let x = &mut xs[(j % r) * slab..][..slab];
                read(x)?;
                let k = j % w;
                let next = &mut sums[k * slab..][..slab];
                for (n, &x) in next.iter_mut().zip(x.iter()) {
                    *n = x * x;
                }
                self.box_block(next, &mut scratch);
                if k == 0 {
                    run.copy_from_slice(next);
                } else {
                    run.iter_mut().zip(next.iter()).for_each(|(p, &n)| *p += n);
                }
                if k == w - 1 {
                    suffix(&mut sums, w);
                }
                if j + 1 >= r {
                    emit(&mut xs, &sums, &run, j + 1 - r)?;
                }
            }
            // the last block, when short, gives its suffix sums now
            let len = nk - (nk - 1) / w * w;
            if len < w {
                suffix(&mut sums, len);
            }
            for j in nk + 1 - r..nk {
                emit(&mut xs, &sums, &run, j)?;
            }
        }
        Ok(())
    }

    /// Whole lines `v` of the cube (with a box on a slower axis), the
    /// whole cube or any run of them, their gain into a new array of the
    /// same type.
    pub fn whole<T: Real>(&self, v: &[T]) -> Result<Vec<T>> {
        let mut src = v.chunks_exact(self.slab());
        let mut out = Vec::with_capacity(v.len());
        self.slide_lines(
            v.len() / self.line(),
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
    fn a_nan_or_a_loud_stretch_reaches_only_the_boxes_that_hold_it() {
        // a nan, then 140 samples of 1e9 and quiet ones after them, along
        // axis 1 and along the slow axis of a slide (with a box inside
        // each slab too); every box without the nan or a loud sample
        // keeps its gain, and a box of ones is exactly the level
        let n = 200;
        let line: Vec<f64> = (0..n).map(|k| if k == 7 { f64::NAN } else if (20..160).contains(&k) { 1e9 } else { 1.0 }).collect();
        for (counts, rect, x) in [
            (vec![n, 2], vec![4, 1], line.iter().flat_map(|&v| [v]).chain(line.iter().map(|&v| -v)).collect::<Vec<_>>()),
            (vec![2, n], vec![1, 4], line.iter().flat_map(|&v| [v, -v]).collect()),
            (vec![3, n], vec![2, 5], line.iter().flat_map(|&v| [v, 1.0, 1.0]).collect()),
            (vec![2, 3, n], vec![2, 1, 3], line.iter().flat_map(|&v| [v; 6]).collect()),
        ] {
            let a = Agc::new(&counts, &rect, 1.0);
            let got = if a.along_1() {
                let mut v = x.clone();
                a.traces(&mut v);
                v
            } else {
                a.whole(&x).unwrap()
            };
            let want = brute(&x, &counts, &rect, 1.0);
            for (k, (g, w)) in got.iter().zip(&want).enumerate() {
                assert!((g - w).abs() <= 1e-12 * w.abs().max(1.0), "{rect:?} at {k}: {g} vs {w}");
            }
            let last = got.len() - got.len() / n;
            assert!(got[last..].iter().all(|&g| g.abs() == 1.0), "{rect:?}: {:?}", &got[last..]);
        }
    }

    #[test]
    fn zeros_stay_zero() {
        let a = Agc::new(&[10, 3], &[3, 2], 1.0);
        assert!(a.whole(&[0.0f32; 30]).unwrap().iter().all(|&v| v == 0.0));
    }
}
