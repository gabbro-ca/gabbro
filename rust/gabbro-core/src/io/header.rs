// the Header: a header's bindings, history and element format, its axes
// and keys, and the text a writer emits; and its conversion to and from
// the format-free Meta.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/file.c and gb_copy_meta in src/cli/gbutil.c;
// implements docs/specs/rsf-v1.md.



use crate::axis::{Axis, MAX_DIM};
use crate::fmt::{fmt_double, parse_double, parse_int, parse_int64};
use crate::io::format::Format;
use crate::io::grammar::{self, Dict};
use crate::meta::{Kv, Meta};
use crate::{bail, Result};

// ---- the header ----------------------------------------------------------

/// The stems of an axis's keys: `n1`, `d1`, `o1`, `label1`, `unit1`.
const AXIS_KEYS: [&str; 5] = ["n", "d", "o", "label", "unit"];

/// A header's bindings, its history lines, and its element format.
#[derive(Debug, Clone, PartialEq)]
pub struct Header {
    pub dict: Dict,
    pub history: Vec<String>,
    pub format: Format,
}

impl Default for Header {
    fn default() -> Self {
        let mut h = Header { dict: Dict::new(), history: Vec::new(), format: Format::NativeFloat };
        h.set_format(Format::NativeFloat);
        h
    }
}

/// The keys the writer emits from the shape and the binary, last, so
/// that they win over any stray binding of the same name.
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

impl Header {
    /// The keys that are not the axes, the format or `in=`, in order:
    /// what a tool carries from input to output.
    pub fn keys(&self) -> impl Iterator<Item = (&str, &str)> {
        self.dict.iter().filter(|kv| !is_reserved(&kv.key)).map(|kv| (kv.key.as_str(), kv.val.as_str()))
    }

    /// The highest axis with a count bound.
    pub fn ndim(&self) -> usize {
        (1..=MAX_DIM)
            .filter(|i| {
                self.dict
                    .get(&format!("n{i}"))
                    .and_then(parse_int)
                    .map(|n| n >= 0)
                    .unwrap_or(false)
            })
            .max()
            .unwrap_or(0)
    }

    /// Axis `i` (1-based); an axis inside ndim with no binding is one sample.
    pub fn axis(&self, i: usize) -> Axis {
        let mut ax = Axis::default();
        // a negative count is refused by guard when the header is read
        if let Some(n) = self.dict.get(&format!("n{i}")).and_then(parse_int).and_then(|n| usize::try_from(n).ok()) {
            ax.n = n;
        }
        if let Some(d) = self.dict.get(&format!("d{i}")).and_then(parse_double) {
            ax.d = d;
        }
        if let Some(o) = self.dict.get(&format!("o{i}")).and_then(parse_double) {
            ax.o = o;
        }
        ax.label = self.dict.get(&format!("label{i}")).map(str::to_string);
        ax.unit = self.dict.get(&format!("unit{i}")).map(str::to_string);
        ax
    }

    pub fn axes(&self) -> Vec<Axis> {
        (1..=self.ndim()).map(|i| self.axis(i)).collect()
    }

    /// The counts n1..n_ndim, axis 1 first.
    pub fn shape(&self) -> Vec<usize> {
        self.axes().iter().map(|a| a.n).collect()
    }

    /// Elements in the file, or None when the product overflows.
    pub fn size(&self) -> Option<i64> {
        self.axes().iter().try_fold(1i64, |p, a| p.checked_mul(i64::try_from(a.n).ok()?))
    }

    pub fn esize(&self) -> usize {
        self.format.esize()
    }

    pub fn get(&self, key: &str) -> Option<&str> {
        self.dict.get(key)
    }

    pub fn get_float(&self, key: &str) -> Option<f64> {
        self.dict.get(key).and_then(parse_double)
    }

    pub fn get_int(&self, key: &str) -> Option<i64> {
        self.dict.get(key).and_then(parse_int64)
    }

    pub fn set_axis(&mut self, i: usize, ax: &Axis) -> Result<()> {
        if !(1..=MAX_DIM).contains(&i) {
            bail!("axis {i} outside 1..{MAX_DIM}");
        }
        // the header's count is the C tools' int
        if ax.n > i32::MAX as usize {
            bail!("axis {i} has {} samples, past the {} a header holds", ax.n, i32::MAX);
        }
        for s in [&ax.label, &ax.unit].into_iter().flatten() {
            if !grammar::value_ok(s) {
                bail!("the label or unit of axis {i} holds a newline or the binary separator");
            }
        }
        self.dict.set(&format!("n{i}"), &ax.n.to_string(), false);
        self.dict.set(&format!("d{i}"), &fmt_double(ax.d), false);
        self.dict.set(&format!("o{i}"), &fmt_double(ax.o), false);
        for (stem, v) in [("label", &ax.label), ("unit", &ax.unit)] {
            let key = format!("{stem}{i}");
            match v {
                Some(s) => self.dict.set(&key, s, true),
                None => {
                    self.dict.remove(&key);
                }
            }
        }
        Ok(())
    }

    /// Drop axis `i` and every axis key above it.
    pub fn truncate_axes(&mut self, nd: usize) {
        for i in nd + 1..=MAX_DIM {
            for stem in AXIS_KEYS {
                self.dict.remove(&format!("{stem}{i}"));
            }
        }
    }

    pub fn set_format(&mut self, f: Format) {
        self.format = f;
        self.dict.set("data_format", f.name(), true);
        self.dict.set("esize", &f.esize().to_string(), false);
    }

    pub fn put_string(&mut self, key: &str, val: &str) -> Result<()> {
        if !grammar::value_ok(val) {
            bail!("the value of '{key}' holds a newline or the binary separator");
        }
        self.dict.set(key, val, true);
        Ok(())
    }

    pub fn put_float(&mut self, key: &str, val: f64) {
        self.dict.set(key, &fmt_double(val), false);
    }

    pub fn put_int(&mut self, key: &str, val: i64) {
        self.dict.set(key, &val.to_string(), false);
    }

    /// Copy the shape, the history, and the free keys of `from`, with
    /// its format; keys starting with `skip` are left behind.
    pub fn copy_meta(&mut self, from: &Header, skip: Option<&str>) -> Result<()> {
        self.set_format(from.format);
        for (i, ax) in from.axes().iter().enumerate() {
            self.set_axis(i + 1, ax)?;
        }
        self.history.extend(from.history.iter().cloned());
        for kv in from.dict.iter() {
            if is_reserved(&kv.key) || skip.map(|p| kv.key.starts_with(p)).unwrap_or(false) {
                continue;
            }
            self.put_string(&kv.key, &kv.val)?;
        }
        Ok(())
    }

    /// The checks every reader makes once, at open (rsf-v1, hostile headers).
    pub(crate) fn guard(&self) -> Result<()> {
        for i in 1..=MAX_DIM {
            if let Some(v) = self.dict.get(&format!("n{i}")) {
                match parse_int(v) {
                    None => bail!("axis {i} has n={v}, not a count"),
                    Some(n) if n < 0 => bail!("axis {i} has n={n}"),
                    _ => {}
                }
            }
        }
        let Some(size) = self.size() else { bail!("the product of n1..n{} overflows int64", self.ndim()) };
        if self.format != Format::AsciiFloat {
            if let Some(n) = self.dict.get("esize").and_then(parse_int)
                && n as usize != self.format.esize() {
                    bail!("esize={n} disagrees with {}", self.format.name());
                }
            if size.checked_mul(self.esize() as i64).is_none() {
                bail!("the byte count of the shape overflows int64");
            }
        }
        Ok(())
    }

    /// The header text as a writer emits it: history, free keys, then
    /// the shape keys, esize, data_format and in, which win.
    pub(crate) fn compose(&self, stamp: Option<&str>) -> Vec<u8> {
        let mut b = Vec::with_capacity(512);
        for line in self.history.iter().map(String::as_str).chain(stamp) {
            if line.starts_with("# ") {
                b.extend(line.bytes().map(|c| if c == b'"' { b'\'' } else { c }));
            } else {
                b.extend_from_slice(line.as_bytes());
            }
            b.push(b'\n');
        }
        let kv = |b: &mut Vec<u8>, key: &str, val: &str, quoted: bool| {
            b.extend_from_slice(key.as_bytes());
            b.push(b'=');
            if quoted {
                b.extend_from_slice(grammar::quote(val).as_bytes());
            } else {
                b.extend_from_slice(val.as_bytes());
            }
            b.push(b'\n');
        };
        for item in self.dict.iter().filter(|kv| !is_reserved(&kv.key)) {
            kv(&mut b, &item.key, &item.val, item.quoted);
        }
        let key_line = |b: &mut Vec<u8>, key: &str| {
            if let Some(v) = self.dict.get(key) {
                kv(b, key, v, self.dict.quoted(key));
            }
        };
        for i in 1..=self.ndim() {
            for stem in AXIS_KEYS {
                key_line(&mut b, &format!("{stem}{i}"));
            }
        }
        for key in ["esize", "data_format", "in"] {
            key_line(&mut b, key);
        }
        b
    }
}


impl Header {
    /// The format-free part of this header: its axes, its free keys (as a
    /// tool's output carries them, quoted) and its history.
    pub fn meta(&self) -> Meta {
        let nd = self.ndim();
        let stray = |i: usize| AXIS_KEYS[1..].iter().any(|s| self.dict.get(&format!("{s}{i}")).is_some());
        let last = (nd + 1..=MAX_DIM).rev().find(|&i| stray(i)).unwrap_or(nd);
        Meta {
            axes: self.axes(),
            keys: self.keys().map(|(k, v)| Kv { key: k.into(), val: v.into(), quoted: true }).collect(),
            history: self.history.clone(),
            beyond: (nd + 1..=last).map(|i| self.axis(i)).collect(),
        }
    }

    /// Write `m`'s axes, keys and history into this (fresh output) header,
    /// each key quoted or bare as `m` says.
    pub fn set_meta(&mut self, m: &Meta) -> Result<()> {
        for (i, ax) in m.axes.iter().enumerate() {
            self.set_axis(i + 1, ax)?;
        }
        self.truncate_axes(m.axes.len());
        for kv in &m.keys {
            if kv.quoted {
                self.put_string(&kv.key, &kv.val)?;
            } else if grammar::value_ok(&kv.val) {
                self.dict.set(&kv.key, &kv.val, false);
            } else {
                bail!("the value of '{}' holds the binary separator", kv.key);
            }
        }
        for line in &m.history {
            if !grammar::value_ok(line) {
                bail!("a history line is one line, without the binary separator");
            }
        }
        self.history.extend(m.history.iter().cloned());
        Ok(())
    }
}
