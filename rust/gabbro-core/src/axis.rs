// an axis of a hypercube: n samples from o in steps of d, with an optional
// label and unit; and snapping a computed origin or spacing to the decimal a
// person would write.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use crate::Positive;

/// One axis: sample count, interval, origin, and optional label and unit.
#[derive(Debug, Clone, PartialEq)]
pub struct Axis {
    pub n: usize,
    pub d: f64,
    pub o: f64,
    pub label: Option<String>,
    pub unit: Option<String>,
}

impl Axis {
    pub fn new(n: usize, d: f64, o: f64) -> Self {
        Axis {
            n,
            d,
            o,
            label: None,
            unit: None,
        }
    }

    /// The sampling interval of this axis, axis `k` (from 1) of its
    /// header, refused where it is not finite and above zero: the one
    /// check of the interval, for the tools that make one (rust/README.md
    /// lists them). gain, mutter and window make none: they read `d` as
    /// the header has it, as in C.
    pub fn interval(&self, k: usize) -> crate::Result<Positive> {
        match Positive::new(self.d) {
            Some(d) => Ok(d),
            None => crate::bail!(
                "axis {k} has no finite, positive sampling interval (d{k}={}); put d{k}= first",
                crate::token::double(self.d)
            ),
        }
    }
}

impl Default for Axis {
    fn default() -> Self {
        Axis::new(1, 1.0, 0.0)
    }
}

/// `v` rounded to 15 significant digits, so that `o + f * d` lands on
/// the decimal a person would write instead of a binary neighbor.
pub fn snap(v: f64) -> f64 {
    if !v.is_finite() {
        return v;
    }
    format!("{:.14e}", v).parse().unwrap_or(v)
}

/// `a + b` for an origin a window or a pad derives (`o + f d`): the
/// decimal the two name, not the residue of their rounding. Each operand
/// is off its decimal by up to 1.5 machine epsilons of the larger (the
/// product rounded once more), so the sum is rounded at the power of ten
/// at or above 3 epsilons of the larger, where that is coarser than its
/// own 15 digits; an origin that cancels is +0. As gb_snap_sum in
/// src/libgb/fmt.c.
pub fn snap_sum(a: f64, b: f64) -> f64 {
    let s = a + b;
    let m = a.abs().max(b.abs());
    if !s.is_finite() || m == 0.0 {
        return snap(s);
    }
    let em = (3.0 * f64::EPSILON * m).log10().ceil() as i32;
    if s != 0.0 && s.abs().log10().floor() as i32 - 14 >= em {
        return snap(s);
    }
    let Ok(dec) = usize::try_from(-em) else {
        return snap(s);
    };
    if dec > 340 {
        return snap(s);
    }
    let r: f64 = format!("{s:.dec$}").parse().unwrap_or(s);
    if r == 0.0 { 0.0 } else { snap(r) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_derived_origin_is_the_decimal_it_names() {
        for (a, b, want) in [
            (-2.0, 200.0 * 0.01, 0.0),
            (-0.8, 200.0 * 0.004, 0.0),
            (0.3, -3.0 * 0.1, 0.0),
            (-0.3, 3.0 * 0.1, 0.0),
            (0.2, -20.0 * 0.004, 0.12),
            (-2.0, 201.0 * 0.01, 0.01),
            (-0.8, 201.0 * 0.004, 0.004),
            (-2.0, 1.0 * 0.01, -1.99),
        ] {
            let got = snap_sum(a, b);
            assert_eq!(got, want, "{a} + {b}");
            assert!(!got.is_sign_negative() || want < 0.0, "{a} + {b} is -0");
        }
    }

    #[test]
    fn an_interval_must_be_finite_and_positive() {
        for d in [0.004, 1e300] {
            assert_eq!(
                Axis::new(8, d, 0.0).interval(1).map(Positive::get).ok(),
                Some(d),
                "{d}"
            );
        }
        for d in [0.0, -0.004, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            let e = Axis::new(8, d, 0.0)
                .interval(3)
                .expect_err("refused")
                .to_string();
            assert!(
                e.starts_with("axis 3 has no finite, positive sampling interval (d3="),
                "{d}: {e}"
            );
            assert!(e.ends_with("); put d3= first"), "{d}: {e}");
        }
    }

    #[test]
    fn snapping() {
        assert_eq!(snap(0.1 + 0.2), 0.3);
        assert_eq!(snap(300.0 * 0.004), 1.2);
    }
}
