// agc: each sample scaled to a level over the rms of the box around it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/agc/main.c (its clipped boxes along each
// line, and its slide along the highest windowed axis); the box sums are
// blocked, as dip's and smooth's are, where C's are prefix sums.

use rayon::prelude::*;

use crate::kernels::dip::box_line;
use crate::kernels::squares;
use crate::{Dtype, Real, Result};

/// The gain of a sample `x` whose box holds the squares summing to
/// `c^2 s` over `cnt` samples: `x level / (c sqrt(s / cnt))`, and zero
/// where the box holds only zeros (or a NaN).
#[inline]
fn gain(x: f64, (c, s): (f64, f64), cnt: f64, level: f64) -> f64 {
    if s > 0.0 {
        x * level / (c * (s / cnt).sqrt())
    } else {
        0.0
    }
}

/// The parts the squares are summed in: the plain squares alone, or for
/// double data the three of [`squares::square`], so a box of samples past
/// 2^486 or below 2^-511 neither overflows nor underflows (a float
/// sample's square always fits). Double data takes the three only where
/// a trace, or a line of a slide from that slab on, holds such a sample.
fn nparts<T: Real>() -> usize {
    let top: f64 = T::max_value().as_();
    if (top * top).is_finite() { 1 } else { 3 }
}

/// Sample `x`'s share of part `p` of `np`.
#[inline]
fn share(x: f64, p: usize, np: usize) -> f64 {
    if np == 1 {
        return x * x;
    }
    let (q, s) = squares::square(x);
    if q == p { s } else { 0.0 }
}

/// A box's sum `at` of each part, joined.
#[inline]
fn joined(np: usize, at: impl Fn(usize) -> f64) -> (f64, f64) {
    if np == 1 {
        (1.0, at(0))
    } else {
        squares::parts(at(0), at(1), at(2))
    }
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
        let mut a = Agc {
            counts: counts.to_vec(),
            rect: rect.to_vec(),
            level,
            top,
            cnt: Vec::new(),
        };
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
        let nbox = self.nbox();
        let mut stride = 1;
        for (&r, &n) in self.rect[..nbox].iter().zip(&self.counts[..nbox]) {
            if r != 1 {
                lines.pre.resize(n, 0.0);
                lines.suf.resize(n, 0.0);
                // each line's first sample: `stride` of them in a row at
                // the start of every block of stride n
                for outer in (0..v.len()).step_by(stride * n) {
                    for base in outer..outer + stride {
                        box_line(v, base, stride, n, r, &mut lines.pre, &mut lines.suf);
                    }
                }
            }
            stride *= n;
        }
    }

    /// With the box on axis 1 alone: every trace of `v` in place.
    pub fn traces<T: Real>(&self, v: &mut [T]) {
        let (n1, np) = (self.slab(), nparts::<T>());
        assert!(v.len().is_multiple_of(n1), "a partial trace");
        v.par_chunks_exact_mut(n1).for_each_init(
            || (Vec::<Vec<f64>>::new(), Lines::default()),
            |(ss, lines), x| {
                // a trace whose squares all add as they are takes the
                // plain ones, which the three parts would give to the bit
                let np = if np > 1 && x.iter().all(|&x| squares::middle(x.as_())) {
                    1
                } else {
                    np
                };
                if ss.len() < np {
                    ss.resize(np, vec![0.0f64; n1]);
                }
                for (p, ss) in ss.iter_mut().take(np).enumerate() {
                    for (s, &x) in ss.iter_mut().zip(x.iter()) {
                        *s = share(x.as_(), p, np);
                    }
                    self.box_block(ss, lines);
                }
                for (i, (x, &c)) in x.iter_mut().zip(&self.cnt).enumerate() {
                    *x = T::of_f64(gain(x.as_(), joined(np, |p| ss[p][i]), c, self.level));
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
    /// `dtype` is the type the samples came in as, since double ones may
    /// square past what a double holds (see [`nparts`]).
    pub fn slide(
        &self,
        dtype: Dtype,
        read: impl FnMut(&mut [f64]) -> Result<()>,
        write: impl FnMut(&[f64]) -> Result<()>,
    ) -> Result<()> {
        let lines = self.counts.iter().product::<usize>() / self.line();
        let np = if dtype == Dtype::F64 {
            nparts::<f64>()
        } else {
            nparts::<f32>()
        };
        self.slide_lines(lines, np, read, write)
    }

    /// Samples in one line along the box's slowest axis: its slabs, every
    /// one of them.
    pub fn line(&self) -> usize {
        self.slab() * self.counts[self.top]
    }

    /// [`slide`](Agc::slide) over `lines` lines of it, the squares summed
    /// in `np` parts.
    fn slide_lines(
        &self,
        lines: usize,
        np: usize,
        mut read: impl FnMut(&mut [f64]) -> Result<()>,
        mut write: impl FnMut(&[f64]) -> Result<()>,
    ) -> Result<()> {
        let slab = self.slab();
        let (nk, r) = (self.counts[self.top], self.rect[self.top]);
        let w = 2 * r - 1;
        let mut xs = vec![0.0f64; r * slab];
        // part 0 holds the plain squares until a slab of the line holds a
        // sample whose square does not add as it is; from there on the
        // `np` parts, the plain sums so far being the middle part's
        let mut sums = vec![vec![0.0f64; w * slab]];
        let mut run = vec![vec![0.0f64; slab]];
        let mut scratch = Lines::default();
        // the suffix sums of the slots 0..len, the block before them
        // holding its own past len
        let suffix = |sums: &mut [f64], len: usize| {
            let mut slots = sums[..len * slab].chunks_exact_mut(slab).rev();
            let mut next = slots.next().expect("a block holds a slot");
            for here in slots {
                for (h, &n) in here.iter_mut().zip(&*next) {
                    *h += n;
                }
                next = here;
            }
        };
        // slab jo of a line whose slabs are in up to its box's last
        let mut emit =
            |xs: &mut [f64], sums: &[Vec<f64>], run: &[Vec<f64>], now: usize, jo: usize| {
                let lo = (jo + 1).saturating_sub(r);
                let hi = (jo + r - 1).min(nk - 1);
                let x = &mut xs[(jo % r) * slab..][..slab];
                let suf = (lo % w) * slab;
                let (two, head) = (lo / w != hi / w, lo.is_multiple_of(w));
                let span = (hi - lo + 1) as f64;
                // a box's sum of one part: the suffix of the block its first
                // slab is in, the running prefix of the next, or both
                let sum = |p: usize, i: usize| {
                    let (s, q) = (sums[p][suf + i], run[p][i]);
                    if two {
                        s + q
                    } else if head {
                        q
                    } else {
                        s
                    }
                };
                for (i, (x, &c)) in x.iter_mut().zip(&self.cnt).enumerate() {
                    *x = gain(*x, joined(now, |p| sum(p, i)), c * span, self.level);
                }
                write(x)
            };
        for _ in 0..lines {
            let mut now = 1;
            for j in 0..nk {
                let x = &mut xs[(j % r) * slab..][..slab];
                read(x)?;
                if now < np && !x.iter().all(|&x| squares::middle(x)) {
                    sums.resize_with(np, || vec![0.0f64; w * slab]);
                    run.resize_with(np, || vec![0.0f64; slab]);
                    sums.swap(0, 1);
                    run.swap(0, 1);
                    for p in [0, 2] {
                        sums[p].fill(0.0);
                        run[p].fill(0.0);
                    }
                    now = np;
                }
                let k = j % w;
                for (p, (sums, run)) in sums.iter_mut().zip(run.iter_mut()).take(now).enumerate() {
                    let next = &mut sums[k * slab..][..slab];
                    for (n, &x) in next.iter_mut().zip(x.iter()) {
                        *n = share(x, p, now);
                    }
                    self.box_block(next, &mut scratch);
                    if k == 0 {
                        run.copy_from_slice(next);
                    } else {
                        run.iter_mut().zip(next.iter()).for_each(|(a, &b)| *a += b);
                    }
                    if k == w - 1 {
                        suffix(sums, w);
                    }
                }
                if j + 1 >= r {
                    emit(&mut xs, &sums, &run, now, j + 1 - r)?;
                }
            }
            // the last block, when short, gives its suffix sums now
            let len = nk - (nk - 1) / w * w;
            if len < w {
                sums.iter_mut().take(now).for_each(|s| suffix(s, len));
            }
            for j in nk + 1 - r..nk {
                emit(&mut xs, &sums, &run, now, j)?;
            }
        }
        Ok(())
    }

    /// Whole lines `v` of the cube (with a box on a slower axis), the
    /// whole cube or any run of them, their gain into a new array of the
    /// same type.
    pub fn whole<T: Real>(&self, v: &[T]) -> Result<Vec<T>> {
        assert!(v.len().is_multiple_of(self.line()), "a partial line");
        let mut src = v.chunks_exact(self.slab());
        let mut out = Vec::with_capacity(v.len());
        self.slide_lines(
            v.len() / self.line(),
            nparts::<T>(),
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
                    if ip
                        .iter()
                        .zip(&iq)
                        .zip(rect)
                        .all(|((&a, &b), &r)| a.abs_diff(b) < r)
                    {
                        ss += xq * xq;
                        cnt += 1.0;
                    }
                }
                if ss > 0.0 {
                    x[p] * level / (ss / cnt).sqrt()
                } else {
                    0.0
                }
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
        let x: Vec<f64> = (0..270)
            .map(|k| {
                if k % 17 < 3 {
                    0.0
                } else {
                    ((k * 7919) % 101) as f64 * 0.11 - 5.0
                }
            })
            .collect();
        for rect in [
            vec![3, 1, 1],
            vec![1, 2, 1],
            vec![4, 3, 1],
            vec![2, 1, 3],
            vec![1, 1, 2],
            vec![5, 3, 3],
        ] {
            let a = Agc::new(&counts, &rect, 2.5);
            let got = if a.along_1() {
                let mut v = x.clone();
                a.traces(&mut v);
                v
            } else {
                a.whole(&x).unwrap()
            };
            for (g, w) in got.iter().zip(brute(&x, &counts, &rect, 2.5)) {
                assert!(
                    (g - w).abs() < 1e-12 * w.abs().max(1.0),
                    "{rect:?}: {g} vs {w}"
                );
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
        let line: Vec<f64> = (0..n)
            .map(|k| {
                if k == 7 {
                    f64::NAN
                } else if (20..160).contains(&k) {
                    1e9
                } else {
                    1.0
                }
            })
            .collect();
        for (counts, rect, x) in [
            (
                vec![n, 2],
                vec![4, 1],
                line.iter()
                    .flat_map(|&v| [v])
                    .chain(line.iter().map(|&v| -v))
                    .collect::<Vec<_>>(),
            ),
            (
                vec![2, n],
                vec![1, 4],
                line.iter().flat_map(|&v| [v, -v]).collect(),
            ),
            (
                vec![3, n],
                vec![2, 5],
                line.iter().flat_map(|&v| [v, 1.0, 1.0]).collect(),
            ),
            (
                vec![2, 3, n],
                vec![2, 1, 3],
                line.iter().flat_map(|&v| [v; 6]).collect(),
            ),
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
                assert!(
                    (g - w).abs() <= 1e-12 * w.abs().max(1.0),
                    "{rect:?} at {k}: {g} vs {w}"
                );
            }
            let last = got.len() - got.len() / n;
            assert!(
                got[last..].iter().all(|&g| g.abs() == 1.0),
                "{rect:?}: {:?}",
                &got[last..]
            );
        }
    }

    #[test]
    fn double_samples_past_what_their_squares_hold_keep_their_gain() {
        // a constant comes out at the level whatever its size, and a loud
        // spike only lowers the boxes that hold it, along axis 1 and
        // along the slow axis of a slide
        for c in [1e200, -1e200, 1e-200, 1e-300] {
            let mut v = vec![c; 40];
            Agc::new(&[40], &[5], 2.0).traces(&mut v);
            assert!(
                v.iter().all(|&x| (x - 2.0f64.copysign(c)).abs() < 1e-12),
                "{c}: {v:?}"
            );
            let w = Agc::new(&[4, 10], &[1, 3], 2.0)
                .whole(&vec![c; 40])
                .unwrap();
            assert!(
                w.iter().all(|&x| (x - 2.0f64.copysign(c)).abs() < 1e-12),
                "{c}: {w:?}"
            );
        }
        let mut v = vec![1.0f64; 40];
        v[20] = 1e160;
        let mut g = v.clone();
        Agc::new(&[40], &[3], 1.0).traces(&mut g);
        assert!((g[20] - 5f64.sqrt()).abs() < 1e-12, "{}", g[20]);
        assert!(
            g[19] > 0.0 && g[19] < 1e-150 && g[21] > 0.0,
            "{} {}",
            g[19],
            g[21]
        );
        assert!(
            g.iter()
                .enumerate()
                .all(|(i, &x)| (18..=22).contains(&i) || (x - 1.0).abs() < 1e-12),
            "{g:?}"
        );
        // a float trace takes the plain squares, the same as before
        let f: Vec<f32> = (0..40).map(|i| (i as f32 * 0.3).sin()).collect();
        let (mut a, b) = (f.clone(), Agc::new(&[40], &[4], 1.0));
        b.traces(&mut a);
        let mut d: Vec<f64> = f.iter().map(|&x| f64::from(x)).collect();
        b.traces(&mut d);
        assert!(a.iter().zip(&d).all(|(&x, &y)| x == y as f32));
    }

    #[test]
    fn a_loud_double_sample_takes_the_three_parts_where_it_is() {
        // 1e150 squares past the middle part (2^486) but within a double,
        // so the definition's plain squares still give the gain: in one
        // trace of three, and partway along one line of three of a slide,
        // between slabs of samples that square as they are
        let mut x: Vec<f64> = (0..120)
            .map(|k| ((k * 7919) % 101) as f64 * 0.11 - 5.0)
            .collect();
        x[66] = 1e150;
        x[67] = -3e149;
        for (counts, rect) in [
            (vec![40, 3], vec![5, 1]),
            (vec![4, 10, 3], vec![1, 3, 1]),
            (vec![4, 10, 3], vec![2, 4, 1]),
        ] {
            let a = Agc::new(&counts, &rect, 1.5);
            let got = if a.along_1() {
                let mut v = x.clone();
                a.traces(&mut v);
                v
            } else {
                a.whole(&x).unwrap()
            };
            for (k, (g, w)) in got.iter().zip(brute(&x, &counts, &rect, 1.5)).enumerate() {
                assert!(
                    (g - w).abs() <= 1e-12 * w.abs().max(1.0),
                    "{rect:?} at {k}: {g} vs {w}"
                );
            }
        }
    }

    #[test]
    fn zeros_stay_zero() {
        let a = Agc::new(&[10, 3], &[3, 2], 1.0);
        assert!(a.whole(&[0.0f32; 30]).unwrap().iter().all(|&v| v == 0.0));
    }
}
