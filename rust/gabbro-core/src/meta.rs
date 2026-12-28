// what a header says about a hypercube besides its samples: the axes, the
// free keys and the history. each tool's header rules are a function from
// one Meta to the next, shared by the gb tools and the python Cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work; the rules are the tools' (tools/*/main.c ports),
// and the number parsing is a port of src/libgb/fmt.c.

use crate::axis::Axis;
use crate::{Result, bail};

/// The value of a free key. A number is an `Int` or a `Float`: one a
/// tool or caller set, or one an RSF header carries bare in the writer's
/// own spelling (`42`, `0.5`, `2.0`). Text is a `Str`, written in quotes:
/// what a caller set, and what a header carries in quotes. Any other bare
/// token of a header (`0.50`, `1e5`, `007`, `inf`, `y`) is a `Bare`, the
/// token as read, and so is what `gb put` keeps as typed ([`typed`]): an
/// integer with leading zeros or past int64, and a number whose double's
/// token would not spell every digit typed. It is written bare,
/// character for character, and is a string to a store and to Python.
/// `as_int` and `as_f64` read a number out of either kind of text.
#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Int(i64),
    Float(f64),
    Str(String),
    Bare(String),
}

impl Value {
    /// The integer this value holds: an Int, or text that is an optional
    /// minus sign and decimal digits.
    pub fn as_int(&self) -> Option<i64> {
        match self {
            Value::Int(i) => Some(*i),
            Value::Float(_) => None,
            Value::Str(s) | Value::Bare(s) => parse_int64(s),
        }
    }

    /// The number this value holds: an Int or Float, or text that reads
    /// as one (`1e5`, `inf`).
    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Value::Int(i) => Some(*i as f64),
            Value::Float(f) => Some(*f),
            Value::Str(s) | Value::Bare(s) => parse_double(s),
        }
    }

    /// The text, when this value is text or a bare token kept as read.
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Value::Str(s) | Value::Bare(s) => Some(s),
            _ => None,
        }
    }
}

/// A value as a header carries it, text without its quotes: an integer's
/// digits, a float's token ([`crate::token::key_double`]), or the text
/// itself. The RSF writer, `gb put`'s history line, `gb window --rows`
/// and `gb in` all take the token from here, so they agree.
impl std::fmt::Display for Value {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Value::Int(i) => write!(f, "{i}"),
            Value::Float(x) => f.write_str(&crate::token::key_double(*x)),
            Value::Str(s) | Value::Bare(s) => f.write_str(s),
        }
    }
}

impl From<i64> for Value {
    fn from(v: i64) -> Self {
        Value::Int(v)
    }
}

impl From<f64> for Value {
    fn from(v: f64) -> Self {
        Value::Float(v)
    }
}

impl From<&str> for Value {
    fn from(v: &str) -> Self {
        Value::Str(v.into())
    }
}

impl From<String> for Value {
    fn from(v: String) -> Self {
        Value::Str(v)
    }
}

/// One free key and its value.
#[derive(Debug, Clone, PartialEq)]
pub struct Kv {
    pub key: String,
    pub val: Value,
}

impl Kv {
    pub fn new(key: impl Into<String>, val: impl Into<Value>) -> Kv {
        Kv {
            key: key.into(),
            val: val.into(),
        }
    }
}

/// The most axes a cube may have, numpy's own limit, so any cube can
/// reach Python as an array. RSF holds fewer (`rsf::MAX_DIM`); a store
/// holds this many. A tool that makes axes, as `transp` does past the
/// last, refuses to go beyond it.
pub const MAX_AXES: usize = 64;

/// The axes (axis 1 first), the free header keys in order, and
/// the history lines of a hypercube: its header without the format and
/// where the samples are.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Meta {
    pub axes: Vec<Axis>,
    pub keys: Vec<Kv>,
    pub history: Vec<String>,
}

impl Meta {
    /// Unit axes (d=1, o=0) of the given counts, axis 1 first.
    pub fn of_shape(counts: &[usize]) -> Meta {
        Meta {
            axes: counts.iter().map(|&n| Axis::new(n, 1.0, 0.0)).collect(),
            ..Meta::default()
        }
    }

    /// The sample counts, axis 1 first.
    pub fn counts(&self) -> Vec<usize> {
        self.axes.iter().map(|a| a.n).collect()
    }

    /// The value of a free key.
    pub fn get(&self, key: &str) -> Option<&Value> {
        self.keys.iter().rfind(|kv| kv.key == key).map(|kv| &kv.val)
    }

    /// Bind a free key, in place when it is already there. Text holds
    /// one line.
    pub fn set(&mut self, key: &str, val: impl Into<Value>) -> Result<()> {
        let val = val.into();
        if let Value::Str(s) | Value::Bare(s) = &val
            && s.contains('\n')
        {
            bail!("the value of '{key}' holds a newline");
        }
        match self.keys.iter_mut().find(|kv| kv.key == key) {
            Some(kv) => kv.val = val,
            None => self.keys.push(Kv {
                key: key.into(),
                val,
            }),
        }
        Ok(())
    }

    /// Drop every free key that starts with `prefix`.
    pub fn remove_prefix(&mut self, prefix: &str) {
        self.keys.retain(|kv| !kv.key.starts_with(prefix));
    }

    /// Whether the header names the rows of axis 1 (`key1=`, `key2=`, ...,
    /// a header table).
    pub fn has_row_names(&self) -> bool {
        self.keys.iter().any(|kv| row_key(&kv.key).is_some())
    }

    /// Rewrite the row names: the old `key1..keyN` go, the other keys keep
    /// their places, and `names[m]` becomes `key<m+1>` at the end (a `None`
    /// writes no name). An empty `names` drops the row names.
    pub fn rename_rows(&mut self, names: &[Option<Value>]) {
        self.keys.retain(|kv| row_key(&kv.key).is_none());
        for (m, name) in names.iter().enumerate() {
            if let Some(val) = name {
                self.keys
                    .push(Kv::new(format!("key{}", m + 1), val.clone()));
            }
        }
    }

    /// Move the free keys bound to an axis by number as the axes move
    /// (rsf-v1.md, issue #367): input axis `i` becomes output axis
    /// `to[i-1]`, or goes when that is 0. `epoch<i>` and `coord<i>` are
    /// renamed, the value of `coord_<name>_axis` renumbered when its axis
    /// takes another number (else it stays as it is spelled), and
    /// `coord_<name>` dropped only with its axis. A key naming no axis of
    /// `to` stays as it is, and the keys keep their order.
    pub fn move_axis_keys(&mut self, to: &[usize]) {
        let axis = |v: &Value| {
            v.as_int()
                .filter(|&a| a >= 1 && a as usize <= to.len())
                .map(|a| a as usize)
        };
        let bound: Vec<(String, Option<usize>)> = self
            .keys
            .iter()
            .filter_map(|kv| {
                kv.key
                    .strip_suffix("_axis")
                    .filter(|k| k.len() > 6 && k.starts_with("coord_"))
                    .map(|k| (k.to_string(), axis(&kv.val)))
            })
            .collect();
        let mut out = Vec::with_capacity(self.keys.len());
        for mut kv in std::mem::take(&mut self.keys) {
            let on_axis = ["epoch", "coord"]
                .iter()
                .find_map(|stem| Some((stem, numbered(&kv.key, stem)?)));
            if let Some((stem, ax)) = on_axis {
                if ax <= to.len() {
                    match to[ax - 1] {
                        0 => continue,
                        new => kv.key = format!("{stem}{new}"),
                    }
                }
            } else if kv.key.len() > 11 && kv.key.starts_with("coord_") && kv.key.ends_with("_axis")
            {
                if let Some(ax) = axis(&kv.val) {
                    match to[ax - 1] {
                        0 => continue,
                        // the axis keeps its number: the value stays as
                        // it is spelled (a bare 02 is not rewritten)
                        new if new == ax => {}
                        new => {
                            kv.val = if matches!(kv.val, Value::Str(_)) {
                                Value::Str(new.to_string())
                            } else {
                                Value::Int(new as i64)
                            }
                        }
                    }
                }
            } else if kv.key.starts_with("coord_") {
                let ax = bound
                    .iter()
                    .rfind(|(name, _)| *name == kv.key)
                    .and_then(|(_, ax)| *ax);
                if ax.is_some_and(|a| to[a - 1] == 0) {
                    continue;
                }
            }
            out.push(kv);
        }
        self.keys = out;
    }

    /// Check the axes against an array's counts (axis 1 first).
    pub fn check_counts(&self, counts: &[usize]) -> Result<()> {
        if self.counts() != counts {
            bail!(
                "the axes count {:?} (axis 1 first) but the data has {counts:?}",
                self.counts()
            );
        }
        Ok(())
    }
}

/// Whether `line` can be a history line: one line, with no newline in it.
pub fn history_line_ok(line: &str) -> bool {
    !line.contains('\n')
}

/// A value as `gb put` binds it to a free key. A number a user types is
/// converted on the way to the header (ADR 0006): an integer when the
/// whole text reads as one that an int64 holds (a sign and leading blanks
/// allowed, so `+5` is 5), else a float when it reads as one (`0.50` is
/// 0.5), else the text. Four kinds of value are kept as typed:
/// - an integer written with leading zeros (`007`, `-007`), as a bare
///   token, so a zero-padded ID keeps its zeros and the header agrees
///   with the history line (C's put stores 7);
/// - an integer past int64, as a bare token, since a double would drop
///   its digits past the 17th (#601);
/// - a number whose double's own token would not spell every digit
///   typed (`1362117600.123456789`, `0.10000000000000001`, `1e-999`), as
///   a bare token in the form typed, exponent form included: the decimal
///   typed is not the decimal the writer's token for its double spells
///   ([`crate::token::same_decimal`]), so converting it would drop digits
///   (ADR 0006 as amended 2026-12-27; C's put converts it). That is the
///   whole test, so the double's own full expansion is kept as well
///   (`0.1000000000000000055511151231257827021181583404541015625`, where
///   the token is `0.1`). A number whose token spells the same decimal is
///   converted whatever its form (`1e-3`, `5.`, `2013.10`);
/// - a magnitude past a double's range (`1e999`), as text, since
///   [`parse_double`] refuses it (C's put stores inf).
///
/// `inf` and `nan`, in any spelling, are the floats they name.
pub fn typed(v: &str) -> Value {
    use crate::token::{key_double, same_decimal};
    let t = v.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    if let Ok(i) = t.parse::<i64>() {
        return if zero_padded(v) {
            Value::Bare(v.to_string())
        } else {
            Value::Int(i)
        };
    }
    // kept as typed: a bare token, or after a blank text, since a bare
    // token holds no blank
    let kept = || {
        if t == v {
            Value::Bare(v.to_string())
        } else {
            Value::Str(v.to_string())
        }
    };
    if long_int(t) {
        return kept();
    }
    // trailing blanks make it text, as they do an integer
    let Some(x) = parse_double(t).filter(|_| !t.ends_with(|c: char| c.is_ascii_whitespace()))
    else {
        return Value::Str(v.to_string());
    };
    // a number is converted, whatever its form, when its double's token
    // spells the decimal typed, and kept as typed when it spells another.
    // inf and nan are the floats they name
    if x.is_finite() && !same_decimal(t, &key_double(x)) {
        kept()
    } else {
        Value::Float(x)
    }
}

/// An integer as typed with leading zeros: an optional minus sign, then
/// two or more digits of which the first is 0. One with a plus sign or
/// after a blank is a number like any other.
fn zero_padded(s: &str) -> bool {
    let body = s.strip_prefix('-').unwrap_or(s);
    body.len() > 1 && body.starts_with('0') && body.bytes().all(|b| b.is_ascii_digit())
}

/// An integer past int64 as typed: an optional sign and decimal digits,
/// nothing else, too many for an i64. Kept as typed, since a double
/// would drop its digits past the 17th, and written bare (#601).
pub fn long_int(s: &str) -> bool {
    let body = s.strip_prefix(['+', '-']).unwrap_or(s);
    !body.is_empty() && body.bytes().all(|b| b.is_ascii_digit()) && s.parse::<i64>().is_err()
}

/// An integer is an optional minus sign and decimal digits, nothing else.
pub fn parse_int64(s: &str) -> Option<i64> {
    let body = s.strip_prefix('-').unwrap_or(s);
    if body.is_empty() || !body.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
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

/// The row a key names: `k` for `key<k>` (digits, no leading zero), None
/// for any other key, `keyword` included.
pub fn row_key(key: &str) -> Option<usize> {
    numbered(key, "key")
}

/// The number of a key `<stem><k>` (`n12`, `epoch3`, `key7`): `k` is
/// decimal digits without a leading zero, so at least 1.
pub fn numbered(key: &str, stem: &str) -> Option<usize> {
    let digits = key.strip_prefix(stem)?;
    if !digits.starts_with(|c: char| ('1'..='9').contains(&c))
        || !digits.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    digits.parse().ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn listed(m: &Meta) -> Vec<String> {
        m.keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val))
            .collect()
    }

    #[test]
    fn axis_keys_move_with_their_axes() {
        let keys = [
            ("epoch1", "t1"),
            ("x", "1"),
            ("coord2", "c.rsf"),
            ("coord_lat", "lat.rsf"),
            ("coord_lat_axis", "2"),
            ("epoch3", "t3"),
        ];
        let mut m = Meta {
            keys: keys.iter().map(|(k, v)| Kv::new(*k, *v)).collect(),
            ..Meta::default()
        };
        // a swap of axes 1 and 2
        m.move_axis_keys(&[2, 1, 3]);
        assert_eq!(
            listed(&m),
            [
                "epoch2=t1",
                "x=1",
                "coord1=c.rsf",
                "coord_lat=lat.rsf",
                "coord_lat_axis=1",
                "epoch3=t3"
            ]
        );
        // axis 1 dropped: what is bound to it goes, the rest are renumbered
        m.move_axis_keys(&[0, 1, 2]);
        assert_eq!(listed(&m), ["epoch1=t1", "x=1", "epoch2=t3"]);
    }

    #[test]
    fn axis_keys_naming_no_axis_stay_as_they_are() {
        let keys = [
            ("epoch5", "t"),
            ("epoch10", "t"),
            ("coord0", "c"),
            ("coord_a_axis", "7"),
            ("coord_a", "a"),
            ("coord__axis", "1"),
            ("epochs", "e"),
        ];
        let mut m = Meta {
            keys: keys.iter().map(|(k, v)| Kv::new(*k, *v)).collect(),
            ..Meta::default()
        };
        let before = listed(&m);
        m.move_axis_keys(&[2, 1]);
        assert_eq!(listed(&m), before);
        // a number set by a caller is renumbered as a number
        let mut m = Meta {
            keys: vec![Kv::new("coord_z_axis", 2i64)],
            ..Meta::default()
        };
        m.move_axis_keys(&[2, 1]);
        assert_eq!(m.keys[0].val, Value::Int(1));
    }

    #[test]
    fn an_axis_number_is_rewritten_only_when_its_axis_moves() {
        // axis 2 named by a bare 02, by a quoted "2" and by a number
        let keys = vec![
            Kv {
                key: "coord_a_axis".into(),
                val: Value::Bare("02".into()),
            },
            Kv::new("coord_b_axis", "2"),
            Kv::new("coord_c_axis", 2i64),
        ];
        let mut m = Meta {
            keys: keys.clone(),
            ..Meta::default()
        };
        // axes 3 and 4 swap and axis 2 keeps its number: nothing to rewrite
        m.move_axis_keys(&[1, 2, 4, 3]);
        assert_eq!(m.keys, keys);
        // axis 2 becomes axis 1: text stays text, anything else is the number
        m.move_axis_keys(&[2, 1]);
        let vals: Vec<Value> = m.keys.into_iter().map(|kv| kv.val).collect();
        assert_eq!(vals, [Value::Int(1), Value::Str("1".into()), Value::Int(1)]);
    }

    #[test]
    fn only_key_and_a_number_names_a_row() {
        assert_eq!(row_key("key1"), Some(1));
        assert_eq!(row_key("key12"), Some(12));
        assert_eq!(row_key("key99999999999"), Some(99999999999));
        for not in [
            "key", "key0", "key01", "key-1", "key+1", "keyword", "key1a", "akey1",
        ] {
            assert_eq!(row_key(not), None, "{not}");
        }
    }

    #[test]
    fn renaming_rows_keeps_the_other_keys_in_place_and_puts_the_rows_last() {
        let mut m = Meta {
            keys: vec![
                Kv::new("key1", "a"),
                Kv::new("keyword", "w"),
                Kv::new("x", "1"),
                Kv::new("key2", "b"),
            ],
            ..Meta::default()
        };
        m.rename_rows(&[Some("b".into()), None, Some("c".into())]);
        let got: Vec<_> = m
            .keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val.as_str().unwrap()))
            .collect();
        assert_eq!(got, ["keyword=w", "x=1", "key1=b", "key3=c"]);
        m.rename_rows(&[]);
        assert!(!m.has_row_names());
    }

    #[test]
    fn a_history_line_is_one_line() {
        assert!(history_line_ok("gb window --n1 5 in.rsf"));
        assert!(!history_line_ok("gb window\ngb smooth"));
    }

    #[test]
    fn integers() {
        assert_eq!(parse_int64("-20"), Some(-20));
        assert_eq!(parse_int64("+3"), None);
        assert_eq!(parse_int64("3.0"), None);
        assert_eq!(parse_int64("3000000000"), Some(3000000000));
        assert_eq!(Value::Float(f64::NAN).to_string(), "nan");
        assert_eq!(parse_double(" 1e-3 "), Some(0.001));
        assert_eq!(parse_double("1e999"), None);
    }

    #[test]
    fn a_value_reads_as_a_number_when_it_holds_one() {
        assert_eq!(Value::Int(7).as_f64(), Some(7.0));
        assert_eq!(Value::from("500").as_int(), Some(500));
        assert_eq!(Value::from("0.004").as_f64(), Some(0.004));
        assert_eq!(Value::from("+3").as_int(), None);
        assert_eq!(Value::Float(0.5).as_int(), None);
        assert_eq!(Value::Int(7).as_str(), None);
        // a bare token kept as read gives its number, and is its text
        let bare = |s: &str| Value::Bare(s.into());
        assert_eq!(bare("007").as_int(), Some(7));
        assert_eq!(bare("1e5").as_f64(), Some(1e5));
        assert_eq!(bare("inf").as_f64(), Some(f64::INFINITY));
        assert_eq!(bare("y").as_f64(), None);
        assert_eq!(
            (bare("0.50").as_str(), bare("0.50").to_string()),
            (Some("0.50"), "0.50".to_string())
        );
        // a float is shown as a header writes it, a whole number with .0
        assert_eq!(
            (
                Value::Float(2.0).to_string(),
                Value::Float(0.5).to_string(),
                Value::Int(2).to_string()
            ),
            ("2.0".into(), "0.5".into(), "2".into())
        );
    }

    #[test]
    fn text_holds_one_line_and_numbers_are_kept_as_numbers() {
        let mut m = Meta::default();
        assert!(m.set("title", "a\nb").is_err());
        m.set("line", 7i64).unwrap();
        m.set("line", 8.5).unwrap();
        assert_eq!(m.get("line"), Some(&Value::Float(8.5)));
        assert_eq!(m.keys.len(), 1);
    }
}
