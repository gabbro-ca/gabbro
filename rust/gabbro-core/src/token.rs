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
//! even; both read back as the value. A free key's float has one rule
//! more ([`key_double`]): a whole number takes `.0`, where C writes its
//! digits alone, so a header tells a float from an integer.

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

/// A double as a free key carries it, in a header, in `gb put`'s history
/// line and wherever a key's value is shown: [`double`]'s token, with
/// `.0` after it when it holds a whole number (`2.0`, `-0.0`,
/// `100000000000000000000.0`). The token then reads back as a float and
/// not as an integer, and needs no exponent form to do so. An axis's `d`
/// and `o` are floats wherever they are read, and keep [`double`]. `inf`,
/// `-inf` and `nan` are written as they are, and a header's reader keeps
/// them as those words.
pub fn key_double(v: f64) -> String {
    let mut t = double(v);
    if v.is_finite() && !t.contains('.') {
        t.push_str(".0");
    }
    t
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

    #[test]
    fn a_free_keys_float_has_a_decimal_point_and_no_exponent() {
        for (v, t) in [
            (2.0, "2.0"),
            (0.0, "0.0"),
            (-0.0, "-0.0"),
            (-7.0, "-7.0"),
            (1e20, "100000000000000000000.0"),
            (0.5, "0.5"),
            (1e-7, "0.0000001"),
            (123.456, "123.456"),
            (f64::INFINITY, "inf"),
            (f64::NEG_INFINITY, "-inf"),
            (f64::NAN, "nan"),
        ] {
            assert_eq!(key_double(v), t);
        }
        for v in [1e300, 5e-324, 2.0, -0.0, 9007199254740992.0] {
            let t = key_double(v);
            assert!(t.contains('.') && !t.contains(['e', 'E']), "{t}");
            assert_eq!(t.parse::<f64>().unwrap().to_bits(), v.to_bits());
        }
    }
}
