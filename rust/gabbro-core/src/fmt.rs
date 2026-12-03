// number formatting and parsing for header values: shortest round-trip tokens,
// written positionally, and strict integers.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/fmt.c (ADR 0006: read(write(x)) == x).

/// `v` laid out positionally (never in exponent form) with `prec`
/// significant digits, as `fmt_positional` in the C core does.
fn positional(v: f64, prec: usize) -> String {
    let e = format!("{:.*e}", prec - 1, v);
    let (mant, exp) = e.split_once('e').expect("exponent form");
    let ex: i32 = exp.parse().expect("exponent");
    let dig: Vec<u8> = mant.bytes().filter(|b| b.is_ascii_digit()).take(17).collect();
    let nd = dig.len() as i32;
    let mut out = String::with_capacity(nd as usize + 24);
    if v < 0.0 || (v == 0.0 && v.is_sign_negative()) {
        out.push('-');
    }
    if ex < 0 {
        out.push_str("0.");
        out.extend(std::iter::repeat_n('0', (-ex - 1) as usize));
        out.extend(dig.iter().map(|&b| b as char));
    } else {
        // the integer digits, then zeros past the last significant one
        let int = ex as usize + 1;
        out.extend(dig.iter().take(int).map(|&b| b as char));
        out.extend(std::iter::repeat_n('0', int.saturating_sub(dig.len())));
        if nd > ex + 1 {
            out.push('.');
            out.extend(dig[(ex + 1) as usize..].iter().map(|&b| b as char));
        }
    }
    out
}

fn nonfinite(v: f64) -> String {
    if v.is_nan() {
        "nan".into()
    } else if v > 0.0 {
        "inf".into()
    } else {
        "-inf".into()
    }
}

/// The shortest positional token that reads back as exactly `v`.
pub fn fmt_double(v: f64) -> String {
    if !v.is_finite() {
        return nonfinite(v);
    }
    for prec in 1..=17 {
        let cand = positional(v, prec);
        if cand.parse::<f64>().map(|b| b.to_bits() == v.to_bits()).unwrap_or(false) {
            return cand;
        }
    }
    positional(v, 17)
}

/// The shortest positional token that reads back as exactly `v` in f32.
pub fn fmt_float(v: f32) -> String {
    if !v.is_finite() {
        return nonfinite(v as f64);
    }
    for prec in 1..=9 {
        let cand = positional(v as f64, prec);
        if cand.parse::<f32>().map(|b| b.to_bits() == v.to_bits()).unwrap_or(false) {
            return cand;
        }
    }
    positional(v as f64, 9)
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
