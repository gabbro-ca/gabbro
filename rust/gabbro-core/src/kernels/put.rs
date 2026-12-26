// put: header keys bound as given, the samples left alone.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/put/main.c, with the key and value rules of
// bind() in src/cli/gbcli.c and gb_hdr_key_ok in src/libgb/hdr.c.

use crate::axis::Axis;
use crate::meta::{MAX_AXES, Meta, Value, numbered, parse_double, parse_int64};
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

/// A value as the header is to carry it: an integer when the whole text
/// reads as one that an int64 holds (a sign and leading blanks allowed),
/// else a number when it reads as one, else the text. An integer past
/// int64 is kept as its text, since a double would drop its digits past
/// the 17th (a long ID would not come back as given).
pub fn typed(v: &str) -> Value {
    let t = v.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    if let Ok(i) = t.parse::<i64>() {
        return Value::Int(i);
    }
    if all_digits(t) {
        return Value::Str(v.to_string());
    }
    match t.parse::<f64>() {
        Ok(x) => Value::Float(x),
        Err(_) => Value::Str(v.to_string()),
    }
}

/// `t` is a sign at most and then digits alone: an integer, of any size.
fn all_digits(t: &str) -> bool {
    let body = t.strip_prefix(['+', '-']).unwrap_or(t);
    !body.is_empty() && body.bytes().all(|b| b.is_ascii_digit())
}

/// A value as the history line carries it: a number that is not an
/// integer as the header would write it, anything else as given. An
/// integer past int64 is given as its digits, as [`typed`] keeps it in
/// the header, not through a double.
pub fn stamp_value(v: &str) -> String {
    let t = v.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    match (parse_int64(v), parse_double(v)) {
        (None, Some(x)) if !(all_digits(t) && t.parse::<i64>().is_err()) => token::double(x),
        _ => v.to_string(),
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
                        "label" => a.label = Some(v.to_string()),
                        _ => a.unit = Some(v.to_string()),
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
        assert_eq!(typed("7"), Value::Int(7));
        assert_eq!(typed(" +7"), Value::Int(7));
        assert_eq!(
            typed("12345678901234567891"),
            Value::Str("12345678901234567891".into())
        );
        assert_eq!(typed("-9223372036854775808"), Value::Int(i64::MIN));
        assert_eq!(typed("1e3"), Value::Float(1000.0));
        assert_eq!(typed("7 "), Value::Str("7 ".into()));
        assert_eq!(typed("field"), Value::Str("field".into()));
        assert_eq!(stamp_value("1e-3"), "0.001");
        assert_eq!(stamp_value("+5"), "5");
        assert_eq!(stamp_value("ZZ,RT"), "ZZ,RT");
        // past int64, the digits in the history line as in the header
        assert_eq!(stamp_value("12345678901234567891"), "12345678901234567891");
        assert_eq!(
            stamp_value("-99999999999999999999"),
            "-99999999999999999999"
        );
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
