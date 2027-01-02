// velan: the semblance velocity panel of a CMP gather.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/velan/main.c, and gbcli_warn_trace_axis in
// src/cli/gbutil.c; a float gather's windows are summed in blocks as a
// double one's are, where C's are differences of running sums.

use std::num::NonZeroUsize;

use itertools::izip;
use multiversion::multiversion;
use rayon::prelude::*;

use crate::axis::Axis;
use crate::{Positive, Real};

/// The velocity axis of a scan, `nv` trial velocities from `v0` in steps
/// of `dv`, and its window, `2 rect - 1` samples around each time.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Velan {
    pub v0: Positive,
    pub dv: Positive,
    pub nv: NonZeroUsize,
    pub rect: NonZeroUsize,
}

impl Velan {
    /// Axis 2 of the panel: the velocities, labeled Velocity, in the
    /// offsets' unit over the time unit when both are named, and with no
    /// unit otherwise.
    pub fn axis(&self, xunit: Option<&str>, tunit: Option<&str>) -> Axis {
        let unit = match (xunit, tunit) {
            (Some(x), Some(t)) if !x.is_empty() && !t.is_empty() => Some(format!("{x}/{t}")),
            _ => None,
        };
        Axis {
            n: self.nv.get(),
            d: self.dv.get(),
            o: self.v0.get(),
            label: Some("Velocity".into()),
            unit,
        }
    }
}

/// A scan fitted to its gathers: `n1` time samples from `o1` in steps of
/// `d1`, one offset per trace, and the velocities and window of `v`.
#[derive(Debug, Clone, PartialEq)]
pub struct Scan {
    pub n1: usize,
    pub o1: f64,
    pub d1: Positive,
    pub offsets: Vec<f64>,
    pub v: Velan,
}

impl Scan {
    /// The panel of each gather of `data` (n1 by the offsets' count,
    /// gather after gather), `nv` traces of `n1` semblances each: for
    /// every trial velocity the gather moveout-corrected by linear
    /// interpolation, its stack and energy summed over offset in double,
    /// and the squared stack over the energy across the window, clipped
    /// at the ends of the axis, each window summed from its own terms
    /// alone (in blocks of its length), so a quiet window after a loud
    /// one keeps double accuracy. A window with no energy scores zero.
    /// The result is rounded once to the data's type.
    pub fn panels<T: Real>(&self, data: &[T]) -> Vec<T> {
        let (n1, n2, nv) = (self.n1, self.offsets.len(), self.v.nv.get());
        // a window past the axis is clipped to the whole axis, as one that
        // reaches just to its ends is
        let rect = self.v.rect.get().min(n1);
        assert!(data.len().is_multiple_of(n1 * n2), "a partial gather");
        let mut out = vec![T::zero(); data.len() / (n1 * n2) * nv * n1];
        // the gathers in parallel, each one's panel as on one thread
        out.par_chunks_exact_mut(nv * n1)
            .zip(data.par_chunks_exact(n1 * n2))
            .for_each_init(
                || Work::new(n1, 2 * rect - 1),
                |w, (panel, gather)| {
                    let scale = scale(gather);
                    for (k, row) in panel.chunks_exact_mut(n1).enumerate() {
                        let v = self.v.v0.get() + k as f64 * self.v.dv.get();
                        moveout(self, gather, v, scale, w);
                        w.semblance(n2, rect, row);
                    }
                },
            );
        out
    }
}

/// The stack and the energy of `gather` corrected at velocity `v`,
/// per time sample, traces added in order, each sample times `scale`
/// (a free function, since a multiversioned one takes no `self`).
#[multiversion(targets = "simd")]
fn moveout<T: Real>(scan: &Scan, gather: &[T], v: f64, scale: f64, w: &mut Work) {
    moveout_plain(scan, gather, v, scale, w)
}

/// The body of [`moveout`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn moveout_plain<T: Real>(scan: &Scan, gather: &[T], v: f64, scale: f64, w: &mut Work) {
    let (n1, o1, d1) = (scan.n1, scan.o1, scan.d1.get());
    assert_eq!(
        gather.len(),
        n1 * scan.offsets.len(),
        "a gather of another count of traces than offsets"
    );
    w.stk.fill(0.0);
    w.nrg.fill(0.0);
    for (trace, &x) in gather.chunks_exact(n1).zip(&scan.offsets) {
        let xv = x / v;
        for (i, (stk, nrg)) in w.stk.iter_mut().zip(w.nrg.iter_mut()).enumerate() {
            let t0 = o1 + i as f64 * d1;
            let t = (t0 * t0 + xv * xv).sqrt();
            let mut p = (t - o1) / d1;
            if p > (n1 - 1) as f64 {
                continue;
            }
            if p < 0.0 {
                p = 0.0;
            }
            let m = (p as usize).min(n1 - 2);
            let f = p - m as f64;
            let (a, b): (f64, f64) = (trace[m].as_(), trace[m + 1].as_());
            let (a, b) = (a * scale, b * scale);
            let s = (1.0 - f) * a + f * b;
            *stk += s;
            *nrg += s * s;
        }
    }
}

/// The power of two a gather is multiplied by before its stack and energy
/// are summed: 1 unless its largest finite sample is past 2^480 or below
/// 2^-480, where a window's sum of squares could overflow or every square
/// underflow, and then what brings that sample near 1. The semblance is a
/// ratio of squares, so the scale divides out, except in a window whose
/// samples sit so far under the largest that their squares underflow once
/// scaled (that window scores 0, where unscaled the gather would have
/// given inf or nan everywhere).
fn scale<T: Real>(gather: &[T]) -> f64 {
    let top = gather
        .iter()
        .map(|&x| -> f64 { x.as_() })
        .map(f64::abs)
        .filter(|x| x.is_finite())
        .fold(0.0, f64::max);
    let (lo, hi) = (
        f64::from_bits((1023 - 480) << 52),
        f64::from_bits((1023 + 480) << 52),
    );
    if top == 0.0 || (lo..=hi).contains(&top) {
        return 1.0;
    }
    // the binary exponent of the largest sample (a subnormal's as -1023)
    let e = (((top.to_bits() >> 52) & 0x7ff) as i64 - 1023).clamp(-1022, 1022);
    f64::from_bits(((1023 - e) as u64) << 52)
}

/// A scan's working rows: the stack and the energy of one velocity, and
/// the running sums of their window sums (`hx`, `hy` forward, `tx`, `ty`
/// back within each block of `len` samples).
struct Work {
    stk: Vec<f64>,
    nrg: Vec<f64>,
    hx: Vec<f64>,
    hy: Vec<f64>,
    tx: Vec<f64>,
    ty: Vec<f64>,
    len: usize,
}

impl Work {
    fn new(n1: usize, len: usize) -> Work {
        let z = |n| vec![0.0; n];
        Work {
            stk: z(n1),
            nrg: z(n1),
            hx: z(n1),
            hy: z(n1),
            tx: z(n1),
            ty: z(n1),
            len,
        }
    }

    /// The semblance of each time sample into `row`: the squared stack
    /// over `n2` times the energy, each summed over the window
    /// [i - rect + 1, i + rect - 1] clipped to the axis.
    fn semblance<T: Real>(&mut self, n2: usize, rect: usize, row: &mut [T]) {
        let n1 = self.stk.len();
        self.block_sums();
        for (i, y) in row.iter_mut().enumerate() {
            let lo = i.saturating_sub(rect - 1);
            let hi = (i + rect - 1).min(n1 - 1);
            let ssq = self.win_sum(&self.hx, &self.tx, lo, hi);
            let den = n2 as f64 * self.win_sum(&self.hy, &self.ty, lo, hi);
            *y = T::of_f64(if den > 0.0 { ssq / den } else { 0.0 });
        }
    }

    /// Running sums of stk^2 and of nrg inside blocks of `len` samples:
    /// forward from each block's start, back from its end, the axis end
    /// closing the last block.
    fn block_sums(&mut self) {
        let len = self.len;
        let blocks = izip!(
            self.hx.chunks_mut(len),
            self.hy.chunks_mut(len),
            self.tx.chunks_mut(len),
            self.ty.chunks_mut(len),
            self.stk.chunks(len),
            self.nrg.chunks(len)
        );
        for (hx, hy, tx, ty, stk, nrg) in blocks {
            // each sum starts from its first term, not from 0.0, which
            // would turn a -0.0 into 0.0
            let (mut x, mut y) = (stk[0] * stk[0], nrg[0]);
            (hx[0], hy[0]) = (x, y);
            for (h, g, &s, &n) in izip!(&mut hx[1..], &mut hy[1..], &stk[1..], &nrg[1..]) {
                x += s * s;
                y += n;
                (*h, *g) = (x, y);
            }
            let e = stk.len() - 1;
            (x, y) = (stk[e] * stk[e], nrg[e]);
            (tx[e], ty[e]) = (x, y);
            for (t, u, &s, &n) in izip!(&mut tx[..e], &mut ty[..e], &stk[..e], &nrg[..e]).rev() {
                x += s * s;
                y += n;
                (*t, *u) = (x, y);
            }
        }
    }

    /// The sum over [lo, hi], at most `len` samples, from those samples'
    /// terms alone: the tail of one block and the head of the next, or
    /// inside one block a head from its start or a tail to the axis end.
    fn win_sum(&self, h: &[f64], t: &[f64], lo: usize, hi: usize) -> f64 {
        let len = self.len;
        if lo / len != hi / len {
            t[lo] + h[hi]
        } else if lo.is_multiple_of(len) {
            h[hi]
        } else {
            t[lo]
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn nz(n: usize) -> NonZeroUsize {
        NonZeroUsize::new(n).unwrap()
    }

    fn scan(n1: usize, offsets: Vec<f64>, v0: f64, dv: f64, nv: usize, rect: usize) -> Scan {
        Scan {
            n1,
            o1: 0.0,
            d1: pos(1.0),
            offsets,
            v: Velan {
                v0: pos(v0),
                dv: pos(dv),
                nv: nz(nv),
                rect: nz(rect),
            },
        }
    }

    #[test]
    fn the_3_4_5_gather_scores_one_at_its_own_velocity() {
        // spikes at t=3 on offset 0 and t=5 on offset 4: at v=1 the far
        // one moves out to sqrt(9 + 16) = 5
        let mut g = vec![0.0f32; 16];
        g[3] = 1.0;
        g[8 + 5] = 1.0;
        let s = scan(8, vec![0.0, 4.0], 0.5, 0.5, 2, 1);
        let p = s.panels(&g);
        assert_eq!(p.len(), 16);
        assert_eq!(p[8 + 3], 1.0);
        assert!(p[3] < 1.0);
        let g64: Vec<f64> = g.iter().map(|&x| x as f64).collect();
        assert_eq!(s.panels(&g64)[8 + 3], 1.0);
    }

    #[test]
    fn a_window_with_no_energy_scores_zero() {
        let s = scan(6, vec![0.0, 1.0], 1.0, 1.0, 1, 2);
        assert!(s.panels(&[0.0f64; 12]).iter().all(|&x| x == 0.0));
        assert!(s.panels(&[0.0f32; 12]).iter().all(|&x| x == 0.0));
    }

    #[test]
    fn a_quiet_float_window_after_a_loud_one_keeps_its_semblance() {
        // four equal traces, 1e9 for the first 100 samples and 1 after:
        // every window of the quiet part scores one, in float as in
        // double, and the float panel is the double one narrowed
        let n1 = 400;
        let tr: Vec<f32> = (0..n1).map(|i| if i < 100 { 1e9 } else { 1.0 }).collect();
        let g: Vec<f32> = tr.iter().cycle().take(4 * n1).copied().collect();
        let g64: Vec<f64> = g.iter().map(|&x| x as f64).collect();
        let s = scan(n1, vec![0.0; 4], 1.0, 1.0, 1, 5);
        let (p, p64) = (s.panels(&g), s.panels(&g64));
        assert!(p[110..].iter().all(|&x| x == 1.0), "{:?}", &p[110..120]);
        assert!(p.iter().zip(&p64).all(|(&a, &b)| a == b as f32));
    }

    #[test]
    fn a_gather_of_any_size_scores_as_one_near_one() {
        // a power of two times a gather changes no semblance, where the
        // squares of 1e160 were inf (nan scores) and of 1e-170 zero
        let s = scan(30, vec![0.0, 3.0, 7.0, 12.0], 1.5, 0.5, 6, 3);
        let g: Vec<f64> = (0..120)
            .map(|k| ((k * 7919) % 97) as f64 / 40.0 - 1.0)
            .collect();
        let want = s.panels(&g);
        assert!(want.iter().all(|x| x.is_finite()) && want.iter().any(|&x| x > 0.0));
        for c in [2f64.powi(540), 2f64.powi(-560), 2f64.powi(1000)] {
            let big: Vec<f64> = g.iter().map(|x| x * c).collect();
            assert_eq!(s.panels(&big), want, "{c}");
        }
    }

    #[test]
    fn block_sums_add_each_window_from_its_own_terms() {
        // windows of 3 over 7 samples, blocks [0,3) [3,6) [6,7): every
        // clipped window is the direct sum of its terms
        let n1 = 7;
        let mut w = Work::new(n1, 3);
        w.stk = (1..=7).map(|v| v as f64).collect();
        w.nrg = (1..=7).map(|v| (v * v) as f64 * 10.0).collect();
        w.block_sums();
        for i in 0..n1 {
            let (lo, hi) = (i.saturating_sub(1), (i + 1).min(n1 - 1));
            let x: f64 = w.stk[lo..=hi].iter().map(|s| s * s).sum();
            let y: f64 = w.nrg[lo..=hi].iter().sum();
            assert_eq!(w.win_sum(&w.hx, &w.tx, lo, hi), x, "x at {i}");
            assert_eq!(w.win_sum(&w.hy, &w.ty, lo, hi), y, "y at {i}");
        }
    }

    #[test]
    fn the_velocity_axis_and_its_unit() {
        let v = Velan {
            v0: pos(1400.0),
            dv: pos(25.0),
            nv: nz(60),
            rect: nz(5),
        };
        let a = v.axis(Some("m"), Some("s"));
        assert_eq!(
            (a.n, a.d, a.o, a.label.as_deref(), a.unit.as_deref()),
            (60, 25.0, 1400.0, Some("Velocity"), Some("m/s"))
        );
        assert_eq!(v.axis(Some(""), Some("s")).unit, None);
        assert_eq!(v.axis(Some("m"), None).unit, None);
    }

    #[test]
    fn a_window_past_the_axis_is_the_whole_axis() {
        let g: Vec<f64> = (0..12).map(|i| ((i * 7) % 5) as f64).collect();
        let whole = scan(6, vec![0.0, 1.0], 1.0, 1.0, 2, 6).panels(&g);
        assert_eq!(
            scan(6, vec![0.0, 1.0], 1.0, 1.0, 2, usize::MAX).panels(&g),
            whole
        );
    }

    /// The clone the cpu picks gives the bits of the same code built for
    /// the baseline (with the libm's fma on x86-64), on awkward lengths.
    #[test]
    fn the_dispatched_kernel_is_the_plain_ones_bits() {
        use crate::lanes::testing::{assert_same, awkward, lengths};
        let offsets = vec![-300.0, -10.0, 0.0, 250.0, 1200.0];
        for n1 in lengths().into_iter().filter(|&n| n > 1) {
            let rect = 2;
            let s = scan(n1, offsets.clone(), 1500.0, 100.0, 3, rect);
            for nonfinite in [false, true] {
                let g = awkward(n1 * offsets.len(), 61, nonfinite);
                let gf: Vec<f32> = g.iter().map(|&v| v as f32).collect();
                for (v, scale) in [(1500.0, 1.0), (2200.0, 0.37)] {
                    let what = format!("n1 {n1} v {v} nonfinite {nonfinite}");
                    let len = 2 * rect - 1;
                    let (mut a, mut b) = (Work::new(n1, len), Work::new(n1, len));
                    moveout(&s, &g, v, scale, &mut a);
                    moveout_plain(&s, &g, v, scale, &mut b);
                    assert_same(&b.stk, &a.stk, &format!("stk f64 {what}"));
                    assert_same(&b.nrg, &a.nrg, &format!("nrg f64 {what}"));
                    moveout(&s, &gf, v, scale, &mut a);
                    moveout_plain(&s, &gf, v, scale, &mut b);
                    assert_same(&b.stk, &a.stk, &format!("stk f32 {what}"));
                    assert_same(&b.nrg, &a.nrg, &format!("nrg f32 {what}"));
                }
            }
        }
    }
}
