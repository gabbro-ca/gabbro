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

/// Whether two decimal tokens spell the same number: the same sign, the
/// same significant digits and the same power of ten, whatever the form
/// (`0.50` and `5e-1`, `1E5` and `100000.0`, `.5` and `0.5`). The digits
/// are compared as text and the powers as integers, with no arithmetic
/// on a float, so a token with more digits than a double holds is the
/// same as another only when that one spells every one of them. Every
/// zero of one sign is one number. A token that is no decimal number (a
/// word, `inf`, hex, one with a blank in it) is the same as nothing, and
/// so is one whose power of ten is past what an i128 counts.
pub fn same_decimal(a: &str, b: &str) -> bool {
    matches!((decimal(a), decimal(b)), (Some(x), Some(y)) if x == y)
}

/// A decimal token (an optional sign, digits with at most one point among
/// them, an optional `e` or `E` and a signed power) as its sign, its
/// significant digits with no zero at either end, and the power of ten
/// `p` that makes it `0.<digits> x 10^p`. Zero is no digits and power 0.
fn decimal(s: &str) -> Option<(bool, Vec<u8>, i128)> {
    /// Whether `b` opens with a minus sign, and `b` past its sign.
    fn signed(b: &[u8]) -> (bool, &[u8]) {
        match b {
            [b'-', rest @ ..] => (true, rest),
            [b'+', rest @ ..] => (false, rest),
            rest => (false, rest),
        }
    }
    let run = |b: &[u8]| b.iter().take_while(|c| c.is_ascii_digit()).count();
    let (negative, body) = signed(s.as_bytes());
    let (whole, rest) = body.split_at(run(body));
    let (frac, rest) = match rest {
        [b'.', after @ ..] => after.split_at(run(after)),
        rest => (&[][..], rest),
    };
    if whole.is_empty() && frac.is_empty() {
        return None;
    }
    // the power typed: a sign and one digit at least, nothing after them
    let (down, power) = match rest {
        [] => (false, &b"0"[..]),
        [b'e' | b'E', power @ ..] => signed(power),
        _ => return None,
    };
    if power.is_empty() || !power.iter().all(u8::is_ascii_digit) {
        return None;
    }
    // a zero at the front moves the point one place, one at the end none
    let mut digits: Vec<u8> = whole
        .iter()
        .chain(frac)
        .copied()
        .skip_while(|&c| c == b'0')
        .collect();
    let lead = whole.len() + frac.len() - digits.len();
    digits.truncate(
        digits
            .iter()
            .rposition(|&c| c != b'0')
            .map_or(0, |last| last + 1),
    );
    if digits.is_empty() {
        return Some((negative, digits, 0));
    }
    let typed = power.iter().try_fold(0i128, |p, c| {
        p.checked_mul(10)?.checked_add(i128::from(c - b'0'))
    })?;
    let typed = if down { -typed } else { typed };
    let point = i128::try_from(whole.len()).ok()? - i128::try_from(lead).ok()?;
    Some((negative, digits, typed.checked_add(point)?))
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

    /// The comparison says `want` of `a` and `b`, either way round.
    fn same(a: &str, b: &str, want: bool) {
        assert_eq!(same_decimal(a, b), want, "{a} and {b}");
        assert_eq!(same_decimal(b, a), want, "{b} and {a}");
    }

    #[test]
    fn two_tokens_are_one_decimal_whatever_their_form() {
        for (a, b) in [
            ("0.50", "0.5"),
            ("1e-3", "0.001"),
            ("5.", "5.0"),
            (".5", "0.5"),
            ("1E5", "100000.0"),
            ("1e20", "100000000000000000000.0"),
            ("2013.10", "2013.1"),
            ("+0.5", "0.5"),
            ("0005", "5"),
            ("50e-1", "5"),
            ("0.0005e4", "5"),
            ("1e+2", "100"),
            ("1.5E+3", "1500"),
            ("-1.50e2", "-150.0"),
            ("-.5", "-0.5"),
            ("1e-0", "1"),
            ("12.e1", "120"),
            ("00.10e01", "1"),
            ("7", "7"),
        ] {
            same(a, b, true);
        }
    }

    #[test]
    fn every_spelling_of_zero_is_the_zero_of_its_sign() {
        let far = "9".repeat(60);
        let plus = [
            "0".to_string(),
            "0.0".into(),
            ".0".into(),
            "0.".into(),
            "00".into(),
            "+0".into(),
            "0e0".into(),
            "0E-7".into(),
            "0.000e999".into(),
            format!("0e{far}"),
            format!("0.0e-{far}"),
        ];
        let minus = ["-0", "-0.0", "-.0", "-0.", "-0e5", "-0.00E-3"];
        for a in &plus {
            for b in &plus {
                same(a, b, true);
            }
            for b in minus {
                same(a, b, false);
            }
            // zero is no other number, however small
            same(a, "0.000000000000000000001", false);
            same(a, "1e-999", false);
        }
        for a in minus {
            for b in minus {
                same(a, b, true);
            }
        }
    }

    #[test]
    fn a_digit_a_sign_or_a_power_of_ten_apart_is_another_decimal() {
        for (a, b) in [
            ("1362117600.123456789", "1362117600.1234567"),
            ("0.10000000000000001", "0.1"),
            ("123456789012345678.5", "123456789012345680.0"),
            ("1", "10"),
            ("1e5", "1e6"),
            ("-1", "1"),
            ("0.1", "0.01"),
            ("1.5", "15"),
            ("12", "21"),
            ("1e999", "1e998"),
            ("1e-999", "1e-998"),
        ] {
            same(a, b, false);
        }
    }

    #[test]
    fn long_digit_strings_and_far_powers_are_compared_exactly() {
        let nines = "9".repeat(5000);
        same(&nines, &format!("{nines}.000"), true);
        same(&nines, &format!("0.{nines}e5000"), true);
        same(&nines, &format!("{}8", &nines[1..]), false);
        same(&format!("1{}", "0".repeat(400)), "1e400", true);
        same(&format!("0.{}1", "0".repeat(400)), "1e-401", true);
        same(&format!("0.{}1", "0".repeat(400)), "1e-400", false);
        // past a double's range either way
        same("1e999", "10e998", true);
        same("1e-999", "0.1e-998", true);
        // a power of ten past what the comparison counts in is equal to
        // nothing, itself included: never taken for a number it is not
        let far = format!("1e{}", "9".repeat(60));
        same(&far, &far, false);
        same(&format!("1e-{}", "9".repeat(60)), "0.0", false);
    }

    #[test]
    fn what_is_no_decimal_number_is_equal_to_nothing() {
        for s in [
            "", "+", "-", ".", "-.", "e5", "1e", "1e+", "1.2.3", "0x10", "1_000", "1,5", "inf",
            "nan", "NAN", "Infinity", " 1", "1 ", "1e5.0", "--1", "1f", "1e 5", "\u{663}",
        ] {
            same(s, s, false);
            same(s, "1", false);
        }
    }

    #[test]
    fn a_doubles_token_is_the_decimal_of_its_exponent_form_and_of_no_neighbour() {
        let mut x: u64 = 0x9e3779b97f4a7c15;
        for _ in 0..20_000 {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            let (d, next) = (f64::from_bits(x), f64::from_bits(x ^ 1));
            if d.is_finite() && next.is_finite() {
                same(&key_double(d), &format!("{d:e}"), true);
                same(&key_double(d), &format!("{d:E}"), true);
                same(&key_double(d), &key_double(next), false);
            }
        }
    }
}
