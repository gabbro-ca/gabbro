// what a header says about a hypercube besides its samples: the axes, the
// free keys and the history. each tool's header rules are a function from
// one Meta to the next, shared by the gb tools and the python Cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work; the rules are the tools' (tools/*/main.c ports).

use crate::fmt::{fmt_double, parse_int};
use crate::axis::{Axis, MAX_DIM};
use crate::{bail, Result};

/// One binding. `quoted` records whether the value was (or will be)
/// written as a quoted string.
#[derive(Debug, Clone, PartialEq)]
pub struct Kv {
    pub key: String,
    pub val: String,
    pub quoted: bool,
}

/// The axes (RSF order, axis 1 first), the free header keys in order, and
/// the history lines of a hypercube: its header without the format and
/// where the samples are.
///
/// A key keeps whether it is written quoted, so a tool writes the same
/// header bytes as the C tools: inherited keys are quoted, and numbers a
/// tool sets are not.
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
    pub fn get(&self, key: &str) -> Option<&str> {
        self.keys.iter().rfind(|kv| kv.key == key).map(|kv| kv.val.as_str())
    }

    /// Bind a free key, in place when it is already there.
    pub fn set(&mut self, key: &str, val: &str, quoted: bool) -> Result<()> {
        if val.contains('\n') {
            bail!("the value of '{key}' holds a newline");
        }
        match self.keys.iter_mut().find(|kv| kv.key == key) {
            Some(kv) => {
                kv.val = val.into();
                kv.quoted = quoted;
            }
            None => self.keys.push(Kv { key: key.into(), val: val.into(), quoted }),
        }
        Ok(())
    }

    pub fn set_int(&mut self, key: &str, val: i64) -> Result<()> {
        self.set(key, &val.to_string(), false)
    }

    pub fn set_float(&mut self, key: &str, val: f64) -> Result<()> {
        self.set(key, &fmt_double(val), false)
    }

    pub fn set_str(&mut self, key: &str, val: &str) -> Result<()> {
        self.set(key, val, true)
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
    pub fn rename_rows(&mut self, names: &[Option<String>]) {
        let (keyish, mut keys): (Vec<Kv>, Vec<Kv>) = self.keys.drain(..).partition(|kv| kv.key.starts_with("key"));
        let quoted = |kv: Kv| Kv { quoted: true, ..kv };
        keys.extend(keyish.into_iter().filter(|kv| row_key(&kv.key).is_none()).map(quoted));
        for (m, name) in names.iter().enumerate() {
            if let Some(val) = name {
                keys.push(Kv { key: format!("key{}", m + 1), val: val.clone(), quoted: true });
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
        let kv = |k: &str, v: &str| Kv { key: k.into(), val: v.into(), quoted: true };
        let mut m = Meta { keys: vec![kv("key1", "a"), kv("keyword", "w"), kv("x", "1"), kv("key2", "b")], ..Meta::default() };
        m.rename_rows(&[Some("b".into()), None, Some("c".into())]);
        let got: Vec<_> = m.keys.iter().map(|kv| format!("{}={}", kv.key, kv.val)).collect();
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
}
