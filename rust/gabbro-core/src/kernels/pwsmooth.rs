// pwsmooth: triangle smoothing along the local dip.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwsmooth/main.c.

use itertools::izip;
use rayon::prelude::*;

use crate::Real;
use crate::kernels::plane::{Plan, Slope, move_trace};

/// The smoother over panels of `n1` samples (at least 3) by `n2` traces
/// (at least 2), reaching `rect - 1` traces to each side (rect at least
/// 2), along `slope`.
#[derive(Debug, Clone, PartialEq)]
pub struct Pwsmooth {
    pub n1: usize,
    pub n2: usize,
    pub rect: usize,
    pub slope: Slope,
}

/// The work of one panel: the walked positions, the weighted sums and
/// weights, the traces moved so far, and one trace's slopes and solve.
#[derive(Default)]
struct Work {
    q: Vec<f64>,
    acc: Vec<f64>,
    wsum: Vec<f64>,
    mv: Vec<f64>,
    sig: Vec<f64>,
    wk: Vec<f64>,
}

/// The line said when `n` samples of the input (traces of `n1`) are not
/// finite, the first sample `first` of the input: how many, and where the
/// first is.
pub fn nonfinite_line(n: usize, first: usize, n1: usize) -> String {
    let (i, j) = (first % n1, first / n1);
    if n == 1 {
        format!(
            "1 input sample is not finite, at sample {i} of trace {j}; the moves read it as 0, and it and every \
             output whose walk reads it are written nan"
        )
    } else {
        format!(
            "{n} input samples are not finite, the first at sample {i} of trace {j}; the moves read them as 0, \
             and they and every output whose walk reads one are written nan"
        )
    }
}

/// Whether the walked position `q` lies on the trace of `n1`, between its
/// first and last samples; nan is off it.
fn on_trace(q: f64, n1: usize) -> bool {
    q >= 0.0 && q <= (n1 - 1) as f64
}

/// Whether the three samples of `trace` about the walked position `q`, on
/// the trace, hold one that is not finite.
fn reads_bad<T: Real>(trace: &[T], q: f64) -> bool {
    // q lies on the trace, so its nearest sample does too
    let c = (q + 0.5).floor() as i64;
    (c - 1..=c + 1).any(|k| {
        usize::try_from(k)
            .ok()
            .and_then(|k| trace.get(k))
            .is_some_and(|v| !v.is_finite())
    })
}

impl Pwsmooth {
    /// Each panel of `x` smoothed into `out`. `bad` is whether any sample
    /// of `x` is not finite: the moves read such a sample as 0, and it and
    /// every output whose walk reads it are nan. The sums are double for
    /// either type, and a float output takes each value narrowed once.
    ///
    /// # Panics
    ///
    /// If `x` holds a partial panel, or `out` is not of its length.
    pub fn apply<T: Real, U: Real>(&self, x: &[T], out: &mut [U], bad: bool) {
        let np = self.n1 * self.n2;
        assert!(x.len().is_multiple_of(np), "a partial panel");
        assert_eq!(
            out.len(),
            x.len(),
            "an output of another length than the input"
        );
        // a constant --p moves every trace by one slope a side, -p walking
        // right and p left: its rows are planned once for the run
        let plans = match self.slope {
            Slope::Const(p) => Some([Plan::new(-p, self.n1), Plan::new(p, self.n1)]),
            Slope::Field(_) => None,
        };
        out.par_chunks_exact_mut(np)
            .zip(x.par_chunks_exact(np))
            .enumerate()
            .for_each_init(Work::default, |w, (r, (o, x))| {
                self.panel(x, r * np, o, bad, plans.as_ref(), w)
            });
    }

    /// One panel `x`, whose first sample is sample `pan` of the cube, into
    /// `out`.
    fn panel<T: Real, U: Real>(
        &self,
        x: &[T],
        pan: usize,
        out: &mut [U],
        bad: bool,
        plans: Option<&[Plan; 2]>,
        w: &mut Work,
    ) {
        let (n1, n2, rect) = (self.n1, self.n2, self.rect);
        let np = n1 * n2;
        let Work {
            q,
            acc,
            wsum,
            mv,
            sig,
            wk,
        } = w;
        for v in [&mut *q, &mut *acc, &mut *wsum, &mut *mv] {
            v.resize(np, 0.0);
        }
        sig.resize(n1, 0.0);
        wk.resize(4 * n1, 0.0);
        let r = rect as f64;
        let w0 = r / (r * r);
        for (a, &v) in acc.iter_mut().zip(x) {
            *a = w0 * v.as_();
        }
        wsum.fill(w0);
        // side 0 walks right, side 1 left. after step m, mv holds at trace
        // j the trace j+m (j-m) moved to j, one trace a step, each with
        // the slope of the pair it crosses, and q the position the walk
        // from each sample of j has reached: a step right adds the slope
        // of the trace it leaves, a step left subtracts that of the trace
        // it lands on, and a read the walk takes past the first or last
        // sample is dropped. in place: trace j takes its next step from
        // trace j+1 (j-1) before that one takes its own.
        for side in 0..2 {
            for (mv, q, x) in izip!(
                mv.chunks_exact_mut(n1),
                q.chunks_exact_mut(n1),
                x.chunks_exact(n1)
            ) {
                for (i, (mv, q, &v)) in izip!(mv, q, x).enumerate() {
                    let v: f64 = v.as_();
                    *mv = if v.is_finite() { v } else { 0.0 };
                    *q = i as f64;
                }
            }
            for m in 1..rect.min(n2) {
                let wm = (rect - m) as f64 / (r * r);
                for t in 0..n2 - m {
                    let (j, from, pair, walk, src) = if side == 0 {
                        (t, t + 1, t, t + m - 1, t + m)
                    } else {
                        let j = n2 - 1 - t;
                        (j, j - 1, j - 1, j - m, j - m)
                    };
                    let at = j * n1;
                    let q_row = &mut q[at..][..n1];
                    let (pair_s, walk_s) = (
                        self.slope.trace(pan + pair * n1, n1),
                        self.slope.trace(pan + walk * n1, n1),
                    );
                    for (i, (q, sig)) in q_row.iter_mut().zip(sig.iter_mut()).enumerate() {
                        let sp = pair_s.at(i);
                        let st = walk_s.interp(*q);
                        *q += if side == 0 { st } else { -st };
                        *sig = if side == 0 { -sp } else { sp };
                    }
                    let (xs, ys) = if from > j {
                        let (a, b) = mv.split_at_mut(from * n1);
                        (&b[..n1], &mut a[at..at + n1])
                    } else {
                        let (a, b) = mv.split_at_mut(at);
                        (&a[from * n1..][..n1], &mut b[..n1])
                    };
                    match plans {
                        Some(p) => p[side].apply(xs, ys, wk),
                        None => move_trace(xs, sig, ys, wk),
                    }
                    // ys is now trace j's move, mv's row at
                    let src = &x[src * n1..][..n1];
                    for (&q, acc, wsum, &mv) in
                        izip!(&*q_row, &mut acc[at..][..n1], &mut wsum[at..][..n1], &*ys)
                    {
                        if !on_trace(q, n1) {
                            continue;
                        }
                        if bad && reads_bad(src, q) {
                            *acc = f64::NAN;
                        }
                        *acc += wm * mv;
                        *wsum += wm;
                    }
                }
            }
        }
        for (o, &a, &w) in izip!(out, &*acc, &*wsum) {
            *o = U::of_f64(a / w);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lanes::testing::{digest, noise};

    #[test]
    fn a_ramp_at_its_own_dip_passes_through_unchanged() {
        let (n1, n2) = (4, 3);
        let x: Vec<f32> = (0..n2)
            .flat_map(|j| (0..n1).map(move |i| i as f32 - 0.5 * j as f32))
            .collect();
        let k = Pwsmooth {
            n1,
            n2,
            rect: 2,
            slope: Slope::Const(0.5),
        };
        let mut out = vec![0.0f32; x.len()];
        k.apply(&x, &mut out, false);
        for (a, b) in out.iter().zip(&x) {
            assert!((a - b).abs() < 1e-6, "{out:?}");
        }
    }

    #[test]
    fn no_slope_is_the_triangle_across_traces_and_a_field_of_one_slope_gives_the_bits_of_p() {
        let (n1, n2) = (7, 5);
        let x: Vec<f64> = (0..n1 * n2).map(|k| ((k * 37) % 11) as f64 - 5.0).collect();
        let mut a = vec![0.0f64; x.len()];
        Pwsmooth {
            n1,
            n2,
            rect: 3,
            slope: Slope::Const(0.0),
        }
        .apply(&x, &mut a, false);
        for j in 0..n2 {
            for i in 0..n1 {
                let (mut s, mut w) = (3.0 / 9.0 * x[j * n1 + i], 3.0 / 9.0);
                for (m, wm) in [(1usize, 2.0 / 9.0), (2, 1.0 / 9.0)] {
                    for jj in [j.wrapping_sub(m), j + m] {
                        if jj < n2 {
                            s += wm * x[jj * n1 + i];
                            w += wm;
                        }
                    }
                }
                assert!((a[j * n1 + i] - s / w).abs() < 1e-12);
            }
        }
        for p in [0.25, -0.5, 1.0, -2.75] {
            let mut c = vec![0.0f64; x.len()];
            let mut d = vec![0.0f64; x.len()];
            Pwsmooth {
                n1,
                n2,
                rect: 4,
                slope: Slope::Const(p),
            }
            .apply(&x, &mut c, false);
            Pwsmooth {
                n1,
                n2,
                rect: 4,
                slope: Slope::Field(vec![p; n1 * n2]),
            }
            .apply(&x, &mut d, false);
            assert_eq!(c, d, "p={p}");
        }
    }

    #[test]
    fn the_note_counts_and_places_the_first() {
        assert_eq!(
            nonfinite_line(1, 7, 5),
            "1 input sample is not finite, at sample 2 of trace 1; the moves read it as 0, and it and every output \
             whose walk reads it are written nan"
        );
        let two = nonfinite_line(2, 7, 5);
        assert!(
            two.starts_with("2 input samples are not finite, the first at sample 2 of trace 1;"),
            "{two}"
        );
    }

    #[test]
    fn the_output_bytes_are_pinned() {
        // the kernel adds, multiplies, divides and takes a square root, each
        // rounded as IEEE 754 defines it and none fused, so its bytes are
        // the same on every cpu. the digests are the bytes the kernel wrote
        // before its traces were walked as slices (#698), taken on macOS
        // arm64 and held on every ci leg: the least panel the tool takes
        // (3 samples by 2 traces) and a volume of three panels, float and
        // double. a nan the kernel makes has the cpu's bits (the one NaN is
        // the output stage's, not the kernel's), so no output may hold one.
        // the slopes: one inside a sample, one that walks every trace off
        // the panel, and a field; the triangles: the nearest traces, and one
        // wider than the panel
        let mut got = Vec::new();
        for (n1, n2, np, rect) in [(3, 2, 2, 2), (41, 6, 3, 3), (41, 6, 3, 9)] {
            let x = noise(n1 * n2 * np, 34);
            let xf: Vec<f32> = x.iter().map(|&v| v as f32).collect();
            let field: Vec<f64> = noise(x.len(), 35).iter().map(|&v| 1.75 * v).collect();
            for slope in [
                Slope::Const(0.35),
                Slope::Const(-((n1 - 1) as f64)),
                Slope::Field(field),
            ] {
                let k = Pwsmooth {
                    n1,
                    n2,
                    rect,
                    slope,
                };
                let (mut d, mut f) = (vec![0.0f64; x.len()], vec![0.0f32; x.len()]);
                k.apply(&x, &mut d, false);
                k.apply(&xf, &mut f, false);
                assert!(
                    d.iter().all(|v| v.is_finite()) && f.iter().all(|v| v.is_finite()),
                    "{n1} by {n2}, rect {rect}: {:?}",
                    k.slope
                );
                got.extend([digest(&d), digest(&f)]);
            }
        }
        let want: [u64; 18] = [
            0x587b25182ab843b3,
            0x6b8642bdb9f890e6,
            0x73468b3cfbe22e26,
            0x1ebd3c58441e2286,
            0x1e74d91b4c41047f,
            0xc6b8e9ca85b7d472,
            0x893eec39375a2b0b,
            0xc16050976b472ee9,
            0x8a2ec5a10a10b055,
            0x04486c8217b559b7,
            0x465a4f4492f652db,
            0x81fdb3c1b5dafd66,
            0xcc7f6910152727cb,
            0x1b78efc05bd61899,
            0x38d99f4d14647049,
            0xb75556804ae7ff90,
            0x6a58e513176de0a6,
            0xdc25c3ba43803e49,
        ];
        assert_eq!(got, want, "{got:#x?}");
    }
}
