// number formatting and parsing for header values: shortest round-trip tokens,
// written positionally, and strict integers.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/fmt.c (ADR 0006: read(write(x)) == x).

fn nonfinite(v: f64) -> String {
    if v.is_nan() {
        "nan".into()
    } else if v > 0.0 {
        "inf".into()
    } else {
        "-inf".into()
    }
}

/// The shortest positional token that reads back as exactly `v`: Rust's
/// own formatting, which never uses exponent form. Where two shortest
/// tokens read back alike (an exact tie, past 1e14 or so) it may pick
/// the other one from C's fmt.c, which rounds half to even; both read
/// back as `v`.
pub fn fmt_double(v: f64) -> String {
    if v.is_finite() { v.to_string() } else { nonfinite(v) }
}

/// The shortest positional token that reads back as exactly `v` in f32.
pub fn fmt_float(v: f32) -> String {
    if v.is_finite() { v.to_string() } else { nonfinite(v as f64) }
}

/// `v` rounded to 15 significant digits, so that `o + f * d` lands on
/// the decimal a person would write instead of a binary neighbour.
pub fn snap(v: f64) -> f64 {
    if !v.is_finite() {
        return v;
    }
    format!("{:.14e}", v).parse().unwrap_or(v)
}

/// An integer is an optional minus sign and decimal digits, nothing else.
pub fn parse_int64(s: &str) -> Option<i64> {
    let body = s.strip_prefix('-').unwrap_or(s);
    if body.is_empty() || !body.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
}

pub fn parse_int(s: &str) -> Option<i32> {
    parse_int64(s).and_then(|v| i32::try_from(v).ok())
}

/// A number, with surrounding blanks allowed; a magnitude past the range
/// of a double (1e999) is refused rather than read as infinity.
pub fn parse_double(s: &str) -> Option<f64> {
    let t = s.trim_matches(|c: char| c.is_ascii_whitespace());
    if t.is_empty() {
        return None;
    }
    let v: f64 = t.parse().ok()?;
    if v.is_infinite() {
        let word = t.trim_start_matches(['+', '-']).to_ascii_lowercase();
        if word != "inf" && word != "infinity" {
            return None;
        }
    }
    Some(v)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shortest_tokens() {
        assert_eq!(fmt_double(1.0), "1");
        assert_eq!(fmt_double(0.5), "0.5");
        assert_eq!(fmt_double(0.004), "0.004");
        assert_eq!(fmt_double(1e-5), "0.00001");
        assert_eq!(fmt_double(1234567.0), "1234567");
        assert_eq!(fmt_double(-0.0), "-0");
        assert_eq!(fmt_double(0.1 + 0.2), "0.30000000000000004");
        assert_eq!(fmt_float(0.1), "0.1");
    }

    #[test]
    fn every_token_reads_back_exactly() {
        let mut x: u64 = 0x9e3779b97f4a7c15;
        for _ in 0..200_000 {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            let (d, f) = (f64::from_bits(x), f32::from_bits(x as u32));
            if d.is_finite() {
                let t = fmt_double(d);
                assert!(!t.contains(['e', 'E']), "{t} is in exponent form");
                assert_eq!(parse_double(&t).map(f64::to_bits), Some(d.to_bits()), "{t}");
            }
            if f.is_finite() {
                assert_eq!(fmt_float(f).parse::<f32>().map(f32::to_bits), Ok(f.to_bits()));
            }
        }
        assert_eq!((fmt_double(f64::NAN), fmt_double(f64::NEG_INFINITY)), ("nan".into(), "-inf".into()));
    }

    #[test]
    fn snapping() {
        assert_eq!(snap(0.1 + 0.2), 0.3);
        assert_eq!(snap(300.0 * 0.004), 1.2);
    }

    #[test]
    fn integers() {
        assert_eq!(parse_int("-20"), Some(-20));
        assert_eq!(parse_int("+3"), None);
        assert_eq!(parse_int("3.0"), None);
        assert_eq!(parse_int("3000000000"), None);
        assert_eq!(parse_double(" 1e-3 "), Some(0.001));
        assert_eq!(parse_double("1e999"), None);
    }
}
