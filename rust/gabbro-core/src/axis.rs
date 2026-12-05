// an axis of a hypercube: n samples from o in steps of d, with an optional
// label and unit; the most axes there are; and snapping a computed origin
// or spacing to the decimal a person would write.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

/// The most axes a hypercube has (the nine a header describes).
pub const MAX_DIM: usize = 9;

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
        Axis { n, d, o, label: None, unit: None }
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn snapping() {
        assert_eq!(snap(0.1 + 0.2), 0.3);
        assert_eq!(snap(300.0 * 0.004), 1.2);
    }
}
