// put: header keys bound as given, the samples left alone.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/put/main.c, with the key and value rules of
// bind() in src/cli/gbcli.c and gb_hdr_key_ok in src/libgb/hdr.c.

use crate::axis::Axis;
use crate::meta::{MAX_AXES, Meta, long_int, numbered, parse_double, parse_int64, typed};
use crate::token;
use crate::{Result, bail};

/// The header keys `gb put` binds, in the order given, each with its
/// value as typed. A value of None is a key given with no value.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Put {
    pub keys: Vec<(String, Option<String>)>,
}

/// A key a reader binds as that one key: letters, digits and
/// underscores, not starting with a digit.
pub fn key_ok(k: &str) -> bool {
    !k.is_empty()
        && k.bytes()
            .enumerate()
            .all(|(i, c)| c == b'_' || c.is_ascii_alphabetic() || (i > 0 && c.is_ascii_digit()))
}

/// The axis an axis key names (`n3`, `label1`), and its stem.
fn axis_key(k: &str) -> Option<(&str, usize)> {
    ["n", "d", "o", "label", "unit"]
        .into_iter()
        .find_map(|stem| {
            numbered(k, stem)
                .filter(|&ax| ax <= MAX_AXES)
                .map(|ax| (stem, ax))
        })
}

/// A value as the history line carries it: as the header carries it,
/// not as it was typed (rsf-v1.md). For a free key that is the token
/// the header's writer gives the value [`typed`] makes of it, text
/// without its quotes, so the two lines of one file agree: `007` as
/// typed, `+5` as `5`, `1e-3` as `0.001`, `2.0` as `2.0`. An axis's key
/// is written by the axis's own writer: a number that is not an integer
/// as [`token::double`] gives it (`d1=2.0` as `2`), anything else as
/// given.
pub fn stamp_value(key: &str, v: &str) -> String {
    if axis_key(key).is_none() {
        return typed(v).to_string();
    }
    let t = v.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    match (parse_int64(v), parse_double(v)) {
        (None, Some(x)) if !long_int(t) => token::double(x),
        _ => v.to_string(),
    }
}

/// A label or unit of the value typed for it: one that reads as a number
/// is stored as C's put stores it, an integer as its digits (`007` as
/// `7`) and a float as [`token::double`] gives it (`1e3` as `1000`, and
/// `1362117600.123456789` as the double's `1362117600.1234567`); an
/// integer past int64 and anything else is stored as given. This is the
/// axis's own rule, read from the text typed and not from [`typed`],
/// whose rule for a free key it does not follow.
fn axis_text(val: &str) -> String {
    let t = val.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    if let Ok(i) = t.parse::<i64>() {
        return i.to_string();
    }
    match parse_double(t)
        .filter(|_| !long_int(t) && !t.ends_with(|c: char| c.is_ascii_whitespace()))
    {
        Some(x) => token::double(x),
        None => val.to_string(),
    }
}

impl Put {
    /// Refuse what no input could take: a name that is not a key, a key
    /// given twice or with no value, a d or o that is not a number, and
    /// an n that is not a positive count. What a format can't hold (a
    /// key RSF keeps for the binary, a key it would read as prose) is
    /// its writer's to refuse, and what the reference RSF reader would
    /// read wrong in a value is steps::put_check's.
    pub fn validate(&self) -> Result<()> {
        for (i, (key, val)) in self.keys.iter().enumerate() {
            if !key_ok(key) {
                bail!(
                    "a parameter name is letters, digits and underscores, not starting with a digit; this one \
                     would be read from a header as something else"
                );
            }
            let Some(val) = val else {
                bail!("--{key} sets a header key and takes a value: --{key}=VALUE")
            };
            if let Some((_, Some(had))) = self.keys[..i].iter().find(|(k, _)| k == key) {
                bail!("--{key} is given twice, as {had} and as {val}; say it once");
            }
        }
        for (key, val) in &self.keys {
            let val = val.as_deref().unwrap_or_default();
            if matches!(axis_key(key), Some(("d" | "o", _))) && parse_double(val).is_none() {
                bail!("--{key}={val} is not a number");
            }
        }
        for ax in 1..=MAX_AXES {
            if let Some(v) = self.value(&format!("n{ax}"))
                && parse_int64(v).is_none_or(|n| n < 1)
            {
                bail!("--n{ax} must be a positive count");
            }
        }
        Ok(())
    }

    fn value(&self, key: &str) -> Option<&str> {
        self.keys
            .iter()
            .find(|(k, _)| k == key)
            .and_then(|(_, v)| v.as_deref())
    }

    /// The header `m` becomes: each key bound in the order given, an axis
    /// key on its axis (an n past the last axis adds the axes up to it),
    /// any other as a free key. Refused when the counts multiply to other
    /// than the element count of `m`: put never resizes.
    pub fn apply(&self, m: &Meta) -> Result<Meta> {
        let mut out = m.clone();
        let mut total: u128 = 1;
        for ax in 1..=MAX_AXES {
            let n = match self.value(&format!("n{ax}")).and_then(parse_int64) {
                Some(n) => n as u128,
                None => m.axes.get(ax - 1).map_or(1, |a| a.n as u128),
            };
            total = total.saturating_mul(n);
        }
        let size: u128 = m.counts().iter().map(|&n| n as u128).product();
        if total != size {
            bail!(
                "the axes multiply to {total} elements but the binary holds {size}; put never resizes"
            );
        }
        let ndim = (1..=MAX_AXES)
            .rev()
            .find(|ax| self.value(&format!("n{ax}")).is_some())
            .unwrap_or(0);
        if ndim > out.axes.len() {
            out.axes.resize(ndim, Axis::default());
        }
        for (key, val) in &self.keys {
            let val = val.as_deref().unwrap_or_default();
            let v = typed(val);
            match axis_key(key) {
                // an axis key past the last axis binds no axis
                Some((_, ax)) if ax > out.axes.len() => {}
                Some((stem, ax)) => {
                    let a = &mut out.axes[ax - 1];
                    match stem {
                        "n" => {
                            a.n = v
                                .as_int()
                                .and_then(|n| usize::try_from(n).ok())
                                .unwrap_or(a.n)
                        }
                        "d" => a.d = v.as_f64().unwrap_or(a.d),
                        "o" => a.o = v.as_f64().unwrap_or(a.o),
                        "label" => a.label = Some(axis_text(val)),
                        _ => a.unit = Some(axis_text(val)),
                    }
                }
                None => out.set(key, v)?,
            }
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::meta::Value;

    fn put(kv: &[(&str, &str)]) -> Put {
        Put {
            keys: kv
                .iter()
                .map(|(k, v)| (k.to_string(), Some(v.to_string())))
                .collect(),
        }
    }

    #[test]
    fn values_are_typed_as_the_header_carries_them() {
        let (bare, text) = (
            |s: &str| Value::Bare(s.into()),
            |s: &str| Value::Str(s.into()),
        );
        assert_eq!(typed("7"), Value::Int(7));
        assert_eq!(typed(" +7"), Value::Int(7));
        assert_eq!(typed("-0"), Value::Int(0));
        assert_eq!(typed("-9223372036854775808"), Value::Int(i64::MIN));
        assert_eq!(typed("1e3"), Value::Float(1000.0));
        assert_eq!(typed("0.50"), Value::Float(0.5));
        assert_eq!(typed("7 "), text("7 "));
        assert_eq!(typed("field"), text("field"));
        // a zero-padded integer is kept as typed, unless a plus sign or a
        // leading blank says it is a number to convert
        assert_eq!(typed("007"), bare("007"));
        assert_eq!(typed("-007"), bare("-007"));
        assert_eq!(typed("00"), bare("00"));
        assert_eq!(typed("+007"), Value::Int(7));
        assert_eq!(typed(" 007"), Value::Int(7));
        // past int64, every digit as typed (#601)
        assert_eq!(typed("12345678901234567891"), bare("12345678901234567891"));
        assert_eq!(
            typed(" 12345678901234567891"),
            text(" 12345678901234567891")
        );
        // past a double, text
        assert_eq!(typed("1e999"), text("1e999"));
        assert_eq!(stamp_value("x", "1e-3"), "0.001");
        assert_eq!(stamp_value("x", "+5"), "5");
        assert_eq!(stamp_value("x", "ZZ,RT"), "ZZ,RT");
        // past int64, the digits in the history line as in the header
        assert_eq!(
            stamp_value("x", "12345678901234567891"),
            "12345678901234567891"
        );
        assert_eq!(
            stamp_value("x", "-99999999999999999999"),
            "-99999999999999999999"
        );
    }

    #[test]
    fn the_header_and_the_history_line_carry_one_token() {
        use crate::io::rsf::Header;
        let header = |kv: &[(&str, &str)]| {
            let mut h = Header::default();
            h.set_meta(&put(kv).apply(&Meta::of_shape(&[2])).unwrap())
                .unwrap();
            String::from_utf8(h.compose(None)).unwrap()
        };
        // the value as typed, the header's line, and the history line's token
        for (given, line, stamp) in [
            ("007", "x=007", "007"),
            ("+5", "x=5", "5"),
            (" 7", "x=7", "7"),
            ("0.50", "x=0.5", "0.5"),
            ("2.0", "x=2.0", "2.0"),
            ("2", "x=2", "2"),
            (
                "1e20",
                "x=100000000000000000000.0",
                "100000000000000000000.0",
            ),
            ("-0.0", "x=-0.0", "-0.0"),
            ("1e999", "x=\"1e999\"", "1e999"),
            (
                "12345678901234567891",
                "x=12345678901234567891",
                "12345678901234567891",
            ),
            ("inf", "x=inf", "inf"),
            ("7 ", "x=\"7 \"", "7 "),
            ("field", "x=\"field\"", "field"),
        ] {
            let text = header(&[("x", given)]);
            assert!(
                text.lines().any(|l| l == line),
                "--x={given}: {line} in {text}"
            );
            assert_eq!(stamp_value("x", given), stamp, "--x={given}");
        }
        // an axis's d and o are written by the axis's own writer, and the
        // history line says what it wrote
        let text = header(&[("d1", "2.0"), ("o1", "1e-3")]);
        assert!(
            text.lines().any(|l| l == "d1=2") && text.lines().any(|l| l == "o1=0.001"),
            "{text}"
        );
        assert_eq!(
            (stamp_value("d1", "2.0"), stamp_value("o1", "1e-3")),
            ("2".to_string(), "0.001".to_string())
        );
        // a label or unit that reads as a number is stored as C's put stores it
        let out = put(&[("label1", "007"), ("unit1", "1e3")])
            .apply(&Meta::of_shape(&[2]))
            .unwrap();
        assert_eq!(
            (out.axes[0].label.as_deref(), out.axes[0].unit.as_deref()),
            (Some("7"), Some("1000"))
        );
    }

    #[test]
    fn a_float_is_converted_when_a_double_holds_it_and_kept_as_typed_when_not() {
        let (bare, text) = (
            |s: &str| Value::Bare(s.into()),
            |s: &str| Value::Str(s.into()),
        );
        // the double holds the number typed, whatever its form: converted
        for (given, x, token) in [
            ("0.50", 0.5, "0.5"),
            ("1e-3", 0.001, "0.001"),
            ("5.", 5.0, "5.0"),
            (".5", 0.5, "0.5"),
            ("1E5", 1e5, "100000.0"),
            ("1e20", 1e20, "100000000000000000000.0"),
            ("0.1", 0.1, "0.1"),
            ("2013.10", 2013.1, "2013.1"),
            ("+0.5", 0.5, "0.5"),
            (" 0.50", 0.5, "0.5"),
            ("-0.0", -0.0, "-0.0"),
            ("0e5", 0.0, "0.0"),
            (
                "1.0000000000000001e5",
                100000.00000000001,
                "100000.00000000001",
            ),
        ] {
            let got = typed(given);
            assert!(
                matches!(got, Value::Float(f) if f.to_bits() == f64::to_bits(x)),
                "{given}: {got:?}"
            );
            assert_eq!(stamp_value("x", given), token, "{given}");
        }
        // it does not hold every digit typed: the token as typed, in the
        // header and in the history line alike
        for given in [
            "1362117600.123456789",
            "0.10000000000000001",
            "123456789012345678.5",
            "-1362117600.123456789",
            "+0.10000000000000001",
            "1.00000000000000001e5",
            // too small for a double, which would hold 0 or its least step
            "1e-999",
            "4e-324",
            // every digit of the double 0.1, where the writer spells 0.1
            "0.1000000000000000055511151231257827021181583404541015625",
        ] {
            assert_eq!(typed(given), bare(given), "{given}");
            assert_eq!(stamp_value("x", given), given);
        }
        // after a blank it is text, as an integer past int64 is
        assert_eq!(
            typed(" 1362117600.123456789"),
            text(" 1362117600.123456789")
        );
        // nothing else is typed another way than before
        assert_eq!(typed("1e999"), text("1e999"));
        assert_eq!(typed("0x10"), text("0x10"));
        assert_eq!(typed("0.5 "), text("0.5 "));
        assert!(matches!(typed("NAN"), Value::Float(f) if f.is_nan()));
        assert_eq!(typed("inf"), Value::Float(f64::INFINITY));
        assert_eq!(typed("-Infinity"), Value::Float(f64::NEG_INFINITY));
        assert_eq!(
            (stamp_value("x", "NAN"), stamp_value("x", "-Infinity")),
            ("nan".to_string(), "-inf".to_string())
        );
        // an axis's own keys are as they were: d and o take the double,
        // and a label or unit the token C's put stores
        let out = put(&[
            ("d1", "0.10000000000000001"),
            ("label1", "1362117600.123456789"),
            ("unit1", " 0.10000000000000001"),
        ])
        .apply(&Meta::of_shape(&[2]))
        .unwrap();
        assert_eq!(
            (
                out.axes[0].d,
                out.axes[0].label.as_deref(),
                out.axes[0].unit.as_deref()
            ),
            (0.1, Some("1362117600.1234567"), Some("0.1"))
        );
        assert_eq!(stamp_value("d1", "0.10000000000000001"), "0.1");
    }

    #[test]
    fn a_reshape_keeps_the_count_and_relabels() {
        let m = Meta::of_shape(&[6]);
        let out = put(&[
            ("n1", "3"),
            ("n2", "2"),
            ("label1", "Time"),
            ("shot", "7"),
            ("note", "field"),
        ])
        .apply(&m)
        .unwrap();
        assert_eq!(out.counts(), [3, 2]);
        assert_eq!(out.axes[0].label.as_deref(), Some("Time"));
        assert_eq!(out.get("shot"), Some(&Value::Int(7)));
        assert_eq!(out.get("note"), Some(&Value::Str("field".into())));
        let err = put(&[("n1", "4")]).apply(&m).unwrap_err();
        assert_eq!(
            err.message(),
            "the axes multiply to 4 elements but the binary holds 6; put never resizes"
        );
    }

    #[test]
    fn what_no_input_could_take_is_refused() {
        for (kv, why) in [
            (("foo n2", "3"), "a parameter name"),
            (("d1", "abc"), "is not a number"),
            (("n2", "0"), "must be a positive count"),
        ] {
            let e = put(&[kv]).validate().unwrap_err();
            assert!(e.message().contains(why), "{}", e.message());
        }
        assert!(
            put(&[("shot", "7"), ("shot", "8")])
                .validate()
                .unwrap_err()
                .message()
                .contains("given twice")
        );
        assert!(
            Put {
                keys: vec![("shot".into(), None)]
            }
            .validate()
            .is_err()
        );
        assert!(
            put(&[("d1", "0.002"), ("label2", "Offset")])
                .validate()
                .is_ok()
        );
        // a key RSF keeps for the binary is its writer's to refuse
        assert!(put(&[("in", "x")]).validate().is_ok());
    }

    #[test]
    fn an_axis_key_names_any_axis_a_cube_may_have() {
        assert_eq!(axis_key("n12"), Some(("n", 12)));
        assert_eq!(axis_key("label64"), Some(("label", 64)));
        for k in ["n0", "n012", "n65", "n", "nx", "dd1"] {
            assert_eq!(axis_key(k), None, "{k}");
        }
        let m = Meta::of_shape(&[6]);
        let out = put(&[("n12", "1"), ("d12", "2")]).apply(&m).unwrap();
        assert_eq!((out.axes.len(), out.axes[11].d), (12, 2.0));
        // a count is any int64, not only what an RSF header holds
        let m = Meta::of_shape(&[3_000_000_000]);
        assert_eq!(
            put(&[("n1", "1"), ("n2", "3000000000")])
                .apply(&m)
                .unwrap()
                .counts(),
            [1, 3_000_000_000]
        );
    }
}
