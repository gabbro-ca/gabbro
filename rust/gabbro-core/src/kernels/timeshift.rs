// timeshift: each trace shifted along axis 1 by its own amount, whole
// samples moved and the rest interpolated by the shift theorem or
// linearly.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/timeshift/main.c; the transform length is
// fft::good_size's rather than C's, and the traces run in parallel.

//! What lies at sample t of a trace lies at t + s of the output, s its
//! shift in samples: a positive shift delays the trace. Samples moved in
//! from beyond the ends are zero, and samples moved past them are
//! dropped.

use std::f64::consts::PI;

use super::fft::{Complex, RealFft, RealScratch, good_size};
use crate::token;
use crate::{Positive, Real, Result, bail};

/// Samples of zeros kept on each side of a trace for the tails of the
/// shift theorem's interpolation.
pub const TAIL: usize = 32;
/// A shift this near a whole number of samples moves samples, and one
/// from a float table four float units in the last place of the shift
/// nearer more.
const WHOLE: f64 = 1e-9;

/// How a shift that is not a whole number of samples is made.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Interp {
    /// The phase ramp of the shift theorem on the trace padded with zeros.
    Fft,
    /// Between the two samples around each output time.
    Linear,
}

impl Interp {
    pub const NAMES: [&str; 2] = ["fft", "linear"];
}

impl std::str::FromStr for Interp {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Interp> {
        Ok(match s {
            "fft" => Interp::Fft,
            "linear" => Interp::Linear,
            _ => bail!("--interp={s} is not fft or linear"),
        })
    }
}

/// Each trace's shift as whole samples `m` and what is left, `f`, or
/// None for `f` when the shift is near enough a whole number of samples
/// to move samples.
#[derive(Debug, Clone, PartialEq)]
pub struct Shifts(Vec<(i64, Option<f64>)>);

impl Shifts {
    /// The shifts `table` (in axis-1 units) times `scale`, in samples of
    /// `d`, refused where one is not finite or is past any trace. A
    /// `float_table` holds 0.008 as 0.00800000038, 2.0000001 samples of
    /// 0.004, so its shifts move samples within four float ulps more.
    pub fn new(table: &[f64], scale: f64, d: Positive, float_table: bool) -> Result<Shifts> {
        let d = d.get();
        let ulp = if float_table {
            4.0 * f64::from(f32::EPSILON)
        } else {
            0.0
        };
        table
            .iter()
            .enumerate()
            .map(|(j, &t)| {
                let s = t * scale;
                if !s.is_finite() {
                    bail!("the shift of trace {j} is not finite: --shifts needs a time for every trace");
                }
                let s = s / d;
                if s.abs() > 9.0e15 {
                    bail!("the shift of trace {j}, {}, is past any trace's length", token::double(s * d));
                }
                let m = s.round_ties_even();
                let f = s - m;
                Ok((m as i64, (f.abs() > WHOLE + ulp * s.abs()).then_some(f)))
            })
            .collect::<Result<_>>()
            .map(Shifts)
    }

    /// How many shifts there are, one for each trace.
    pub fn len(&self) -> usize {
        self.0.len()
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

/// The trace `x`, zero beyond its ends, at sample `t`, in double.
fn at<T: Real>(x: &[T], t: i64) -> f64 {
    usize::try_from(t)
        .ok()
        .and_then(|t| x.get(t))
        .map_or(0.0, |v| v.as_())
}

/// How a shift of part of a sample is made, decided once for the table.
enum Method {
    /// Every shift moves samples.
    Whole,
    Linear,
    /// The shift theorem, on the trace padded with [`TAIL`] zeros at each
    /// end and to a length the transform takes fast.
    Fft(RealFft),
}

/// The shifts of every trace of `n` samples, and how a shift of part of a
/// sample is made.
pub struct Shifter {
    shifts: Shifts,
    method: Method,
    n: usize,
}

/// One thread's rows for a [`Shifter`]: the transform's, when it has one.
pub struct Work(Option<RealScratch>);

impl Shifter {
    /// Refused only when a trace of `n` samples padded for the transform
    /// is past any length.
    pub fn new(shifts: Shifts, interp: Interp, n: usize) -> Result<Shifter> {
        let method = match interp {
            _ if shifts.0.iter().all(|(_, f)| f.is_none()) => Method::Whole,
            Interp::Linear => Method::Linear,
            Interp::Fft => match n.checked_add(2 * TAIL) {
                Some(padded) => Method::Fft(RealFft::new(good_size(padded))),
                None => bail!("axis 1 is too long to transform"),
            },
        };
        Ok(Shifter { shifts, method, n })
    }

    /// How many traces are shifted wholly past their ends, so are zero:
    /// past the trace for a whole or linear shift, and past the tails the
    /// padding keeps for the shift theorem.
    pub fn gone(&self) -> usize {
        let n = self.n as i64;
        let reach = match self.method {
            Method::Fft(_) => n + TAIL as i64,
            _ => n + 1,
        };
        self.shifts
            .0
            .iter()
            .filter(|&&(m, f)| m.abs() >= if f.is_some() { reach } else { n })
            .count()
    }

    /// A thread's rows.
    pub fn work(&self) -> Work {
        Work(match &self.method {
            Method::Fft(fft) => Some(fft.scratch()),
            _ => None,
        })
    }

    /// `out` = the trace `x` shifted by trace `j`'s shift.
    ///
    /// # Panics
    ///
    /// If `x` is not of the trace length the shifts were made for, or
    /// `out` not of its length.
    pub fn trace<T: Real>(&self, j: usize, x: &[T], work: &mut Work, out: &mut [T]) {
        assert_eq!(x.len(), self.n, "a trace of another length than its shifts");
        assert_eq!(
            out.len(),
            x.len(),
            "an output of another length than the trace"
        );
        let (m, f) = self.shifts.0[j];
        match (f, &self.method, work.0.as_mut()) {
            (None, _, _) => {
                // out[i] = x[i - m], zero where i - m is off the trace
                let n = x.len() as i64;
                let lo = m.clamp(0, n) as usize;
                let hi = (n + m.min(0)).max(lo as i64) as usize;
                out.fill(T::zero());
                if lo < hi {
                    out[lo..hi]
                        .copy_from_slice(&x[(lo as i64 - m) as usize..(hi as i64 - m) as usize]);
                }
            }
            (Some(f), Method::Fft(fft), Some(w)) => {
                let nf = fft.len();
                fft.load(w, x);
                fft.forward(w);
                for (k, c) in w.spec.iter_mut().enumerate().skip(1).take((nf - 1) / 2) {
                    let (s, co) = (2.0 * PI * k as f64 * f / nf as f64).sin_cos();
                    *c *= Complex::new(co, -s);
                }
                if nf.is_multiple_of(2) {
                    w.spec[nf / 2].re *= (PI * f).cos();
                }
                fft.inverse(w);
                let scale = 1.0 / nf as f64;
                let (n, tail) = (x.len() as i64, TAIL as i64);
                for (i, o) in out.iter_mut().enumerate() {
                    let t = i as i64 - m;
                    let v = if (0..n + tail).contains(&t) {
                        w.real[t as usize]
                    } else if (-tail..0).contains(&t) {
                        w.real[(t + nf as i64) as usize]
                    } else {
                        0.0
                    };
                    *o = T::of_f64(v * scale);
                }
            }
            (Some(f), Method::Linear, _) => {
                for (i, o) in out.iter_mut().enumerate() {
                    let t = i as i64 - m;
                    // x at t - f: between t - 1 and t for f > 0, t and
                    // t + 1 for f < 0
                    *o = T::of_f64(if f > 0.0 {
                        f * at(x, t - 1) + (1.0 - f) * at(x, t)
                    } else {
                        (1.0 + f) * at(x, t) - f * at(x, t + 1)
                    });
                }
            }
            (Some(_), _, _) => unreachable!("a shift of part of a sample has its method and rows"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn shifted(x: &[f64], s: f64, interp: Interp) -> Vec<f64> {
        let sh = Shifter::new(
            Shifts::new(&[s], 1.0, pos(1.0), false).unwrap(),
            interp,
            x.len(),
        )
        .unwrap();
        let mut out = vec![0.0; x.len()];
        sh.trace(0, x, &mut sh.work(), &mut out);
        out
    }

    #[test]
    fn a_whole_shift_moves_the_samples_exactly() {
        let x: Vec<f64> = (0..10).map(|k| k as f64 + 0.5).collect();
        for s in [-12.0, -3.0, 0.0, 2.0, 9.0, 10.0] {
            let want: Vec<f64> = (0..10).map(|i| at(&x, i - s as i64)).collect();
            assert_eq!(shifted(&x, s, Interp::Fft), want, "{s}");
            assert_eq!(shifted(&x, s, Interp::Linear), want, "{s}");
        }
    }

    #[test]
    fn half_a_sample_linear_shares_a_spike() {
        let mut x = vec![0.0; 6];
        x[2] = 1.0;
        assert_eq!(
            shifted(&x, 0.5, Interp::Linear),
            [0.0, 0.0, 0.5, 0.5, 0.0, 0.0]
        );
        assert_eq!(
            shifted(&x, -0.5, Interp::Linear),
            [0.0, 0.5, 0.5, 0.0, 0.0, 0.0]
        );
    }

    #[test]
    fn the_shift_theorem_moves_a_band_limited_trace_exactly() {
        // a sine under a Gaussian, so zero at the ends and well below
        // Nyquist, shifted by fractions of a sample both ways
        let n = 200;
        let g = |t: f64| (-((t - 100.0) / 18.0).powi(2)).exp() * (0.21 * t).sin();
        let x: Vec<f64> = (0..n).map(|t| g(t as f64)).collect();
        for s in [2.3, -7.6] {
            let got = shifted(&x, s, Interp::Fft);
            for (i, v) in got.iter().enumerate() {
                assert!(
                    (v - g(i as f64 - s)).abs() < 1e-6,
                    "{s} {i}: {v} {}",
                    g(i as f64 - s)
                );
            }
        }
    }

    #[test]
    fn a_shift_not_finite_or_past_any_trace_is_refused() {
        let e = |t: f64, scale: f64| {
            Shifts::new(&[0.0, t], scale, pos(0.004), false)
                .unwrap_err()
                .to_string()
        };
        assert_eq!(
            e(f64::NAN, 1.0),
            "the shift of trace 1 is not finite: --shifts needs a time for every trace"
        );
        assert_eq!(
            e(1e300, 1e10),
            "the shift of trace 1 is not finite: --shifts needs a time for every trace"
        );
        assert!(e(1e14, 1.0).starts_with("the shift of trace 1, 100000000000000, is past"));
        let f = Shifts::new(&[f64::from(0.008f32)], 1.0, pos(0.004), true).unwrap();
        assert_eq!(f.0, [(2, None)]);
        let d = Shifts::new(&[f64::from(0.008f32)], 1.0, pos(0.004), false).unwrap();
        assert!(d.0[0].1.is_some());
    }

    #[test]
    fn every_trace_shifted_to_zeros_is_counted() {
        let table = [40.0, 3.0, -39.5, -40.5, 50.0, 8.0, 9.5];
        let gone = |interp| {
            Shifter::new(
                Shifts::new(&table, 1.0, pos(1.0), false).unwrap(),
                interp,
                8,
            )
            .unwrap()
            .gone()
        };
        // fft: the whole shifts 40, 50 and 8, and -39.5 and -40.5, which
        // round to -40, 8 + TAIL samples
        assert_eq!(gone(Interp::Fft), 5);
        // linear: every one but 3, 9.5 rounding to 10
        assert_eq!(gone(Interp::Linear), 6);
        let x: Vec<f64> = (1..=8).map(f64::from).collect();
        for (s, interp) in [
            (-40.5, Interp::Fft),
            (9.5, Interp::Linear),
            (-39.5, Interp::Linear),
        ] {
            assert!(
                shifted(&x, s, interp).iter().all(|&v| v == 0.0),
                "{s} {interp:?}"
            );
        }
    }
}
