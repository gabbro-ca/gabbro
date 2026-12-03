// what a header says about a hypercube besides its samples: the axes, the
// free keys and the history. each tool's header rules are a function from
// one Meta to the next, shared by the gb tools and the python Cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work; the rules are the tools' (tools/*/main.c ports).

use crate::fmt::fmt_double;
use crate::format::{Axis, MAX_DIM};
use crate::header::Kv;
use crate::rsf::Header;
use crate::{bail, Result};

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
}

impl Meta {
    /// Unit axes (d=1, o=0) of the given counts, axis 1 first.
    pub fn of_shape(counts: &[usize]) -> Meta {
        Meta { axes: counts.iter().map(|&n| Axis::new(n as i32, 1.0, 0.0)).collect(), ..Meta::default() }
    }

    /// What `h` says, its free keys carried as a tool's output carries them.
    pub fn of(h: &Header) -> Meta {
        Meta {
            axes: h.axes(),
            keys: h.keys().map(|(k, v)| Kv { key: k.into(), val: v.into(), quoted: true }).collect(),
            history: h.history.clone(),
        }
    }

    /// Write the axes, keys and history into a fresh output header.
    pub fn apply(&self, h: &mut Header) -> Result<()> {
        for (i, ax) in self.axes.iter().enumerate() {
            h.set_axis(i + 1, ax)?;
        }
        h.truncate_axes(self.axes.len());
        for kv in &self.keys {
            if kv.quoted {
                h.put_string(&kv.key, &kv.val)?;
            } else {
                h.dict.set(&kv.key, &kv.val, false);
            }
        }
        h.history.extend(self.history.iter().cloned());
        Ok(())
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
        if !crate::header::value_ok(val) {
            bail!("the value of '{key}' holds a newline or the binary separator");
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
