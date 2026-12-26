// pwsmooth: triangle smoothing along the local dip.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwsmooth/main.c.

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

/// Whether the three samples about the walked position `q`, on the trace,
/// of the trace at sample `at` of `x` hold one that is not finite.
fn reads_bad<T: Real>(x: &[T], at: usize, n1: usize, q: f64) -> bool {
    // q lies on the trace, so its nearest sample does too
    let c = (q + 0.5).floor() as i64;
    (c - 1..=c + 1).any(|k| k >= 0 && k < n1 as i64 && !x[at + k as usize].is_finite())
}

impl Pwsmooth {
    /// The slope of the trace at sample `at` of the cube at the walked
    /// position `q`, linearly interpolated in time and clamped to the
    /// axis.
    fn slope_at(&self, at: usize, q: f64) -> f64 {
        let v = match &self.slope {
            Slope::Const(p) => return *p,
            Slope::Field(v) => v,
        };
        let n1 = self.n1;
        let q = if q.is_nan() || q < 0.0 {
            0.0
        } else {
            q.min((n1 - 1) as f64)
        };
        let k = (q as usize).min(n1 - 2);
        let f = q - k as f64;
        (1.0 - f) * v[at + k] + f * v[at + k + 1]
    }

    /// Each panel of `x` smoothed into `out`. `bad` is whether any sample
    /// of `x` is not finite: the moves read such a sample as 0, and it and
    /// every output whose walk reads it are nan. The sums are double for
    /// either type, and a float output takes each value narrowed once.
    pub fn apply<T: Real, U: Real>(&self, x: &[T], out: &mut [U], bad: bool) {
        let np = self.n1 * self.n2;
        // a constant --p moves every trace by one slope a side, -p walking
        // right and p left: its rows are planned once for the run
        let plans = match self.slope {
            Slope::Const(p) => Some([Plan::new(-p, self.n1), Plan::new(p, self.n1)]),
            Slope::Field(_) => None,
        };
        out.par_chunks_mut(np)
            .zip(x.par_chunks(np))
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
        for k in 0..np {
            acc[k] = w0 * x[k].as_();
            wsum[k] = w0;
        }
        // side 0 walks right, side 1 left. after step m, mv holds at trace
        // j the trace j+m (j-m) moved to j, one trace a step, each with
        // the slope of the pair it crosses, and q the position the walk
        // from each sample of j has reached: a step right adds the slope
        // of the trace it leaves, a step left subtracts that of the trace
        // it lands on, and a read the walk takes past the first or last
        // sample is dropped. in place: trace j takes its next step from
        // trace j+1 (j-1) before that one takes its own.
        for side in 0..2 {
            for k in 0..np {
                let v: f64 = x[k].as_();
                mv[k] = if v.is_finite() { v } else { 0.0 };
                q[k] = (k % n1) as f64;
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
                    for i in 0..n1 {
                        let sp = self.slope.at(pan + pair * n1 + i);
                        let st = self.slope_at(pan + walk * n1, q[at + i]);
                        q[at + i] += if side == 0 { st } else { -st };
                        sig[i] = if side == 0 { -sp } else { sp };
                    }
                    let (xs, ys) = if from > j {
                        let (a, b) = mv.split_at_mut(from * n1);
                        (&b[..n1], &mut a[at..at + n1])
                    } else {
                        let (a, b) = mv.split_at_mut(at);
                        (&a[from * n1..], &mut b[..n1])
                    };
                    match plans {
                        Some(p) => p[side].apply(xs, ys, wk),
                        None => move_trace(xs, sig, ys, wk),
                    }
                    for k in at..at + n1 {
                        if !on_trace(q[k], n1) {
                            continue;
                        }
                        if bad && reads_bad(x, src * n1, n1, q[k]) {
                            acc[k] = f64::NAN;
                        }
                        acc[k] += wm * mv[k];
                        wsum[k] += wm;
                    }
                }
            }
        }
        for (k, o) in out.iter_mut().enumerate() {
            *o = U::of_f64(acc[k] / wsum[k]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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
}
