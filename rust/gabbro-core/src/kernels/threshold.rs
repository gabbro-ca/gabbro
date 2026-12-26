// threshold: the small values zeroed, the rest kept or shrunk toward zero.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/threshold/main.c.

use crate::token;
use crate::{Real, Result, bail};

/// What a threshold does to the values it keeps.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Mode {
    /// kept as they are
    #[default]
    Hard,
    /// shrunk toward zero by the threshold, sgn(x) (|x| - value)
    Soft,
}

impl Mode {
    /// The names, as the C tool's mode= has them.
    pub const NAMES: [&str; 2] = ["hard", "soft"];
}

impl std::str::FromStr for Mode {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Mode> {
        Ok(match s {
            "hard" => Mode::Hard,
            "soft" => Mode::Soft,
            _ => bail!("--mode={s} is not hard or soft"),
        })
    }
}

/// A threshold on |x|, as given. A float input is held to it narrowed to
/// float, a double one to it as it is, as the C tool does.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Threshold {
    pub value: f64,
    pub mode: Mode,
}

impl Threshold {
    /// Refuses a threshold that is not finite, is negative, or is zero
    /// (which changes nothing under either mode).
    pub fn validate(&self) -> Result<()> {
        let v = self.value;
        if !v.is_finite() {
            bail!("--value={} is not finite", token::double(v));
        }
        if v < 0.0 {
            bail!("--value={v} is negative; the threshold is on |x|");
        }
        if v == 0.0 {
            bail!("--value=0 changes nothing");
        }
        Ok(())
    }

    /// Every sample with |x| below the threshold becomes zero; one at or
    /// above it is kept (hard) or shrunk by it (soft). A NaN stays a NaN.
    pub fn apply<T: Real>(&self, v: &mut [T]) {
        let thr = T::of_f64(self.value);
        for x in v.iter_mut() {
            let m = x.abs();
            if m < thr {
                *x = T::zero();
            } else if self.mode == Mode::Soft {
                *x = if *x > T::zero() { m - thr } else { thr - m };
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hard_keeps_the_threshold_itself_and_soft_shrinks() {
        let mut v = [-2.0f32, -0.5, 0.0, 1.0, 3.0];
        Threshold {
            value: 1.0,
            mode: Mode::Hard,
        }
        .apply(&mut v);
        assert_eq!(v, [-2.0, 0.0, 0.0, 1.0, 3.0]);
        let mut v = [-2.0f64, -0.5, 1.0, 3.0];
        Threshold {
            value: 1.0,
            mode: Mode::Soft,
        }
        .apply(&mut v);
        assert_eq!(v, [-1.0, 0.0, 0.0, 2.0]);
    }

    #[test]
    fn a_float_input_meets_the_threshold_narrowed_to_float() {
        let x = 0.1f64 as f32;
        let mut v = [x];
        Threshold {
            value: 0.1,
            mode: Mode::Hard,
        }
        .apply(&mut v);
        assert_eq!(v[0], x);
        let mut v = [0.1 - 1e-12f64];
        Threshold {
            value: 0.1,
            mode: Mode::Hard,
        }
        .apply(&mut v);
        assert_eq!(v[0], 0.0);
    }

    #[test]
    fn a_nan_stays_and_a_bad_threshold_is_refused() {
        let mut v = [f32::NAN];
        Threshold {
            value: 1.0,
            mode: Mode::Soft,
        }
        .apply(&mut v);
        assert!(v[0].is_nan());
        for bad in [0.0, -1.0, f64::INFINITY, f64::NAN] {
            assert!(
                Threshold {
                    value: bad,
                    mode: Mode::Hard
                }
                .validate()
                .is_err(),
                "{bad}"
            );
        }
        assert!("medium".parse::<Mode>().is_err());
    }
}
