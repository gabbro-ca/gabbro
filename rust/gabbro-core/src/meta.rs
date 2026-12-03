// what a header says about a hypercube besides its samples: the axes, the
// free keys and the history. each tool's header rules are a function from
// one Meta to the next, shared by the gb tools and the python Cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work; the rules are the tools' (tools/*/main.c ports).

use crate::fmt::fmt_double;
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
/// A key keeps whether it is written quoted, so a tool that goes through
/// `Meta` writes the same header bytes as one that edits the header
/// directly: inherited keys are quoted (as `Header::copy_meta` writes
/// them), and numbers a tool sets are not.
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
            .map(|&n| match i32::try_from(n) {
                Ok(n) => Ok(Axis::new(n, 1.0, 0.0)),
                Err(_) => Err(crate::Error::new(format!("an axis of {n} samples is past the {} a header holds", i32::MAX))),
            })
            .collect::<Result<_>>()?;
        Ok(Meta { axes, ..Meta::default() })
    }

    /// The sample counts, axis 1 first.
    pub fn counts(&self) -> Vec<usize> {
        self.axes.iter().map(|a| a.n.max(0) as usize).collect()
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_count_past_a_header_is_refused_not_truncated() {
        assert!(Meta::of_shape(&[4, 3]).is_ok());
        assert!(Meta::of_shape(&[i32::MAX as usize]).is_ok());
        assert!(Meta::of_shape(&[1 << 31]).is_err());
        assert!(Meta::of_shape(&[(1usize << 32) + 5]).is_err());
    }
}
