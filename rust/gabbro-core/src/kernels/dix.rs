// dix: interval velocity from rms velocity along axis 1, and back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dix/main.c; the forward step is written so
// close velocities do not cancel, where C's t1 a^2 - t0 b^2 does.

use crate::token;
use crate::{Positive, Real, Result, bail};

/// Dix's inversion along a time axis of `n1` samples from `o` in steps
/// of `d`, forward (rms to interval) or, with `inverse`, back.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Dix {
    pub n1: usize,
    pub o: f64,
    pub d: Positive,
    pub inverse: bool,
}

impl Dix {
    /// Each trace of `v` in place, in order; `first` is the index of its
    /// first trace among all the input's, for the refusals. The arithmetic
    /// is double for either type, and a float sample takes its value
    /// narrowed once. Refused, by trace and sample
    /// (counted from 1): a sample that is not a positive velocity, and an
    /// rms profile that falls fast enough to make a squared interval
    /// velocity negative.
    pub fn apply<T: Real>(&self, v: &mut [T], first: usize) -> Result<()> {
        let (n1, o, d) = (self.n1, self.o, self.d.get());
        for (k, tr) in v.chunks_exact_mut(n1).enumerate() {
            let at = first + k + 1;
            if let Some(i) = tr.iter().position(|&x| x.is_nan() || x <= T::zero()) {
                bail!(
                    "trace {at} holds {} at sample {}, not a velocity",
                    token::double(tr[i].as_()),
                    i + 1
                );
            }
            if !self.inverse {
                // w = t vrms^2, and vint^2 its slope; from the deep end, so
                // each step still reads the rms pair. the slope (t1 a^2 -
                // t0 b^2) / d, t0 = t1 - d, is b^2 + (t1/d)(a - b)(a + b):
                // a - b is exact for close velocities, where the two
                // products t1 a^2 and t0 b^2 cancel to their rounding
                for i in (1..n1).rev() {
                    let t1 = o + i as f64 * d;
                    let (a, b): (f64, f64) = (tr[i].as_(), tr[i - 1].as_());
                    let v2 = b * b + (t1 / d) * ((a - b) * (a + b));
                    if v2.is_nan() || v2 <= 0.0 {
                        bail!(
                            "trace {at} falls too fast into sample {}: Dix gives a negative squared interval velocity there",
                            i + 1
                        );
                    }
                    tr[i] = T::of_f64(v2.sqrt());
                }
            } else {
                // accumulate w and read it back; the first sample is its own rms
                let v0: f64 = tr[0].as_();
                let mut w = o * v0 * v0;
                for (i, s) in tr.iter_mut().enumerate().skip(1) {
                    let t = o + i as f64 * d;
                    let x: f64 = s.as_();
                    w += x * x * d;
                    *s = T::of_f64((w / t).sqrt());
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    #[test]
    fn two_layers_by_hand_and_back() {
        // vrms 1 and sqrt(5/2) on t = 1, 2 are vint 1 and 2
        let fwd = Dix {
            n1: 2,
            o: 1.0,
            d: pos(1.0),
            inverse: false,
        };
        let mut v = [1.0f64, 2.5f64.sqrt()];
        fwd.apply(&mut v, 0).unwrap();
        assert!(
            (v[0] - 1.0).abs() < 1e-15 && (v[1] - 2.0).abs() < 1e-15,
            "{v:?}"
        );
        let inv = Dix {
            inverse: true,
            ..fwd
        };
        inv.apply(&mut v, 0).unwrap();
        assert!((v[1] - 2.5f64.sqrt()).abs() < 1e-15, "{v:?}");
    }

    #[test]
    fn a_constant_rms_velocity_is_its_own_interval_velocity() {
        // 2001 samples of 1500 at 4 ms: every step is b^2 exactly, where
        // t1 a^2 - t0 b^2 left up to 3e-10 of rounding
        let fwd = Dix {
            n1: 2001,
            o: 0.0,
            d: pos(0.004),
            inverse: false,
        };
        let mut v = vec![1500.0f64; 2001];
        fwd.apply(&mut v, 0).unwrap();
        assert!(
            v.iter().all(|&x| x == 1500.0),
            "{:?}",
            v.iter().copied().fold(f64::NAN, f64::min)
        );
        // a rise of one part in 1e9 at 8 s: vint^2 = b^2 + 2000 (a - b)(a + b)
        let fwd = Dix {
            n1: 2,
            o: 7.996,
            d: pos(0.004),
            inverse: false,
        };
        let (a, b) = (1500.0f64 * (1.0 + 1e-9), 1500.0f64);
        let mut v = [b, a];
        fwd.apply(&mut v, 0).unwrap();
        let want = (b * b + 2000.0 * (a - b) * (a + b)).sqrt();
        assert!(
            (v[1] - want).abs() <= 2.0 * f64::EPSILON * want,
            "{} vs {want}",
            v[1]
        );
    }

    #[test]
    fn a_float_sample_is_narrowed_once() {
        let inv = Dix {
            n1: 3,
            o: 0.05,
            d: pos(0.05),
            inverse: true,
        };
        let x = [1500.0f32, 1700.25, 1900.5];
        let mut v = x;
        inv.apply(&mut v, 0).unwrap();
        let mut w = 0.05 * x[0] as f64 * x[0] as f64;
        for i in 1..3 {
            w += x[i] as f64 * x[i] as f64 * 0.05;
            assert_eq!(v[i], ((w / (0.05 + i as f64 * 0.05)).sqrt()) as f32);
        }
    }

    #[test]
    fn refusals_name_the_trace_and_sample() {
        let fwd = Dix {
            n1: 2,
            o: 1.0,
            d: pos(1.0),
            inverse: false,
        };
        let e = fwd.apply(&mut [1.0f32, 1.0, 2.0, 1.0], 0).unwrap_err();
        assert_eq!(
            e.message(),
            "trace 2 falls too fast into sample 2: Dix gives a negative squared interval velocity there"
        );
        let e = fwd.apply(&mut [1.0f64, f64::NAN], 4).unwrap_err();
        assert_eq!(e.message(), "trace 5 holds nan at sample 2, not a velocity");
        let e = fwd.apply(&mut [-0.5f32, 1.0], 0).unwrap_err();
        assert_eq!(
            e.message(),
            "trace 1 holds -0.5 at sample 1, not a velocity"
        );
    }

    #[test]
    fn numbers_print_as_the_c_tools_do() {
        assert_eq!(token::double(0.1f32 as f64), "0.10000000149011612");
        assert_eq!(token::double(1e20), "100000000000000000000");
        assert_eq!(token::double(-0.0), "-0");
        assert_eq!(token::double(f64::NEG_INFINITY), "-inf");
    }
}
