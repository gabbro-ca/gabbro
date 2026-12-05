// what a header says about a hypercube besides its samples: the axes, the
// free keys and the history. each tool's header rules are a function from
// one Meta to the next, shared by the gb tools and the python Cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work; the rules are the tools' (tools/*/main.c ports),
// and the number parsing is a port of src/libgb/fmt.c.

use crate::axis::{Axis, MAX_DIM};
use crate::{bail, Result};

/// The value of a free key: a number a tool or caller set, or text. A
/// key read from text (an RSF header) is text, and `as_int`/`as_f64`
/// read a number out of it.
#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Int(i64),
    Float(f64),
    Str(String),
}

impl Value {
    /// The integer this value holds: an Int, or text that is an optional
    /// minus sign and decimal digits.
    pub fn as_int(&self) -> Option<i64> {
        match self {
            Value::Int(i) => Some(*i),
            Value::Float(_) => None,
            Value::Str(s) => parse_int64(s),
        }
    }

    /// The number this value holds: an Int or Float, or text that reads
    /// as one.
    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Value::Int(i) => Some(*i as f64),
            Value::Float(f) => Some(*f),
            Value::Str(s) => parse_double(s),
        }
    }

    /// The text, when this value is text.
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Value::Str(s) => Some(s),
            _ => None,
        }
    }
}

/// A value as text: an integer's digits, a float's shortest token that
/// reads back, or the text itself.
impl std::fmt::Display for Value {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Value::Int(i) => write!(f, "{i}"),
            Value::Float(x) => write!(f, "{x}"),
            Value::Str(s) => f.write_str(s),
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
        Kv { key: key.into(), val: val.into() }
    }
}

/// The axes (RSF order, axis 1 first), the free header keys in order, and
/// the history lines of a hypercube: its header without the format and
/// where the samples are.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Meta {
    pub axes: Vec<Axis>,
    pub keys: Vec<Kv>,
    pub history: Vec<String>,
    /// Axes past the last one that the header still gave keys for (a
    /// stray `d3=` with no `n3=`), as the C tools read them. Never
    /// written: only `transp`, swapping in an axis past the last, uses
    /// them, and a tool's output drops them.
    pub beyond: Vec<Axis>,
}

impl Meta {
    /// Unit axes (d=1, o=0) of the given counts, axis 1 first. A count
    /// past what a header holds (i32::MAX) is refused, not truncated.
    pub fn of_shape(counts: &[usize]) -> Result<Meta> {
        let axes = counts
            .iter()
            .map(|&n| {
                if n > i32::MAX as usize {
                    bail!("an axis of {n} samples is past the {} a header holds", i32::MAX);
                }
                Ok(Axis::new(n, 1.0, 0.0))
            })
            .collect::<Result<_>>()?;
        Ok(Meta { axes, ..Meta::default() })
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
        if let Value::Str(s) = &val
            && s.contains('\n')
        {
            bail!("the value of '{key}' holds a newline");
        }
        match self.keys.iter_mut().find(|kv| kv.key == key) {
            Some(kv) => kv.val = val,
            None => self.keys.push(Kv { key: key.into(), val }),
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

    /// Rewrite the row names: the other keys keep their order, the free
    /// keys that start with "key" but name no row go after them, and then
    /// `names[m]` becomes `key<m+1>` (a `None` writes no name), as the C
    /// tools rewrite a header table. An empty `names` drops the row names.
    pub fn rename_rows(&mut self, names: &[Option<Value>]) {
        let (keyish, mut keys): (Vec<Kv>, Vec<Kv>) = self.keys.drain(..).partition(|kv| kv.key.starts_with("key"));
        keys.extend(keyish.into_iter().filter(|kv| row_key(&kv.key).is_none()));
        for (m, name) in names.iter().enumerate() {
            if let Some(val) = name {
                keys.push(Kv::new(format!("key{}", m + 1), val.clone()));
            }
        }
        self.keys = keys;
    }

    /// Check the axes against an array's counts (axis 1 first).
    pub fn check_counts(&self, counts: &[usize]) -> Result<()> {
        if self.axes.len() > MAX_DIM {
            bail!("{} axes, past the {MAX_DIM} a header holds", self.axes.len());
        }
        if self.counts() != counts {
            bail!("the axes count {:?} (axis 1 first) but the data has {counts:?}", self.counts());
        }
        Ok(())
    }
}

/// The stems of an axis's keys: `n1`, `d1`, `o1`, `label1`, `unit1`.
pub(crate) const AXIS_KEYS: [&str; 5] = ["n", "d", "o", "label", "unit"];

/// The keys the axes and the data set (`n1`, `d1`, `o1`, `label1`, `unit1`
/// and the rest of an axis's keys, `esize`, `data_format` and `in`), which
/// a caller can't set as a free key. An RSF writer emits them last, so they
/// win over any stray binding of the same name.
pub fn is_reserved(k: &str) -> bool {
    if k == "esize" || k == "data_format" || k == "in" {
        return true;
    }
    AXIS_KEYS.iter().any(|stem| {
        k.strip_prefix(stem)
            .map(|r| r.len() == 1 && (b'1'..=b'9').contains(&r.as_bytes()[0]))
            .unwrap_or(false)
    })
}

/// Whether `line` can be a history line: one line, with no newline in it.
pub fn history_line_ok(line: &str) -> bool {
    !line.contains('\n')
}

/// An integer is an optional minus sign and decimal digits, nothing else.
pub fn parse_int64(s: &str) -> Option<i64> {
    let body = s.strip_prefix('-').unwrap_or(s);
    if body.is_empty() || !body.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
}

/// An integer within a C int.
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

/// The row a header key names: `k` for `key<k>` (digits, no leading
/// zero, within a C int), None for any other key, `keyword` included.
pub fn row_key(key: &str) -> Option<usize> {
    let digits = key.strip_prefix("key")?;
    if !digits.starts_with(|c: char| ('1'..='9').contains(&c)) {
        return None;
    }
    parse_int(digits).map(|k| k as usize)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_key_and_a_number_names_a_row() {
        assert_eq!(row_key("key1"), Some(1));
        assert_eq!(row_key("key12"), Some(12));
        for not in ["key", "key0", "key01", "key-1", "key+1", "keyword", "key1a", "key99999999999", "akey1"] {
            assert_eq!(row_key(not), None, "{not}");
        }
    }

    #[test]
    fn renaming_rows_puts_other_key_names_first_and_the_rows_last() {
        let mut m = Meta { keys: vec![Kv::new("key1", "a"), Kv::new("keyword", "w"), Kv::new("x", "1"), Kv::new("key2", "b")], ..Meta::default() };
        m.rename_rows(&[Some("b".into()), None, Some("c".into())]);
        let got: Vec<_> = m.keys.iter().map(|kv| format!("{}={}", kv.key, kv.val.as_str().unwrap())).collect();
        assert_eq!(got, ["x=1", "keyword=w", "key1=b", "key3=c"]);
        m.rename_rows(&[]);
        assert!(!m.has_row_names());
    }

    #[test]
    fn a_count_past_a_header_is_refused_not_truncated() {
        assert!(Meta::of_shape(&[4, 3]).is_ok());
        assert!(Meta::of_shape(&[i32::MAX as usize]).is_ok());
        assert!(Meta::of_shape(&[1 << 31]).is_err());
        assert!(Meta::of_shape(&[(1usize << 32) + 5]).is_err());
    }

    #[test]
    fn the_axes_and_data_keys_are_reserved_and_others_are_free() {
        for k in ["n1", "d9", "o3", "label2", "unit1", "esize", "data_format", "in"] {
            assert!(is_reserved(k), "{k}");
        }
        for k in ["n0", "n10", "n", "label", "key1", "title", "input"] {
            assert!(!is_reserved(k), "{k}");
        }
    }

    #[test]
    fn a_history_line_is_one_line() {
        assert!(history_line_ok("gb window --n1 5 in.rsf"));
        assert!(!history_line_ok("gb window\ngb smooth"));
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

    #[test]
    fn a_value_reads_as_a_number_when_it_holds_one() {
        assert_eq!(Value::Int(7).as_f64(), Some(7.0));
        assert_eq!(Value::from("500").as_int(), Some(500));
        assert_eq!(Value::from("0.004").as_f64(), Some(0.004));
        assert_eq!(Value::from("+3").as_int(), None);
        assert_eq!(Value::Float(0.5).as_int(), None);
        assert_eq!(Value::Int(7).as_str(), None);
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
