// disfil: element values as text, each line led by the index of its first.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/disfil/main.c, and gb_fmt_double and
// gb_fmt_float in src/libgb/fmt.c.

/// The shortest token that reads back as `v`, positional, never an
/// exponent, and nan, inf and -inf (ADR 0006): as a header carries a
/// double.
pub fn fmt_double(v: f64) -> String {
    if v.is_nan() {
        "nan".into()
    } else if v.is_infinite() {
        (if v > 0.0 { "inf" } else { "-inf" }).into()
    } else {
        v.to_string()
    }
}

/// The shortest token that reads back as the float `v`, positional.
pub fn fmt_float(v: f32) -> String {
    if v.is_finite() { v.to_string() } else { fmt_double(f64::from(v)) }
}

/// A listing being written: where it is and how many values a line holds.
#[derive(Debug, Clone, PartialEq)]
pub struct Listing {
    pos: u64,
    per_line: usize,
    col: usize,
}

/// One sample, whatever its type: a real, a complex pair, or an
/// integer.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Sample {
    F32(f32),
    F64(f64),
    C32(f32, f32),
    C64(f64, f64),
    Int(i128),
}

impl Sample {
    /// The sample as a listing shows it, in its column: a float as its
    /// shortest token right in 12, a complex pair in 20, an integer in 13.
    fn cell(self) -> String {
        match self {
            Sample::F32(v) => format!(" {:>12}", fmt_float(v)),
            Sample::F64(v) => format!(" {:>12}", fmt_double(v)),
            Sample::C32(re, im) => format!(" {:>20}", format!("({},{})", fmt_float(re), fmt_float(im))),
            Sample::C64(re, im) => format!(" {:>20}", format!("({},{})", fmt_double(re), fmt_double(im))),
            Sample::Int(v) => format!("{v:13}"),
        }
    }
}

impl Listing {
    /// A listing of `per_line` values a line.
    pub fn new(per_line: usize) -> Listing {
        Listing { pos: 0, per_line: per_line.max(1), col: 0 }
    }

    /// The values a line holds when none is asked for: 3 complex, 5 else.
    pub fn default_per_line(complex: bool) -> usize {
        if complex { 3 } else { 5 }
    }

    /// One sample onto `s`, a line led by the index of its first.
    pub fn push(&mut self, v: Sample, s: &mut String) {
        if self.col == 0 {
            s.push_str(&format!("{:4}: ", self.pos));
        }
        s.push_str(&v.cell());
        self.pos += 1;
        self.col += 1;
        if self.col == self.per_line {
            s.push('\n');
            self.col = 0;
        }
    }

    /// The end of the last line, when it is not full.
    pub fn finish(&mut self, s: &mut String) {
        if self.col != 0 {
            s.push('\n');
            self.col = 0;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn values_line_up_under_their_index() {
        let mut l = Listing::new(5);
        let mut s = String::new();
        for v in [0.0f32, 0.0, 3.0, 0.0, 0.0, 0.1] {
            l.push(Sample::F32(v), &mut s);
        }
        l.finish(&mut s);
        assert_eq!(s, "   0:             0            0            3            0            0\n   5:           0.1\n");
        let mut s = String::new();
        Listing::new(3).push(Sample::Int(-7), &mut s);
        assert_eq!(s, "   0:            -7");
        let mut s = String::new();
        Listing::new(3).push(Sample::C32(1.5, -2.0), &mut s);
        assert_eq!(s, format!("   0:  {:>20}", "(1.5,-2)"));
    }

    #[test]
    fn tokens_are_positional_and_shortest() {
        assert_eq!(fmt_float(0.72717726), "0.72717726");
        assert_eq!(fmt_float(1e-7), "0.0000001");
        assert_eq!(fmt_float(-0.0), "-0");
        assert_eq!(fmt_double(f64::NAN), "nan");
        assert_eq!(fmt_double(1e23), "100000000000000000000000");
    }
}
