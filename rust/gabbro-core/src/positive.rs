// a float that is finite and above zero, as NonZeroUsize is a count that
// is not zero: an interval, a frequency or a velocity a tool divides by.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fmt;

/// A finite `f64` above zero. Made only through [`Positive::new`], so a
/// kernel that takes one needs no check of its own: NaN, the infinities,
/// zero (either sign) and anything negative are refused where the value
/// comes in, by clap's parser for an option and by [`crate::Axis::interval`]
/// for a header.
#[derive(Debug, Clone, Copy, PartialEq, PartialOrd)]
pub struct Positive(f64);

impl Positive {
    /// `v`, if it is finite and above zero.
    pub const fn new(v: f64) -> Option<Positive> {
        if v.is_finite() && v > 0.0 {
            Some(Positive(v))
        } else {
            None
        }
    }

    /// The value as a plain `f64`, for the arithmetic.
    pub const fn get(self) -> f64 {
        self.0
    }
}

impl From<Positive> for f64 {
    fn from(p: Positive) -> f64 {
        p.0
    }
}

/// The value as a header writes it.
impl fmt::Display for Positive {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&crate::token::double(self.0))
    }
}

/// `v` as a [`Positive`], for a test's literal.
#[cfg(test)]
pub(crate) fn pos(v: f64) -> Positive {
    Positive::new(v).expect("a positive literal")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_finite_value_above_zero_is_positive() {
        for v in [f64::MIN_POSITIVE, f64::from_bits(1), 0.004, 1e300, f64::MAX] {
            assert_eq!(Positive::new(v).map(Positive::get), Some(v), "{v}");
        }
        for v in [
            0.0,
            -0.0,
            -0.004,
            -f64::MIN_POSITIVE,
            f64::NAN,
            -f64::NAN,
            f64::INFINITY,
            f64::NEG_INFINITY,
        ] {
            assert_eq!(Positive::new(v), None, "{v}");
        }
    }
}
