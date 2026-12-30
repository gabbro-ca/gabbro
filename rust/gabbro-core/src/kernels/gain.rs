// gain: programmed gain along axis 1, a power of t, an exponential, and a
// power of the amplitude with its sign kept.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/gain/main.c.

use crate::token;
use crate::{Axis, Real, Result, bail};

/// The three exponents of a gain: out = sgn(v) |v|^gpow with
/// v = x t^tpow exp(epow t), t the axis-1 coordinate.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Gain {
    pub tpow: f64,
    pub epow: f64,
    pub gpow: f64,
}

impl Default for Gain {
    fn default() -> Self {
        Gain {
            tpow: 0.0,
            epow: 0.0,
            gpow: 1.0,
        }
    }
}

impl Gain {
    /// Refuses an exponent that is nan or inf, and a gain that changes
    /// nothing.
    pub fn validate(&self) -> Result<()> {
        for (key, v) in [
            ("tpow", self.tpow),
            ("epow", self.epow),
            ("gpow", self.gpow),
        ] {
            if !v.is_finite() {
                bail!("--{key}={} is not finite", token::double(v));
            }
        }
        if *self == Gain::default() {
            bail!("--tpow=0 --epow=0 --gpow=1 changes nothing");
        }
        Ok(())
    }

    /// The factor of each sample of a trace along `ax1`: exp(epow t),
    /// times t^tpow when tpow is not zero, which is zero where t is not
    /// positive.
    pub fn factors(&self, ax1: &Axis) -> Vec<f64> {
        (0..ax1.n)
            .map(|i| {
                let t = ax1.o + i as f64 * ax1.d;
                let mut f = (self.epow * t).exp();
                if self.tpow != 0.0 {
                    f *= if t > 0.0 { t.powf(self.tpow) } else { 0.0 };
                }
                f
            })
            .collect()
    }

    /// Whole traces of `fac.len()` samples gained in double, a float one
    /// narrowed once. Under a gpow other than 1 a zero (and a NaN, which
    /// is neither above nor below zero) becomes zero, as in the C tool.
    pub fn apply<T: Real>(&self, fac: &[f64], v: &mut [T]) {
        if v.is_empty() {
            return;
        }
        let n1 = fac.len();
        assert!(n1 > 0, "no factors for a trace");
        assert!(v.len().is_multiple_of(n1), "a partial trace");
        for trace in v.chunks_exact_mut(n1) {
            for (x, f) in trace.iter_mut().zip(fac) {
                let mut g = x.as_() * f;
                if self.gpow != 1.0 {
                    g = if g > 0.0 {
                        g.powf(self.gpow)
                    } else if g < 0.0 {
                        -(-g).powf(self.gpow)
                    } else {
                        0.0
                    };
                }
                *x = T::of_f64(g);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tpow_zeroes_where_t_is_not_positive() {
        let g = Gain {
            tpow: 2.0,
            ..Gain::default()
        };
        assert_eq!(g.factors(&Axis::new(4, 1.0, -1.0)), [0.0, 0.0, 1.0, 4.0]);
        let g = Gain {
            epow: 1.0,
            ..Gain::default()
        };
        assert_eq!(g.factors(&Axis::new(2, 1.0, 0.0)), [1.0, 1.0f64.exp()]);
    }

    #[test]
    fn gpow_keeps_the_sign_and_a_nan_becomes_zero() {
        let g = Gain {
            gpow: 0.5,
            ..Gain::default()
        };
        let mut v = [4.0f32, -9.0, 0.0, f32::NAN];
        g.apply(&[1.0, 1.0], &mut v);
        assert_eq!(v, [2.0, -3.0, 0.0, 0.0]);
        let g = Gain {
            tpow: 1.0,
            ..Gain::default()
        };
        let mut v = [f64::NAN, 2.0];
        g.apply(&[1.0, 3.0], &mut v);
        assert!(v[0].is_nan());
        assert_eq!(v[1], 6.0);
    }

    #[test]
    fn a_gain_of_nothing_or_of_nan_is_refused() {
        assert!(Gain::default().validate().is_err());
        assert!(
            Gain {
                epow: f64::NAN,
                ..Gain::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            Gain {
                gpow: 2.0,
                ..Gain::default()
            }
            .validate()
            .is_ok()
        );
    }
}
