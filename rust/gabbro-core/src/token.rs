// token: a number as a header or a message writes it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of gb_fmt_double and gb_fmt_float in src/libgb/fmt.c.

//! The one way a number becomes text (ADR 0006): the shortest token that
//! reads back as exactly the value, positional, never in exponent form,
//! and `nan`, `inf` and `-inf` as C writes them. Rust's own formatting
//! is already the shortest positional token, so only nan needs a hand.
//! Where two shortest tokens read back alike (an exact tie, past 1e14 or
//! so) it may pick the other one from C's fmt.c, which rounds half to
//! even; both read back as the value.

/// A double as a header carries it.
pub fn double(v: f64) -> String {
    if v.is_nan() {
        "nan".into()
    } else {
        v.to_string()
    }
}

/// A float as a header carries it: the shortest token that reads back
/// as the float, which can be shorter than its double's.
pub fn float(v: f32) -> String {
    if v.is_nan() {
        "nan".into()
    } else {
        v.to_string()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_token_is_positional_and_reads_back() {
        assert_eq!(double(f64::NAN), "nan");
        assert_eq!(double(f64::INFINITY), "inf");
        assert_eq!(double(f64::NEG_INFINITY), "-inf");
        assert_eq!(double(1e-7), "0.0000001");
        assert_eq!(double(0.1), "0.1");
        assert_eq!(float(0.72717726), "0.72717726");
        assert_eq!(float(-0.0), "-0");
        assert_eq!(float(f32::NAN), "nan");
        for v in [1e300, 5e-324, 123.456, -0.0] {
            assert_eq!(double(v).parse::<f64>().unwrap().to_bits(), v.to_bits());
        }
    }
}
