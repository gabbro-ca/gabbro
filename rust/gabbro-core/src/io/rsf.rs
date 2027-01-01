// RSF: the header text grammar and the ordered dictionary it binds into,
// the Header and its conversion to and from Meta, where a split binary goes
// under its scratch root, and reading and writing RSF files and pipes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/hdr.c, src/libgb/dict.c, src/libgb/file.c
// and gb_copy_meta in src/cli/gbutil.c; implements docs/specs/rsf-v1.md
// and ADR 0013.

use std::borrow::Cow;
use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{self, BufWriter, Read, Seek, Write};
use std::ops::Range;
use std::path::{Component, Path, PathBuf, Prefix};

use memmap2::Mmap;
use same_file::Handle;

use crate::axis::Axis;
use crate::io::dtype::{Dtype, Precision};
use crate::io::stream::{
    Std, file_path, home_dir, is_stdin, refuse_terminal, resolve, same_file, std_is_file,
    stream_path,
};
use crate::meta::{Kv, Meta, Value};
use crate::meta::{parse_double, parse_int64};
use crate::token;
use crate::{Error, Result, bail};
// ---- the header grammar --------------------------------------------------
/// The stems of an axis's keys: `n1`, `d1`, `o1`, `label1`, `unit1`.
const AXIS_KEYS: [&str; 5] = ["n", "d", "o", "label", "unit"];

/// The keys an RSF header uses for the shape and the binary (`n1`, `d1`,
/// `o1`, `label1`, `unit1` and the rest of an axis's keys, `esize`,
/// `data_format` and `in`). A reader leaves them out of the free keys, and
/// a writer refuses a free key with one of these names.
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

/// An integer as an RSF header counts one: within a C int.
fn parse_int(s: &str) -> Option<i32> {
    parse_int64(s).and_then(|v| i32::try_from(v).ok())
}

/// The most axes a header holds: a key names its axis with one digit
/// (`n1` to `n9`), as the C tools have it.
pub const MAX_DIM: usize = 9;

/// How a binary spells its samples: host order, big-endian (xdr), or text.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Encoding {
    Native,
    Xdr,
    Ascii,
}

impl Encoding {
    /// The name `data_format` gives it, before the type.
    pub fn name(self) -> &'static str {
        match self {
            Encoding::Native => "native",
            Encoding::Xdr => "xdr",
            Encoding::Ascii => "ascii",
        }
    }
}

/// RSF's `data_format` names, with the element type and encoding each
/// gives. Only float has an xdr and an ascii form.
const DATA_FORMATS: [(&str, Dtype, Encoding); 8] = [
    ("native_float", Dtype::F32, Encoding::Native),
    ("native_double", Dtype::F64, Encoding::Native),
    ("native_complex", Dtype::C32, Encoding::Native),
    ("native_int", Dtype::I32, Encoding::Native),
    ("native_short", Dtype::I16, Encoding::Native),
    ("native_uchar", Dtype::U8, Encoding::Native),
    ("xdr_float", Dtype::F32, Encoding::Xdr),
    ("ascii_float", Dtype::F32, Encoding::Ascii),
];

/// The element type and encoding a `data_format` names.
fn data_format(name: &str) -> Result<(Dtype, Encoding)> {
    match DATA_FORMATS.iter().find(|(n, ..)| *n == name) {
        Some(&(_, d, e)) => Ok((d, e)),
        None => bail!("unsupported data_format '{name}'"),
    }
}

/// The native `data_format` of `dtype`, if RSF has one.
fn native_name(dtype: Dtype) -> Option<&'static str> {
    format_name(dtype, Encoding::Native)
}

/// The `data_format` of `dtype` in `encoding`, if RSF has one.
fn format_name(dtype: Dtype, encoding: Encoding) -> Option<&'static str> {
    DATA_FORMATS
        .iter()
        .find(|&&(_, d, e)| d == dtype && e == encoding)
        .map(|(n, ..)| *n)
}

/// The element type and encoding a `data_format` names, with the names
/// there are when it names none.
pub fn parse_data_format(name: &str) -> std::result::Result<(Dtype, Encoding), String> {
    DATA_FORMATS
        .iter()
        .find(|(n, ..)| *n == name)
        .map(|&(_, d, e)| (d, e))
        .ok_or_else(|| {
            let names: Vec<&str> = DATA_FORMATS.iter().map(|(n, ..)| *n).collect();
            format!(
                "no data_format named '{name}' (there are {})",
                names.join(", ")
            )
        })
}

/// Refuse samples of `dtype` in a binary of `encoding`: only float has an
/// xdr and an ascii form (a native one is [`check_writable`]'s to refuse).
pub fn check_encoding(dtype: Dtype, encoding: Encoding) -> Result<()> {
    if encoding != Encoding::Native && format_name(dtype, encoding).is_none() {
        bail!(
            "an RSF {} binary holds float samples only, not {dtype}; convert them to float first (gb dd --type=float)",
            encoding.name()
        );
    }
    Ok(())
}

/// Refuse a cube RSF can't hold: more than MAX_DIM axes, an axis with more
/// samples than the C tools' int holds, samples of a type with no
/// `data_format` (int8, int64, the unsigned types past uint8, complex128),
/// or a free key named like one RSF uses for the shape. A writer checks
/// this when it is made, before anything is created.
pub fn check_writable(m: &Meta, dtype: Dtype) -> Result<()> {
    if native_name(dtype).is_none() {
        bail!("RSF has no data_format for {dtype} samples; write a zarr store instead");
    }
    check_meta(m)
}

/// Refuse a header RSF can't write: past MAX_DIM axes, a count past a C
/// int, a free key named like one RSF uses for the shape, one its reader
/// takes as prose or one that is not a key token, and a value, label,
/// unit or history line that is not one line without the binary
/// separator.
fn check_meta(m: &Meta) -> Result<()> {
    if m.axes.len() > MAX_DIM {
        bail!(
            "RSF holds at most {MAX_DIM} axes, and this cube has {}; write a zarr store instead",
            m.axes.len()
        );
    }
    if let Some(kv) = m.keys.iter().find(|kv| is_reserved(&kv.key)) {
        bail!(
            "RSF uses the key '{}' for the shape or the binary, so it can't be a free key; rename it, or write a zarr store",
            kv.key
        );
    }
    if let Some(kv) = m.keys.iter().find(|kv| kv.key.len() >= KEY_MAX) {
        bail!(
            "RSF reads a key of {KEY_MAX} bytes or more as prose, so '{}...' can't be written; shorten it, or write a zarr store",
            &kv.key[..kv.key.floor_char_boundary(32)]
        );
    }
    if let Some(kv) = m.keys.iter().find(|kv| !is_key(&kv.key)) {
        bail!(
            "RSF can't write a key named {:?}: a key is a letter or underscore, then letters, digits and underscores; rename it, or write a zarr store",
            kv.key
        );
    }
    for (i, ax) in m.axes.iter().enumerate().map(|(i, a)| (i + 1, a)) {
        if ax.n > i32::MAX as usize {
            bail!(
                "axis {i} has {} samples, past the {} an RSF header holds; write a zarr store instead",
                ax.n,
                i32::MAX
            );
        }
        if [&ax.label, &ax.unit]
            .into_iter()
            .flatten()
            .any(|s| !value_ok(s))
        {
            bail!(
                "the label or unit of axis {i} holds a newline or the binary separator, which an RSF header can't carry"
            );
        }
    }
    if let Some(kv) = m
        .keys
        .iter()
        .find(|kv| matches!(&kv.val, Value::Str(s) | Value::Bare(s) if !value_ok(s)))
    {
        bail!(
            "the value of '{}' holds a newline or the binary separator, which an RSF header can't carry; write a zarr store",
            kv.key
        );
    }
    if m.history.iter().any(|line| !value_ok(line)) {
        bail!(
            "a history line holds a newline or the binary separator, which an RSF header can't carry"
        );
    }
    Ok(())
}
/// The bytes that separate header text from a binary in the same stream.
pub const SEP: &[u8] = b"\x0c\x0c\x04";
/// The longest header a reader accepts.
pub const HDR_MAX: usize = 1 << 20;
/// A key this long or longer is prose, not a key (rsf-v1).
const KEY_MAX: usize = 256;

/// One binding of header text, and whether its value is written quoted.
#[derive(Debug, Clone, PartialEq)]
pub struct Binding {
    pub key: String,
    pub val: String,
    pub quoted: bool,
}

/// The bindings of a header: iteration is in first-assignment order,
/// while each value follows last-assignment-wins.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Dict {
    items: Vec<Binding>,
    index: HashMap<String, usize>,
}

impl Dict {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn set(&mut self, key: &str, val: &str, quoted: bool) {
        match self.index.get(key) {
            Some(&i) => {
                self.items[i].val = val.to_string();
                self.items[i].quoted = quoted;
            }
            None => {
                self.index.insert(key.to_string(), self.items.len());
                self.items.push(Binding {
                    key: key.into(),
                    val: val.into(),
                    quoted,
                });
            }
        }
    }

    pub fn get(&self, key: &str) -> Option<&str> {
        self.index.get(key).map(|&i| self.items[i].val.as_str())
    }

    pub fn quoted(&self, key: &str) -> bool {
        self.index
            .get(key)
            .map(|&i| self.items[i].quoted)
            .unwrap_or(false)
    }

    pub fn remove(&mut self, key: &str) -> bool {
        let Some(i) = self.index.remove(key) else {
            return false;
        };
        self.items.remove(i);
        for v in self.index.values_mut() {
            if *v > i {
                *v -= 1;
            }
        }
        true
    }

    pub fn iter(&self) -> impl Iterator<Item = &Binding> {
        self.items.iter()
    }

    pub fn len(&self) -> usize {
        self.items.len()
    }

    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }
}

fn is_key_start(c: u8) -> bool {
    c.is_ascii_alphabetic() || c == b'_'
}
fn is_key_char(c: u8) -> bool {
    c.is_ascii_alphanumeric() || c == b'_'
}
/// Whether `k` reads back as one key: a key start, then key characters.
fn is_key(k: &str) -> bool {
    k.as_bytes()
        .split_first()
        .is_some_and(|(&c, rest)| is_key_start(c) && rest.iter().all(|&c| is_key_char(c)))
}
fn is_blank(c: u8) -> bool {
    c == b' ' || c == b'\t'
}

/// C-locale whitespace, which ends a bare value: Rust's ASCII whitespace
/// leaves out the vertical tab.
fn is_space(c: u8) -> bool {
    c.is_ascii_whitespace() || c == b'\x0b'
}

/// What a line of header text is.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LineKind {
    /// No binding anywhere: ignored.
    Prose,
    /// Opens with a binding: every token on it binds.
    Keys,
    /// Opens with `# `, or with prose followed by a binding: kept
    /// verbatim, binds nothing.
    History,
}

/// The index just past the `=` of a binding that starts at `s[i]`, or 0.
fn token_at(s: &[u8], mut i: usize) -> usize {
    if i >= s.len() || !is_key_start(s[i]) {
        return 0;
    }
    while i < s.len() && is_key_char(s[i]) {
        i += 1;
    }
    while i < s.len() && is_blank(s[i]) {
        i += 1;
    }
    if i >= s.len() || s[i] != b'=' {
        return 0;
    }
    i + 1
}

pub fn line_kind(s: &[u8]) -> LineKind {
    let mut i = 0;
    while i < s.len() && is_blank(s[i]) {
        i += 1;
    }
    if i + 1 < s.len() && s[i] == b'#' && s[i + 1] == b' ' {
        return LineKind::History;
    }
    if token_at(s, i) != 0 {
        return LineKind::Keys;
    }
    if has_binding(s) {
        return LineKind::History;
    }
    LineKind::Prose
}

/// Whether a binding starts anywhere in `s`: some `=` with, before it
/// (past any blanks), a run of key characters that holds a key start,
/// the same as `token_at` succeeding at some position, in one pass rather
/// than a scan from every position (which was quadratic in the length of
/// a line, minutes for a hostile 1 MiB one).
fn has_binding(s: &[u8]) -> bool {
    // the run of key characters just read, or just before the blanks
    // being read, and whether it holds a key start
    let (mut in_run, mut started) = (false, false);
    for &c in s {
        if is_key_char(c) {
            if !in_run {
                (in_run, started) = (true, false);
            }
            started |= is_key_start(c);
        } else if is_blank(c) {
            in_run = false;
        } else if c == b'=' && started {
            return true;
        } else {
            (in_run, started) = (false, false);
        }
    }
    false
}

/// The closing quote of a token opening at `s[0]`, honouring escapes.
fn find_close(s: &[u8], quote: u8) -> Option<usize> {
    let mut i = 1;
    while i < s.len() {
        if s[i] == b'\\' {
            i += 2;
            continue;
        }
        if s[i] == quote {
            return Some(i);
        }
        i += 1;
    }
    None
}

/// A quoted body with `\\` and `\<quote>` resolved; any other backslash
/// is kept with the byte after it.
fn unescape(src: &[u8], quote: u8) -> Vec<u8> {
    let mut out = Vec::with_capacity(src.len());
    let mut i = 0;
    while i < src.len() {
        if src[i] == b'\\' && i + 1 < src.len() && (src[i + 1] == b'\\' || src[i + 1] == quote) {
            out.push(src[i + 1]);
            i += 2;
        } else {
            out.push(src[i]);
            i += 1;
        }
    }
    out
}

fn text(b: &[u8]) -> String {
    match std::str::from_utf8(b) {
        Ok(s) => s.to_string(),
        Err(_) => b.iter().map(|&c| c as char).collect(), // latin-1 fallback
    }
}

fn parse_line(d: &mut Dict, s: &[u8]) -> Result<()> {
    let len = s.len();
    let mut i = 0;
    while i < len {
        if !is_key_start(s[i]) {
            i += 1;
            continue;
        }
        let kbeg = i;
        while i < len && is_key_char(s[i]) {
            i += 1;
        }
        let kend = i;
        while i < len && is_blank(s[i]) {
            i += 1;
        }
        if i >= len || s[i] != b'=' {
            i = kend;
            continue;
        }
        i += 1;
        while i < len && is_blank(s[i]) {
            i += 1;
        }
        if i >= len {
            break;
        }
        if kend - kbeg >= KEY_MAX {
            i = kend;
            continue;
        }
        let key = text(&s[kbeg..kend]);
        if s[i] == b'"' || s[i] == b'\'' {
            let quote = s[i];
            match find_close(&s[i..], quote) {
                Some(close) => {
                    let val = text(&unescape(&s[i + 1..i + close], quote));
                    d.set(&key, &val, true);
                    i += close + 1;
                    continue;
                }
                None => bail!("the value of '{key}' opens a quote that never closes"),
            }
        }
        let vbeg = i;
        while i < len && !is_space(s[i]) {
            i += 1;
        }
        if i > vbeg {
            d.set(&key, &text(&s[vbeg..i]), false);
        }
    }
    Ok(())
}

/// Bind every key=value token of `text` into `d`, later assignments
/// winning, and return the history lines in order.
pub fn parse(d: &mut Dict, text_: &[u8]) -> Result<Vec<String>> {
    let mut hist = Vec::new();
    for line in text_.split(|&c| c == b'\n') {
        if line.is_empty() {
            continue;
        }
        match line_kind(line) {
            LineKind::Keys => parse_line(d, line)?,
            LineKind::History => hist.push(text(line)),
            LineKind::Prose => {}
        }
    }
    Ok(hist)
}

/// One line, without the binary separator: what any header value must be.
pub fn value_ok(v: &str) -> bool {
    !v.contains('\n') && !v.as_bytes().windows(3).any(|w| w == SEP)
}

/// A value a tool may take as a parameter: one line, no double quote,
/// and no backslash before another or at the end.
pub fn value_plain(v: &str) -> bool {
    if !value_ok(v) {
        return false;
    }
    let b = v.as_bytes();
    for (i, &c) in b.iter().enumerate() {
        if c == b'"' {
            return false;
        }
        if c == b'\\' && (i + 1 == b.len() || b[i + 1] == b'\\') {
            return false;
        }
    }
    true
}

/// A bare value as a free key holds it, so that a header goes through a
/// tool as it came. It is a number only when it is spelled as the writer
/// spells that number: an int64 as its digits (`42`, `-5`; not `007`,
/// `+5`, `-0`), and a finite double as [`token::key_double`] gives it
/// (`0.5`, `2.0`; not `0.50`, `.5`, `5.`, `1e5`). Any other token is
/// kept as it was read: a number in another spelling, one with more
/// digits than a double holds, an integer past int64 (#601), `inf` and
/// `nan` in any spelling, and every other word. What is read as a number
/// is then written back with the same characters, and what is not is
/// written back as the token it was.
fn bare(v: &str) -> Value {
    if let Ok(i) = v.parse::<i64>()
        && i.to_string() == v
    {
        return Value::Int(i);
    }
    match v.parse::<f64>() {
        Ok(f) if f.is_finite() && token::key_double(f) == v => Value::Float(f),
        _ => Value::Bare(v.to_string()),
    }
}

/// Whether `v` reads back as the bare token it is: not empty, no blank
/// or other whitespace in it (a bare value ends there), and no quote at
/// its start (which opens a quoted value).
fn bare_ok(v: &str) -> bool {
    !v.is_empty() && !v.starts_with(['"', '\'']) && !v.bytes().any(is_space)
}

/// The quoted form of a value: a quote is escaped, and so is a backslash
/// before a backslash, a quote, or the closing quote.
pub fn quote(val: &str) -> String {
    let b = val.as_bytes();
    let mut out = Vec::with_capacity(b.len() + 2);
    out.push(b'"');
    for (i, &c) in b.iter().enumerate() {
        let next = b.get(i + 1).copied();
        if c == b'"' || (c == b'\\' && matches!(next, None | Some(b'\\') | Some(b'"'))) {
            out.push(b'\\');
        }
        out.push(c);
    }
    out.push(b'"');
    String::from_utf8(out).expect("quoting keeps utf-8")
}

// ---- the header ----------------------------------------------------------

/// An RSF header, typed: its axes, its free keys, its history lines, its
/// samples' element type and encoding, and where the samples are (`in=`).
/// The key=value text is parsed into this once, as it is read
/// ([`Header::read`]), and written from it ([`Header::compose`]); nothing
/// else looks up a key by its spelling.
#[derive(Debug, Clone)]
pub struct Header {
    pub axes: Vec<Axis>,
    pub keys: Vec<Kv>,
    pub history: Vec<String>,
    pub dtype: Dtype,
    pub encoding: Encoding,
    /// Where the samples are: `stdin` when they follow the header in the
    /// same stream, else a path.
    pub data_in: Option<String>,
    /// The d<i> and o<i> that were not numbers, as (key, token), for
    /// [`Header::number_notes`].
    not_numbers: Vec<(String, String)>,
}

/// Two headers are equal when they hold the same cube: the notes kept
/// about d<i> and o<i> tokens that were not numbers are about how one was
/// read, so they don't count.
impl PartialEq for Header {
    fn eq(&self, other: &Self) -> bool {
        self.axes == other.axes
            && self.keys == other.keys
            && self.history == other.history
            && self.dtype == other.dtype
            && self.encoding == other.encoding
            && self.data_in == other.data_in
    }
}

impl Default for Header {
    fn default() -> Self {
        Header {
            axes: Vec::new(),
            keys: Vec::new(),
            history: Vec::new(),
            dtype: Dtype::F32,
            encoding: Encoding::Native,
            data_in: None,
            not_numbers: Vec::new(),
        }
    }
}

impl Header {
    /// Parse header text and make the checks every reader makes once
    /// (rsf-v1, hostile headers): each count an int at least 0, a shape
    /// whose element and byte counts fit int64, and an esize that agrees
    /// with the data_format.
    pub fn read(text: &[u8]) -> Result<Header> {
        let mut dict = Dict::new();
        let history = parse(&mut dict, text)?;
        let (dtype, encoding) = match dict.get("data_format") {
            Some(f) => data_format(f)?,
            None => (Dtype::F32, Encoding::Native),
        };
        let mut ndim = 0;
        for i in 1..=MAX_DIM {
            if let Some(v) = dict.get(&format!("n{i}")) {
                match parse_int(v) {
                    None => bail!("axis {i} has n={v}, not a count"),
                    Some(n) if n < 0 => bail!("axis {i} has n={n}"),
                    _ => ndim = i,
                }
            }
        }
        let mut not_numbers = Vec::new();
        let mut axes = Vec::with_capacity(ndim);
        for i in 1..=ndim {
            // an axis inside ndim with no binding is one sample
            let mut ax = Axis::default();
            if let Some(n) = dict
                .get(&format!("n{i}"))
                .and_then(parse_int)
                .and_then(|n| usize::try_from(n).ok())
            {
                ax.n = n;
            }
            for (stem, at) in [("d", &mut ax.d), ("o", &mut ax.o)] {
                let key = format!("{stem}{i}");
                if let Some(tok) = dict.get(&key) {
                    match parse_double(tok) {
                        Some(v) => *at = v,
                        None => not_numbers.push((key, tok.to_string())),
                    }
                }
            }
            ax.label = dict.get(&format!("label{i}")).map(str::to_string);
            ax.unit = dict.get(&format!("unit{i}")).map(str::to_string);
            axes.push(ax);
        }
        let h = Header {
            axes,
            keys: keys_of(&dict),
            history,
            dtype,
            encoding,
            data_in: dict.get("in").map(str::to_string),
            not_numbers,
        };
        if h.size().is_none() {
            bail!("the product of n1..n{} overflows int64", h.ndim());
        }
        if encoding != Encoding::Ascii {
            if let Some(n) = dict.get("esize").and_then(parse_int)
                && n as usize != h.esize()
            {
                bail!(
                    "esize={n} disagrees with {}",
                    dict.get("data_format").unwrap_or("native_float")
                );
            }
            if h.bytes().is_none_or(|b| i64::try_from(b).is_err()) {
                bail!("the byte count of the shape overflows int64");
            }
        }
        Ok(h)
    }

    /// The number of axes.
    pub fn ndim(&self) -> usize {
        self.axes.len()
    }

    /// What to say of each d<i> or o<i> that is not a number (a decimal
    /// comma, a unit glued on), which is read as its default all the
    /// same: the file, the key, its token, the default.
    pub fn number_notes(&self, file: &str) -> Vec<String> {
        self.not_numbers
            .iter()
            .map(|(key, tok)| {
                let dflt = if key.starts_with('d') { "1" } else { "0" };
                format!(
                    "note: '{file}' has {key}={tok}, which is not a number, so it reads as the default, \
                     {key}={dflt}; a number is written like 0.004 or 4e-3, with no comma and no unit"
                )
            })
            .collect()
    }

    /// Elements in the file, or None when the product overflows.
    pub fn size(&self) -> Option<i64> {
        self.axes
            .iter()
            .try_fold(1i64, |p, a| p.checked_mul(i64::try_from(a.n).ok()?))
    }

    /// Bytes in a native or xdr binary, or None when the count overflows.
    pub fn bytes(&self) -> Option<u64> {
        u64::try_from(self.size()?)
            .ok()?
            .checked_mul(self.esize() as u64)
    }

    /// Bytes per element in a native or xdr binary.
    pub fn esize(&self) -> usize {
        self.dtype.size()
    }

    /// Native samples of `dtype`, refused when RSF has no name for it.
    pub fn set_dtype(&mut self, dtype: Dtype) -> Result<()> {
        if native_name(dtype).is_none() {
            bail!("RSF has no data_format for {dtype} samples");
        }
        (self.dtype, self.encoding) = (dtype, Encoding::Native);
        Ok(())
    }

    /// The header text as a writer emits it: history, free keys, then
    /// the axes' keys, esize, data_format and in. A history line that
    /// would read back as prose or as keys is written after `# `, so it
    /// reads back as history.
    pub(crate) fn compose(&self, stamp: Option<&str>) -> Vec<u8> {
        let mut b = Vec::with_capacity(512);
        for line in self.history.iter().map(String::as_str).chain(stamp) {
            let mark = line_kind(line.as_bytes()) != LineKind::History;
            if mark {
                b.extend_from_slice(b"# ");
            }
            if mark || line.starts_with("# ") {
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
                b.extend_from_slice(quote(val).as_bytes());
            } else {
                b.extend_from_slice(val.as_bytes());
            }
            b.push(b'\n');
        };
        for k in &self.keys {
            // text in quotes; a number, and a token kept as it was read
            // or typed, bare. a reader makes a Bare of a token it took as
            // one, and gb put of an integer or a decimal number as typed
            // (a sign, digits, a point, an e and its power: no blank and
            // no quote), so the guard on it should never fire
            let quoted = match &k.val {
                Value::Str(_) => true,
                Value::Bare(s) => !bare_ok(s),
                Value::Int(_) | Value::Float(_) => false,
            };
            kv(&mut b, &k.key, &k.val.to_string(), quoted);
        }
        for (i, ax) in self.axes.iter().enumerate().map(|(i, a)| (i + 1, a)) {
            kv(&mut b, &format!("n{i}"), &ax.n.to_string(), false);
            kv(&mut b, &format!("d{i}"), &token::double(ax.d), false);
            kv(&mut b, &format!("o{i}"), &token::double(ax.o), false);
            for (stem, v) in [("label", &ax.label), ("unit", &ax.unit)] {
                if let Some(s) = v {
                    kv(&mut b, &format!("{stem}{i}"), s, true);
                }
            }
        }
        kv(&mut b, "esize", &self.esize().to_string(), false);
        kv(
            &mut b,
            "data_format",
            format_name(self.dtype, self.encoding).unwrap_or("native_float"),
            true,
        );
        if let Some(v) = &self.data_in {
            kv(&mut b, "in", v, true);
        }
        b
    }

    /// The format-free part of this header: its axes, its free keys and
    /// its history.
    pub fn meta(&self) -> Meta {
        Meta {
            axes: self.axes.clone(),
            keys: self.keys.clone(),
            history: self.history.clone(),
        }
    }

    /// Take `m`'s axes, keys and history into this (fresh output) header,
    /// refused where RSF cannot hold them: more than nine axes, a count
    /// past the C tools' int, a free key with an axis key's name, or a
    /// label, unit, text value or history line holding a newline or the
    /// binary separator. Text is written quoted. A number is written
    /// bare, an integer as its digits and a float as
    /// [`token::key_double`] gives it: positional, the shortest token
    /// that reads back, with `.0` on a whole number so that it reads back
    /// as a float. A bare token kept from a header is written bare, as
    /// it was read.
    pub fn set_meta(&mut self, m: &Meta) -> Result<()> {
        check_meta(m)?;
        self.axes = m.axes.clone();
        for kv in &m.keys {
            match self.keys.iter_mut().find(|k| k.key == kv.key) {
                Some(k) => k.val = kv.val.clone(),
                None => self.keys.push(kv.clone()),
            }
        }
        self.history.extend(m.history.iter().cloned());
        Ok(())
    }
}

/// The free keys of a header's bindings, typed as every reader types
/// them: a quoted value is text, a bare one as [`bare`] takes it. The
/// keys RSF uses for the shape and the binary are left out, an axis key
/// past the last axis (a stray d3= with no n3=) among them.
fn keys_of(dict: &Dict) -> Vec<Kv> {
    dict.iter()
        .filter(|kv| !is_reserved(&kv.key))
        .map(|kv| {
            Kv::new(
                kv.key.as_str(),
                if kv.quoted {
                    Value::Str(kv.val.clone())
                } else {
                    bare(&kv.val)
                },
            )
        })
        .collect()
}

/// The free keys of header text, typed as [`Header::read`] types them.
/// The shape is not looked at, so this serves a caller that holds a
/// header's text and its samples already and wants the keys as a tool
/// reads them.
pub fn free_keys(text: &[u8]) -> Result<Vec<Kv>> {
    let mut dict = Dict::new();
    parse(&mut dict, text)?;
    Ok(keys_of(&dict))
}

// ---- where a split binary goes under its scratch root ---------------------
pub(crate) const HOME_TAG: &str = "myhome";

/// Where a binary for a header in the absolute, resolved directory `dir`
/// goes under the scratch root, relative to it (ADR 0013): `myhome/<rest>`
/// under the home directory, else the whole path without its root. A
/// Windows drive becomes its letter (`D:\data` -> `D/data`), and a share
/// `unc/<server>/<share>`, so the result is always relative and joining
/// it never replaces the root.
pub(crate) fn mirror_rel(dir: &Path, home: Option<&Path>) -> PathBuf {
    if let Some(rest) = home.and_then(|h| dir.strip_prefix(h).ok()) {
        return Path::new(HOME_TAG).join(rest);
    }
    let mut rel = PathBuf::new();
    for c in dir.components() {
        match c {
            Component::Prefix(p) => match p.kind() {
                Prefix::Disk(d) | Prefix::VerbatimDisk(d) => {
                    rel.push(char::from(d).to_ascii_uppercase().to_string())
                }
                Prefix::UNC(server, share) | Prefix::VerbatimUNC(server, share) => {
                    rel.push("unc");
                    rel.push(server);
                    rel.push(share);
                }
                Prefix::Verbatim(x) | Prefix::DeviceNS(x) => rel.push(x),
            },
            Component::Normal(n) => rel.push(n),
            Component::RootDir | Component::CurDir | Component::ParentDir => {}
        }
    }
    rel
}

// ---- reading -------------------------------------------------------------

enum Source {
    /// The whole binary, mapped, and how far sequential reads got.
    Mapped(Mapped, usize),
    /// The samples of a text binary, parsed whole at open.
    Parsed(Vec<u8>, usize),
    /// A pipe: the bytes already read past the header, then the rest of
    /// the stream, chained into one reader.
    Stream(Box<dyn Read + Send>),
}

/// A file mapped whole (None for an empty one, which can't be mapped) and
/// where its binary is in it.
struct Mapped {
    map: Option<Mmap>,
    binary: Range<usize>,
}

impl Mapped {
    fn bytes(&self) -> &[u8] {
        self.map.as_deref().map_or(&[], |m| &m[self.binary.clone()])
    }
}

/// An RSF file open for reading.
pub struct RsfIn {
    pub header: Header,
    /// The header's path, or None for stdin.
    pub path: Option<PathBuf>,
    /// Where the binary is on disk, as a file and a byte offset (the
    /// header itself for a packed file), when it is a file at all; another
    /// program can map it from there (numpy's memmap, say).
    pub binary: Option<(PathBuf, usize)>,
    src: Source,
}

/// Read header text from `r` up to the separator or the end. Returns the
/// text and, for an inline binary, the bytes already taken past it.
fn slurp(r: &mut dyn Read) -> Result<(Vec<u8>, Option<Vec<u8>>)> {
    let mut buf = Vec::with_capacity(8192);
    let mut chunk = vec![0u8; 65536];
    loop {
        let got = r.read(&mut chunk)?;
        if got == 0 {
            return Ok((buf, None));
        }
        let from = buf.len().saturating_sub(SEP.len() - 1);
        buf.extend_from_slice(&chunk[..got]);
        if let Some(at) = buf[from..].windows(SEP.len()).position(|w| w == SEP) {
            let at = from + at;
            let rest = buf.split_off(at + SEP.len());
            buf.truncate(at);
            if buf.len() > HDR_MAX {
                bail!("header exceeds 1 MiB, the cap, before any binary separator");
            }
            return Ok((buf, Some(rest)));
        }
        if buf.len() > HDR_MAX {
            bail!("header exceeds 1 MiB, the cap, before any binary separator");
        }
    }
}

/// The floats in `bytes`, host order, refused when they hold part of one.
fn floats(bytes: &[u8]) -> Result<impl Iterator<Item = f32> + '_> {
    let (whole, part) = bytes.as_chunks::<4>();
    if !part.is_empty() {
        bail!("an xdr or ascii binary is written a whole float at a time");
    }
    Ok(whole.iter().map(|&c| f32::from_ne_bytes(c)))
}

/// The numbers on a line of an ascii_float binary.
const ASCII_PER_LINE: usize = 8;

/// How a writer spells its samples, with what an ascii binary needs to
/// know of its line.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Spelling {
    Native,
    Xdr,
    /// `column` numbers are on the line being written.
    Ascii {
        column: usize,
    },
}

impl Spelling {
    fn of(e: Encoding) -> Spelling {
        match e {
            Encoding::Native => Spelling::Native,
            Encoding::Xdr => Spelling::Xdr,
            Encoding::Ascii => Spelling::Ascii { column: 0 },
        }
    }

    fn encoding(self) -> Encoding {
        match self {
            Spelling::Native => Encoding::Native,
            Spelling::Xdr => Encoding::Xdr,
            Spelling::Ascii { .. } => Encoding::Ascii,
        }
    }

    /// Write `bytes`, samples in host order, to `w` as this spells them:
    /// as they are, big-endian floats, or ascii text, each number the
    /// shortest that reads back as it (with an exponent past 1e16 or below
    /// 1e-4, as %g has it) and a space, [`ASCII_PER_LINE`] to a line.
    fn write(&mut self, w: &mut impl Write, bytes: &[u8]) -> io::Result<()> {
        let bad = |e: Error| io::Error::new(io::ErrorKind::InvalidInput, e.to_string());
        match self {
            Spelling::Native => w.write_all(bytes),
            Spelling::Xdr => floats(bytes)
                .map_err(bad)?
                .try_for_each(|v| w.write_all(&v.to_be_bytes())),
            Spelling::Ascii { column } => {
                for v in floats(bytes).map_err(bad)? {
                    match v.abs() {
                        a if !a.is_finite() => write!(w, "{} ", token::double(v.into()))?,
                        a if a != 0.0 && !(1e-4..1e16).contains(&a) => write!(w, "{v:e} ")?,
                        _ => write!(w, "{v} ")?,
                    }
                    *column += 1;
                    if *column == ASCII_PER_LINE {
                        w.write_all(b"\n")?;
                        *column = 0;
                    }
                }
                Ok(())
            }
        }
    }

    /// End the last line of an ascii binary, if it is part written.
    fn finish(self, w: &mut impl Write) -> io::Result<()> {
        match self {
            Spelling::Ascii { column } if column != 0 => w.write_all(b"\n"),
            _ => Ok(()),
        }
    }
}

/// The `count` floats of an ascii_float binary: numbers separated by
/// whitespace (commas too), nothing else.
fn parse_ascii(text: &[u8], count: usize) -> Result<Vec<f32>> {
    let mut out = Vec::new();
    out.try_reserve_exact(count)
        .map_err(|_| Error::out_of_memory("out of memory for the ascii samples"))?;
    for tok in text
        .split(|&c| is_space(c) || c == b',')
        .filter(|t| !t.is_empty())
    {
        let v = std::str::from_utf8(tok).ok().and_then(parse_double);
        match v {
            Some(v) if out.len() < count => out.push(v as f32),
            Some(_) => {
                bail!("ascii binary holds more than the {count} samples the header declares")
            }
            None => bail!(
                "ascii binary holds '{}', not a number",
                String::from_utf8_lossy(tok)
            ),
        }
    }
    if out.len() < count {
        bail!(
            "ascii binary holds {} samples, header declares {count}",
            out.len()
        );
    }
    Ok(out)
}

/// What the binary an `in=` names is, in the words of a refusal, when it
/// is there and can never be read as this header's binary (as C's
/// `binary_misfit` in file.c): a directory always, and a device or a
/// named pipe when the header declares samples in a binary format, since
/// neither has a size to hold to the header. None for a regular file and
/// for a name nothing holds.
fn binary_misfit(p: &Path, ascii: bool, count: usize) -> Option<&'static str> {
    let ft = fs::metadata(p).ok()?.file_type();
    if ft.is_file() {
        return None;
    }
    if ft.is_dir() {
        return Some("a directory");
    }
    if ascii || count == 0 {
        return None;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::FileTypeExt;
        if ft.is_char_device() || ft.is_block_device() {
            return Some("a device");
        }
        if ft.is_fifo() {
            return Some("a named pipe");
        }
    }
    None
}

fn map_file(f: &File) -> Result<Option<Mmap>> {
    if f.metadata()?.len() == 0 {
        return Ok(None);
    }
    // SAFETY: the map is read-only; like every mmap reader (numpy's
    // included) we accept that another process truncating the file under
    // us is undefined behaviour rather than defend against it.
    Ok(Some(unsafe { Mmap::map(f)? }))
}

impl crate::io::Source for RsfIn {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        self.read_exact(buf)
    }
}

impl RsfIn {
    /// What the header holds that was read as something else, worth
    /// saying once (see [`Header::number_notes`]).
    pub fn notes(&self) -> Vec<String> {
        let file = self
            .path
            .as_ref()
            .map_or("stdin".to_string(), |p| p.display().to_string());
        self.header.number_notes(&file)
    }

    /// Open `path`, or stdin when None. The binary is located and, when
    /// it can be measured, held to the size the header declares.
    pub fn open(path: Option<&Path>) -> Result<RsfIn> {
        match path {
            Some(p) => {
                let f = File::open(p)
                    .map_err(|e| Error::io(format!("cannot open '{}': {e}", p.display())))?;
                Self::open_after(Some((p, f)), Vec::new())
            }
            None => Self::open_after(None, Vec::new()),
        }
    }

    /// [`RsfIn::open`] of a named file already open, or of stdin (None),
    /// whose first bytes, `head`, were already read off it (to tell RSF
    /// from an arrow stream). A named pipe is read on from that one open:
    /// a second open would wait for a writer that is gone.
    pub(crate) fn open_after(named: Option<(&Path, File)>, head: Vec<u8>) -> Result<RsfIn> {
        let path = named.as_ref().map(|(p, _)| *p);
        let name = path
            .map(|p| p.display().to_string())
            .unwrap_or_else(|| "stdin".into());
        // a named file is owned; stdin is borrowed through a handle that
        // never closes it
        let stdin;
        let (file, stream_path, seekable): (&File, Option<PathBuf>, bool) = match &named {
            Some((p, f)) => {
                let regular = f.metadata().map(|m| m.is_file()).unwrap_or(false);
                (f, Some(p.to_path_buf()), regular)
            }
            None => {
                stdin = Handle::stdin()?;
                (
                    stdin.as_file(),
                    stream_path(Std::In, &stdin),
                    std_is_file(Std::In, &stdin),
                )
            }
        };
        let start = if seekable {
            (&mut &*file).stream_position()?
        } else {
            0
        };
        let (text, rest) = slurp(&mut io::Cursor::new(head).chain(file))?;
        if let Some(nul) = text.iter().position(|&c| c == 0) {
            bail!("header holds a NUL byte at offset {nul}");
        }
        let header = Header::read(&text)?;
        if header.ndim() == 0 {
            if text.is_empty() && rest.is_none() {
                bail!(
                    "'{name}' is empty (0 bytes); an output redirected onto its input is the usual cause"
                );
            }
            bail!("'{name}' is not an RSF header (no n1= line)");
        }
        let count = header.size().unwrap() as usize;
        // a text binary is any length; its sample count is checked as it parses
        let ascii = header.encoding == Encoding::Ascii;
        let want = if ascii {
            None
        } else {
            Some(count * header.esize())
        };
        let held = |have: usize| want.is_none_or(|w| w == have);

        let mut binary = None;
        let src = match rest {
            Some(rest) if seekable => {
                // packed and seekable: map the whole file, binary after the separator
                let off = start as usize + text.len() + SEP.len();
                let map = map_file(file)?;
                let have = map
                    .as_ref()
                    .map(|m| m.len())
                    .unwrap_or(0)
                    .saturating_sub(off);
                if !held(have) {
                    bail!(
                        "{name}: packed binary holds {have} bytes, header declares {}",
                        want.unwrap_or(0)
                    );
                }
                drop(rest);
                binary = stream_path.clone().map(|p| (p, off));
                Source::Mapped(
                    Mapped {
                        map,
                        binary: off..off + have,
                    },
                    0,
                )
            }
            // packed on a pipe: the bytes past the separator, then the rest
            // of that same pipe (a named one, or stdin)
            Some(rest) => {
                let tail: Box<dyn Read + Send> = match path {
                    Some(_) => Box::new(file.try_clone()?),
                    None => Box::new(io::stdin()),
                };
                Source::Stream(Box::new(io::Cursor::new(rest).chain(tail)))
            }
            None => {
                let in_val = header
                    .data_in
                    .as_deref()
                    .ok_or_else(|| Error::new("header has no in= key"))?;
                if in_val == "stdin" {
                    bail!("in=stdin but the stream holds no binary separator");
                }
                let resolve = |base: Option<&Path>| -> PathBuf {
                    let v = Path::new(in_val);
                    match base.and_then(Path::parent) {
                        Some(dir) if v.is_relative() && !dir.as_os_str().is_empty() => dir.join(v),
                        _ => v.to_path_buf(),
                    }
                };
                // a name that holds no file is said to be what it is before
                // it is opened: opening a named pipe waits for a writer
                let misfit = |p: &Path| match binary_misfit(p, ascii, count) {
                    Some(what) => Err(Error::new(format!(
                        "{name}: in= names {what}, not a file ({})",
                        p.display()
                    ))),
                    None => Ok(()),
                };
                let mut bin_path = resolve(stream_path.as_deref());
                misfit(&bin_path)?;
                let bf = match File::open(&bin_path) {
                    Ok(f) => f,
                    Err(_) if path.is_none() => {
                        bin_path = PathBuf::from(in_val);
                        misfit(&bin_path)?;
                        File::open(&bin_path).map_err(|e| {
                            Error::io(format!("cannot open binary '{}': {e}", bin_path.display()))
                        })?
                    }
                    Err(e) => {
                        return Err(Error::io(format!(
                            "cannot open binary '{}': {e}",
                            bin_path.display()
                        )));
                    }
                };
                let have = bf.metadata()?.len() as usize;
                if !held(have) {
                    bail!(
                        "{name}: binary holds {have} bytes, header declares {} ({})",
                        want.unwrap_or(0),
                        bin_path.display()
                    );
                }
                binary = Some((bin_path, 0));
                Source::Mapped(
                    Mapped {
                        map: map_file(&bf)?,
                        binary: 0..have,
                    },
                    0,
                )
            }
        };
        let mut src = src;
        if ascii {
            // ascii_float: parse the text whole into native floats
            let text = match &mut src {
                Source::Mapped(m, _) => Cow::Borrowed(m.bytes()),
                Source::Stream(r) => {
                    let mut t = Vec::new();
                    r.read_to_end(&mut t)
                        .map_err(|e| Error::io(format!("cannot read binary: {e}")))?;
                    Cow::Owned(t)
                }
                Source::Parsed(..) => unreachable!("parsed only here"),
            };
            let samples =
                parse_ascii(&text, count).map_err(|e| Error::new(format!("{name}: {e}")))?;
            src = Source::Parsed(bytemuck::cast_slice(&samples).to_vec(), 0);
            binary = None;
        }
        Ok(RsfIn {
            header,
            path: path.map(Path::to_path_buf),
            binary,
            src,
        })
    }

    /// The whole binary as one slice of host-order samples, when it is
    /// memory-mapped native samples or parsed text.
    pub fn mapped(&self) -> Option<&[u8]> {
        match &self.src {
            Source::Mapped(m, _) if self.header.encoding == Encoding::Native => Some(m.bytes()),
            Source::Parsed(v, _) => Some(v),
            _ => None,
        }
    }

    /// Fill `buf` with the next samples of the binary, in host order, or
    /// fail if it ends. `buf` holds whole samples.
    pub fn read_exact(&mut self, buf: &mut [u8]) -> Result<()> {
        let early = || Error::new("the input ended early");
        match &mut self.src {
            Source::Mapped(m, pos) => {
                buf.copy_from_slice(m.bytes().get(*pos..*pos + buf.len()).ok_or_else(early)?);
                *pos += buf.len();
            }
            Source::Parsed(v, pos) => {
                buf.copy_from_slice(v.get(*pos..*pos + buf.len()).ok_or_else(early)?);
                *pos += buf.len();
            }
            Source::Stream(r) => r.read_exact(buf).map_err(|e| match e.kind() {
                io::ErrorKind::UnexpectedEof => early(),
                _ => Error::io(format!("cannot read binary: {e}")),
            })?,
        }
        if self.header.encoding == Encoding::Xdr && cfg!(target_endian = "little") {
            let n = self.header.esize();
            debug_assert_eq!(buf.len() % n, 0, "a read of part of a sample");
            buf.chunks_exact_mut(n).for_each(<[u8]>::reverse);
        }
        Ok(())
    }

    /// Skip `n` bytes of the binary.
    pub fn skip(&mut self, n: usize) -> Result<()> {
        match &mut self.src {
            Source::Mapped(m, pos) => {
                if *pos + n > m.binary.len() {
                    bail!("the input ended early");
                }
                *pos += n;
                Ok(())
            }
            Source::Parsed(v, pos) => {
                if *pos + n > v.len() {
                    bail!("the input ended early");
                }
                *pos += n;
                Ok(())
            }
            Source::Stream(r) => {
                let got = io::copy(&mut r.by_ref().take(n as u64), &mut io::sink())
                    .map_err(|e| Error::io(format!("cannot read binary: {e}")))?;
                if got < n as u64 {
                    bail!("the input ended early");
                }
                Ok(())
            }
        }
    }

    /// Back to the first sample of a binary held whole, mapped or parsed,
    /// so that a second read takes the very bytes the first did, whatever
    /// the file's name is given to meanwhile. False for a stream, which
    /// cannot go back.
    pub fn rewind(&mut self) -> bool {
        match &mut self.src {
            Source::Mapped(_, pos) | Source::Parsed(_, pos) => {
                *pos = 0;
                true
            }
            Source::Stream(_) => false,
        }
    }

    /// The precision of a real-valued input, or an error naming its type.
    pub fn precision(&self) -> Result<Precision> {
        let d = self.header.dtype;
        Precision::of(d).ok_or_else(|| {
            Error::new(format!(
                "real samples only (float or double), and this input is {d}"
            ))
        })
    }
}

// ---- writing -------------------------------------------------------------
/// Where a named output's binary goes (ADR 0013).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Layout {
    /// Nothing asked for: packed, named output or pipe alike.
    Auto,
    /// One self-contained file: header, separator, binary.
    Packed,
    /// A relative datapath: the binary at `DIR/<name>@`, `DIR` relative to
    /// the header's directory (`.` is beside it), and `in=` relative too,
    /// so the two move together. A pipe is refused.
    Relative(PathBuf),
    /// An absolute datapath: the binary in a mirror of the header's
    /// directory under this root, or under [`default_scratch`] for None,
    /// and `in=` absolute. A pipe is refused.
    Absolute(Option<PathBuf>),
}

/// The scratch root of a split binary when none is named: `gabbro/rsf`
/// in the system's per-user cache directory, which no timer cleans
/// (`~/Library/Caches` on macOS, `%LOCALAPPDATA%` on Windows, and
/// `$XDG_CACHE_HOME` or `~/.cache` elsewhere). None when the system
/// names none.
pub fn default_scratch() -> Option<PathBuf> {
    let absolute = |v: Option<std::ffi::OsString>| v.map(PathBuf::from).filter(|p| p.is_absolute());
    let cache = if cfg!(windows) {
        absolute(std::env::var_os("LOCALAPPDATA"))
    } else if cfg!(target_os = "macos") {
        home_dir().map(|h| h.join("Library").join("Caches"))
    } else {
        absolute(std::env::var_os("XDG_CACHE_HOME"))
            .or_else(|| home_dir().map(|h| h.join(".cache")))
    };
    cache.map(|c| c.join("gabbro").join("rsf"))
}

/// Where an output's samples go.
enum Binary {
    /// After the header and the separator, in the same stream (`in="stdin"`).
    Packed,
    /// A file of its own, named by `in=` as `in_val`. Split, it sits in a
    /// mirror of the header's directory below `mirror_root`,
    /// whose emptied directories a discarded output removes again.
    File {
        path: PathBuf,
        in_val: String,
        mirror_root: Option<PathBuf>,
    },
}

/// A file an output writes, and whether it was there before: one it
/// made is removed if the output is discarded, and one it wrote into is
/// cut back to the `kept` bytes it held before (none, when overwritten),
/// or left alone when that length is unknown.
struct Target {
    path: PathBuf,
    made: bool,
    kept: Option<u64>,
}

type Stream = BufWriter<Box<dyn Write + Send>>;

/// How far the writer has got.
enum Stage {
    /// Nothing written yet: the header goes to this stream first.
    Header(Stream),
    /// The header is out. Samples go to `bin`, or after the header in its
    /// own stream when packed.
    Samples { hdr: Stream, bin: Option<Stream> },
    /// Finished, or discarded.
    Done,
}

/// An RSF file open for writing. Set the header, then write the binary;
/// the header goes out on the first write. Dropped without `finish`, it
/// removes what it made, so a failed run leaves nothing plausible behind.
pub struct RsfOut {
    pub header: Header,
    stamp: Option<String>,
    /// The header's file, unless it is a pipe.
    hdr_file: Option<Target>,
    binary: Binary,
    /// The binary's file once the header is out (a split output only).
    bin_file: Option<Target>,
    stage: Stage,
    /// Bytes of binary written so far.
    written: u64,
    /// How the samples are spelled, which the header says from the start.
    spelling: Spelling,
    /// A caution about where the output landed, for the tool to print.
    pub note: Option<String>,
}

fn mkdir_parents(p: &Path) -> Result<()> {
    if let Some(dir) = p.parent() {
        fs::create_dir_all(dir)
            .map_err(|e| Error::io(format!("cannot create directory '{}': {e}", dir.display())))?;
    }
    Ok(())
}

fn stream(w: impl Write + Send + 'static) -> Stream {
    BufWriter::with_capacity(1 << 20, Box::new(w))
}

impl RsfOut {
    /// Plan `path`'s binary (or stdout's, when None) by `layout` and
    /// create the header file.
    pub fn create(path: Option<&Path>, layout: Layout) -> Result<RsfOut> {
        Self::create_guarded(path, layout, Encoding::Native, &[])
    }

    /// [`RsfOut::create`], refusing first an output whose header or binary
    /// is one of `inputs` (a tool cannot read a file and overwrite it; a
    /// mapped input would be cut from under its reader). Every check is
    /// made before the output exists, so a refusal leaves nothing to
    /// clean up and touches no file.
    /// The samples are spelled as `form` says (an xdr or ascii form holds
    /// float samples only, which [`Sink::start`](crate::io::Sink::start)
    /// checks).
    pub fn create_guarded(
        path: Option<&Path>,
        layout: Layout,
        form: Encoding,
        inputs: &[PathBuf],
    ) -> Result<RsfOut> {
        let mut note = None;
        let stdout = Handle::stdout().ok();
        let (hdr_file, binary, hdr): (Option<Target>, Binary, Stream) = match path {
            None => match stdout.as_ref().and_then(|h| stream_path(Std::Out, h)) {
                // stdout redirected to a file: placed by that file's name
                Some(r) => {
                    if is_stdin(&r) {
                        bail!(
                            "standard output is redirected onto '{}', the file on standard input, which the \
                             shell emptied before the tool ran; write to another name, then mv",
                            r.display()
                        );
                    }
                    let binary = plan_binary(&r, &layout, &mut note)?;
                    refuse(&r, &binary, inputs)?;
                    // the shell made it, or emptied it (>), or kept what it
                    // held (>> or 1<>), which a failed run must leave; the
                    // length is the open file's, whatever its name is now
                    let kept = stdout
                        .as_ref()
                        .and_then(|h| h.as_file().metadata().ok())
                        .map(|m| m.len());
                    (
                        Some(Target {
                            path: r,
                            made: kept == Some(0),
                            kept,
                        }),
                        binary,
                        stream(io::stdout()),
                    )
                }
                None => {
                    refuse_terminal()?;
                    if matches!(layout, Layout::Relative(_) | Layout::Absolute(_)) {
                        bail!(
                            "a pipe has no name to place a binary file by; name the output, or leave it packed"
                        );
                    }
                    (None, Binary::Packed, stream(io::stdout()))
                }
            },
            Some(p) => {
                if is_stdin(p) {
                    bail!(
                        "'{}' is the file on standard input; a tool cannot read and overwrite one file. \
                         write to another name, then mv",
                        p.display()
                    );
                }
                let meta = fs::metadata(p).ok();
                let special = meta.as_ref().is_some_and(|m| !m.is_file());
                let binary = if special {
                    Binary::Packed
                } else {
                    plan_binary(p, &layout, &mut note)?
                };
                refuse(p, &binary, inputs)?;
                let f = File::create(p)
                    .map_err(|e| Error::io(format!("cannot create '{}': {e}", p.display())))?;
                (
                    Some(Target {
                        path: p.to_path_buf(),
                        made: meta.is_none(),
                        kept: Some(0),
                    }),
                    binary,
                    stream(f),
                )
            }
        };
        Ok(RsfOut {
            header: Header::default(),
            stamp: None,
            hdr_file,
            binary,
            bin_file: None,
            stage: Stage::Header(hdr),
            written: 0,
            spelling: Spelling::of(form),
            note,
        })
    }

    /// An output written through `out`, a descriptor the caller had open
    /// and named by its number (`-o /dev/fd/3`): packed, from where the
    /// descriptor stands, with nothing opened or emptied. A failed run
    /// leaves a regular file as one on standard output redirected to it
    /// does: removed when it held nothing, else cut back to its length.
    pub(crate) fn onto(out: File, layout: &Layout, form: Encoding) -> Result<RsfOut> {
        if matches!(layout, Layout::Relative(_) | Layout::Absolute(_)) {
            bail!(
                "an output on a descriptor other than standard output is packed, with no binary file of its own; \
                 name the output, redirect standard output to it, or leave it packed"
            );
        }
        let hdr_file = match file_path(&out) {
            Some(path) if is_stdin(&path) => bail!(
                "'{}' is the file on standard input; a tool cannot read and overwrite one file. write to another \
                 name, then mv",
                path.display()
            ),
            Some(path) => {
                let kept = out.metadata().ok().map(|m| m.len());
                Some(Target {
                    path,
                    made: kept == Some(0),
                    kept,
                })
            }
            None => None,
        };
        Ok(RsfOut {
            header: Header::default(),
            stamp: None,
            hdr_file,
            binary: Binary::Packed,
            bin_file: None,
            stage: Stage::Header(stream(out)),
            written: 0,
            spelling: Spelling::of(form),
            note: None,
        })
    }

    /// This writer's own history line, emitted after the inherited ones.
    pub fn set_stamp(&mut self, line: &str) -> Result<()> {
        if !value_ok(line) {
            bail!("a history line is one line, without the binary separator");
        }
        self.stamp = Some(line.to_string());
        Ok(())
    }

    /// Write the header, if it is not out yet, and open the binary.
    fn start_samples(&mut self) -> Result<()> {
        let Stage::Header(hdr) = &mut self.stage else {
            return Ok(());
        };
        let in_val = match &self.binary {
            Binary::Packed => "stdin",
            Binary::File { in_val, .. } => in_val,
        };
        self.header.data_in = Some(in_val.to_string());
        if self.header.ndim() == 0 {
            bail!("no axes set");
        }
        let packed = matches!(self.binary, Binary::Packed);
        let mut text = self.header.compose(self.stamp.as_deref());
        if text.len() + if packed { 1 + SEP.len() } else { 1 } > HDR_MAX {
            bail!("header would be {} bytes, past the 1 MiB cap", text.len());
        }
        if packed {
            text.push(b'\n');
            text.extend_from_slice(SEP);
        }
        hdr.write_all(&text)
            .map_err(|e| Error::io(format!("cannot write header: {e}")))?;
        let bin = match &self.binary {
            Binary::Packed => None,
            Binary::File { path, .. } => {
                hdr.flush()
                    .map_err(|e| Error::io(format!("cannot write header: {e}")))?;
                self.bin_file = Some(Target {
                    path: path.clone(),
                    made: !path.exists(),
                    kept: Some(0),
                });
                let f = File::create(path).map_err(|e| {
                    Error::io(format!("cannot create binary '{}': {e}", path.display()))
                })?;
                Some(stream(f))
            }
        };
        // everything that can fail is done; the header stream moves on
        if let Stage::Header(hdr) = std::mem::replace(&mut self.stage, Stage::Done) {
            self.stage = Stage::Samples { hdr, bin };
        }
        Ok(())
    }

    /// Write samples' bytes in host order, emitting the header first if it
    /// is not out. An xdr or ascii binary takes whole floats.
    pub fn write(&mut self, bytes: &[u8]) -> Result<()> {
        self.start_samples()?;
        let Stage::Samples { hdr, bin } = &mut self.stage else {
            bail!("the output is closed")
        };
        self.spelling
            .write(bin.as_mut().unwrap_or(hdr), bytes)
            .map_err(|e| Error::io(format!("cannot write binary: {e}")))?;
        self.written += bytes.len() as u64;
        Ok(())
    }

    /// Flush and close; the output is kept. Refused when the binary
    /// written is not the size the header gives, which every later read
    /// would refuse.
    pub fn finish(mut self) -> Result<()> {
        self.start_samples()?;
        let want = self.header.bytes();
        if want != Some(self.written) {
            bail!(
                "the binary holds {} bytes where the header gives {}",
                self.written,
                want.map_or_else(|| "more than can be counted".to_string(), |n| n.to_string())
            );
        }
        if let Stage::Samples { hdr, bin } = &mut self.stage {
            self.spelling
                .finish(bin.as_mut().unwrap_or(hdr))
                .map_err(|e| Error::io(format!("cannot write binary: {e}")))?;
            for w in bin.iter_mut().chain([hdr]) {
                w.flush()
                    .map_err(|e| Error::io(format!("cannot flush output: {e}")))?;
            }
        }
        self.stage = Stage::Done;
        Ok(())
    }

    /// Close the streams and remove (or empty) what this output wrote,
    /// and the mirror directories it made empty.
    fn discard(&mut self) {
        fn remove(t: &Target) {
            let Ok(m) = fs::symlink_metadata(&t.path) else {
                return;
            };
            let ft = m.file_type();
            if !(ft.is_file() || ft.is_symlink()) {
                return;
            }
            if t.made && fs::remove_file(&t.path).is_ok() {
                return;
            }
            if let Some(kept) = t.kept {
                let _ = fs::OpenOptions::new()
                    .write(true)
                    .open(&t.path)
                    .and_then(|f| f.set_len(kept));
            }
        }
        self.stage = Stage::Done;
        // what the streams held reaches the file before it is cut back
        let _ = io::stdout().flush();
        if let Some(t) = &self.hdr_file {
            remove(t);
        }
        if let Binary::File {
            path, mirror_root, ..
        } = &self.binary
        {
            // a binary planned but not yet opened was there before, if at all
            remove(self.bin_file.as_ref().unwrap_or(&Target {
                path: path.clone(),
                made: false,
                kept: Some(0),
            }));
            if let Some(root) = mirror_root {
                let mut dir = path.parent();
                while let Some(d) = dir {
                    if d == root.as_path() || !d.starts_with(root) || fs::remove_dir(d).is_err() {
                        break;
                    }
                    dir = d.parent();
                }
            }
        }
    }
}

impl crate::io::Sink for RsfOut {
    fn start(&mut self, m: &crate::meta::Meta, dtype: Dtype) -> Result<()> {
        // the writer refused this when it was made; a caller that made an
        // RsfOut directly gets the same refusal here
        check_writable(m, dtype)?;
        let form = self.spelling.encoding();
        check_encoding(dtype, form)?;
        self.header.set_dtype(dtype)?;
        self.header.encoding = form;
        self.header.set_meta(m)
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        RsfOut::write(self, bytes)
    }
}

impl Drop for RsfOut {
    fn drop(&mut self) {
        if !matches!(self.stage, Stage::Done) {
            self.discard();
        }
    }
}

/// Refuse when the header at `target`, or the binary planned for it, is
/// the same file as one of `inputs`.
fn refuse(target: &Path, binary: &Binary, inputs: &[PathBuf]) -> Result<()> {
    let bin = match binary {
        Binary::Packed => None,
        Binary::File { path, .. } => Some(path.as_path()),
    };
    for t in [Some(target), bin].into_iter().flatten() {
        if inputs.iter().any(|i| same_file(i, t)) {
            bail!(
                "'{}' is also an input; a tool cannot read and overwrite one file. write to another name, then mv",
                t.display()
            );
        }
    }
    Ok(())
}

/// Where `path`'s binary goes by `layout`: after the header, at a path
/// relative to it, or in the mirror of its directory under an absolute
/// root (made here), with a note when the header itself is under that root.
fn plan_binary(path: &Path, layout: &Layout, note: &mut Option<String>) -> Result<Binary> {
    let base = path
        .file_name()
        .map(|b| b.to_string_lossy().into_owned())
        .unwrap_or_default();
    let root = match layout {
        Layout::Auto | Layout::Packed => return Ok(Binary::Packed),
        Layout::Relative(dir) => return relative_binary(path, dir, &base),
        Layout::Absolute(Some(root)) => root.clone(),
        Layout::Absolute(None) => default_scratch().ok_or_else(|| {
            Error::new(format!(
                "this system names no cache directory to put the binary of '{}' under; name a directory for the \
                 absolute datapath, or leave the output packed",
                path.display()
            ))
        })?,
    };
    fs::create_dir_all(&root)
        .map_err(|e| Error::io(format!("cannot create directory '{}': {e}", root.display())))?;
    let rroot = resolve(&root).map_err(|e| {
        Error::io(format!(
            "cannot resolve directory '{}': {e}",
            root.display()
        ))
    })?;
    let dir = match path.parent() {
        Some(d) if !d.as_os_str().is_empty() => d.to_path_buf(),
        _ => std::env::current_dir()?,
    };
    let rdir = resolve(&dir).map_err(|e| {
        Error::io(format!(
            "cannot resolve directory '{}' of '{}': {e}",
            dir.display(),
            path.display()
        ))
    })?;
    if rdir.starts_with(&rroot) {
        *note = Some(format!(
            "note: '{}' is under '{}', where binaries live and work does not; keep headers and scripts in a \
             backed-up directory",
            path.display(),
            rroot.display()
        ));
    }
    let rhome = home_dir().and_then(|h| resolve(&h).ok());
    let mut bin = rroot
        .join(mirror_rel(&rdir, rhome.as_deref()))
        .join(&base)
        .into_os_string();
    bin.push("@");
    let bin = PathBuf::from(bin);
    mkdir_parents(&bin)?;
    Ok(Binary::File {
        in_val: bin.to_string_lossy().into_owned(),
        path: bin,
        mirror_root: Some(rroot),
    })
}

/// The binary at `dir/<base>@` next to the header `path`, with `in=` the
/// same relative path. `dir` may climb with `..`, but an absolute one is
/// refused: that is what an absolute datapath is for. The directories
/// made for it are the only ones a discarded output removes again.
fn relative_binary(path: &Path, dir: &Path, base: &str) -> Result<Binary> {
    if dir.has_root() || dir.components().any(|c| matches!(c, Component::Prefix(_))) {
        bail!(
            "the relative datapath '{}' is an absolute path; give it as an absolute datapath, or as a path \
             relative to the header",
            dir.display()
        );
    }
    let rel: PathBuf = dir
        .components()
        .filter(|c| !matches!(c, Component::CurDir))
        .collect();
    let in_val = rel.join(format!("{base}@"));
    let hdir = path
        .parent()
        .filter(|d| !d.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let bin = hdir.join(&in_val);
    // the deepest directory there already: everything made below it is ours
    let mut kept = bin.parent().unwrap_or(Path::new("."));
    while !kept.as_os_str().is_empty() && !kept.is_dir() {
        kept = kept.parent().unwrap_or(Path::new("."));
    }
    let kept = if kept.as_os_str().is_empty() {
        Path::new(".")
    } else {
        kept
    };
    let made_root = if kept == bin.parent().unwrap_or(kept) {
        None
    } else {
        Some(resolve(kept)?)
    };
    mkdir_parents(&bin)?;
    let bin = match &made_root {
        // the cleanup compares resolved paths, so the binary's is resolved too
        Some(_) => resolve(bin.parent().unwrap_or(Path::new(".")))?.join(format!("{base}@")),
        None => bin,
    };
    Ok(Binary::File {
        path: bin,
        in_val: in_val.to_string_lossy().into_owned(),
        mirror_root: made_root,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A binding starts at some position: the definition `has_binding`
    /// computes in one pass.
    fn has_binding_by_scan(s: &[u8]) -> bool {
        (0..s.len()).any(|j| token_at(s, j) != 0)
    }

    #[test]
    fn a_header_is_read_into_its_types_once() {
        let text = b"# made\nn1=4\nd1=0.5\no1=2,5\nlabel1=\"t\"\nn2=3\nd3=7\nfoo=\"bar\"\ndata_format=\"native_double\"\nin=\"x@\"\n";
        let h = Header::read(text).unwrap();
        assert_eq!(h.ndim(), 2);
        assert_eq!(
            (
                h.axes[0].n,
                h.axes[0].d,
                h.axes[0].o,
                h.axes[0].label.as_deref()
            ),
            (4, 0.5, 0.0, Some("t"))
        );
        assert_eq!((h.axes[1].n, h.axes[1].d), (3, 1.0));
        assert_eq!(h.keys, vec![Kv::new("foo", "bar")]);
        assert_eq!(
            (h.dtype, h.data_in.as_deref(), h.history.len()),
            (Dtype::F64, Some("x@"), 1)
        );
        let notes = h.number_notes("f.rsf");
        assert!(
            notes.len() == 1 && notes[0].contains("o1=2,5") && notes[0].contains("o1=0;"),
            "{notes:?}"
        );
        for bad in [
            &b"n1=-2\n"[..],
            b"n1=x\n",
            b"n1=4\nesize=8\n",
            b"n1=2147483647\nn2=2147483647\nn3=2147483647\n",
        ] {
            assert!(
                Header::read(bad).is_err(),
                "{}",
                String::from_utf8_lossy(bad)
            );
        }
    }

    #[test]
    fn one_pass_binding_search_agrees_with_the_scan() {
        // every short line over an alphabet with each class in it, and
        // pseudo-random longer ones
        let alpha = b"a_1 \t=x#.";
        let mut lines: Vec<Vec<u8>> = vec![vec![]];
        for _ in 0..5 {
            lines = lines
                .iter()
                .flat_map(|l| alpha.iter().map(move |&c| [l.clone(), vec![c]].concat()))
                .collect();
            for l in &lines {
                assert_eq!(
                    has_binding(l),
                    has_binding_by_scan(l),
                    "{:?}",
                    String::from_utf8_lossy(l)
                );
            }
        }
        let mut x = 0x2545_f491u32;
        for _ in 0..20000 {
            let n = (x % 40) as usize;
            let l: Vec<u8> = (0..n)
                .map(|_| {
                    x ^= x << 13;
                    x ^= x >> 17;
                    x ^= x << 5;
                    alpha[(x % alpha.len() as u32) as usize]
                })
                .collect();
            assert_eq!(
                has_binding(&l),
                has_binding_by_scan(&l),
                "{:?}",
                String::from_utf8_lossy(&l)
            );
        }
    }

    #[test]
    fn a_long_line_is_linear() {
        // 1 MiB of key characters with no '=': the scan took minutes
        let line = vec![b'a'; 1 << 20];
        let t = std::time::Instant::now();
        assert_eq!(line_kind(&line), LineKind::Prose);
        assert!(t.elapsed().as_secs_f64() < 1.0, "{:?}", t.elapsed());
    }

    #[test]
    fn grammar() {
        let mut d = Dict::new();
        let h = parse(
            &mut d,
            b"# spike 0.1.0 n1:3\nsfspike n1=9 out=x\n\tn1=3 d1=0.5\nlabel1=\"Time \\\"s\\\"\" o1 = 2\nn1=4\nprose here\n",
        )
        .unwrap();
        assert_eq!(h.len(), 2);
        assert_eq!(d.get("n1"), Some("4"));
        assert_eq!(d.get("o1"), Some("2"));
        assert_eq!(d.get("label1"), Some("Time \"s\""));
        assert_eq!(d.iter().next().unwrap().key, "n1");
        assert!(d.quoted("label1"));
        assert_eq!(quote("a\"b\\"), "\"a\\\"b\\\\\"");
    }

    #[test]
    fn unterminated_quote_refused() {
        let mut d = Dict::new();
        assert!(parse(&mut d, b"label1=\"oops\n").is_err());
    }

    #[cfg(unix)]
    #[test]
    fn mirror_unix() {
        let home = Path::new("/home/me");
        assert_eq!(
            mirror_rel(Path::new("/home/me/proj/a"), Some(home)),
            Path::new("myhome/proj/a")
        );
        assert_eq!(
            mirror_rel(Path::new("/home/me"), Some(home)),
            Path::new("myhome")
        );
        assert_eq!(
            mirror_rel(Path::new("/data/survey"), Some(home)),
            Path::new("data/survey")
        );
        assert_eq!(
            mirror_rel(Path::new("/home/meet"), Some(home)),
            Path::new("home/meet")
        );
        assert_eq!(mirror_rel(Path::new("/"), None), Path::new(""));
    }

    #[cfg(windows)]
    #[test]
    fn mirror_windows() {
        let home = Path::new(r"\\?\C:\Users\me");
        assert_eq!(
            mirror_rel(Path::new(r"\\?\C:\Users\me\proj"), Some(home)),
            Path::new(r"myhome\proj")
        );
        assert_eq!(
            mirror_rel(Path::new(r"\\?\D:\data\survey"), Some(home)),
            Path::new(r"D\data\survey")
        );
        assert_eq!(
            mirror_rel(Path::new(r"d:\data"), None),
            Path::new(r"D\data")
        );
        assert_eq!(
            mirror_rel(Path::new(r"\\?\UNC\srv\share\x"), None),
            Path::new(r"unc\srv\share\x")
        );
        assert_eq!(
            mirror_rel(Path::new(r"\\srv\share\x"), None),
            Path::new(r"unc\srv\share\x")
        );
        for d in [r"\\?\D:\data", r"\\?\UNC\srv\share\x"] {
            assert!(mirror_rel(Path::new(d), None).is_relative());
        }
    }

    #[test]
    fn shortest_tokens() {
        assert_eq!(token::double(1.0), "1");
        assert_eq!(token::double(0.5), "0.5");
        assert_eq!(token::double(0.004), "0.004");
        assert_eq!(token::double(1e-5), "0.00001");
        assert_eq!(token::double(1234567.0), "1234567");
        assert_eq!(token::double(-0.0), "-0");
        assert_eq!(token::double(0.1 + 0.2), "0.30000000000000004");
    }

    #[test]
    fn an_integer_past_int64_is_written_bare_as_typed_and_text_quoted() {
        let mut h = Header::default();
        let mut m = Meta::of_shape(&[2]);
        // as gb put types them (#601), then text a caller set
        for (k, v) in [
            ("x", "12345678901234567891"),
            ("y", "-99999999999999999999"),
        ] {
            m.keys.push(Kv {
                key: k.into(),
                val: crate::meta::typed(v),
            });
        }
        for (k, v) in [
            ("t", "12345"),
            ("u", " 12345678901234567891"),
            ("w", "field"),
            ("s", "12345678901234567891"),
        ] {
            m.keys.push(Kv::new(k, v));
        }
        h.set_meta(&m).unwrap();
        let text = String::from_utf8(h.compose(None)).unwrap();
        for line in [
            "x=12345678901234567891",
            "y=-99999999999999999999",
            "t=\"12345\"",
            "u=\" 12345678901234567891\"",
            "w=\"field\"",
            "s=\"12345678901234567891\"",
        ] {
            assert!(text.lines().any(|l| l.trim() == line), "{line} in {text}");
        }
        let back = Header::read(text.as_bytes()).unwrap().meta();
        assert_eq!(
            back.get("x"),
            Some(&Value::Bare("12345678901234567891".into()))
        );
        assert_eq!(
            back.get("s"),
            Some(&Value::Str("12345678901234567891".into()))
        );
    }

    /// Whether two values are one: the same case, and for a float the
    /// same bits, so the sign of a zero counts (and 2.0 is never 2, since
    /// the cases differ).
    fn identical(a: &Value, b: &Value) -> bool {
        match (a, b) {
            (Value::Float(x), Value::Float(y)) => x.to_bits() == y.to_bits(),
            _ => a == b,
        }
    }

    /// The header line `k=...` a writer gives a header read from `text`.
    fn rewritten(text: &str) -> (Option<Value>, Option<String>) {
        let m = Header::read(text.as_bytes()).unwrap().meta();
        let mut h = Header::default();
        h.set_meta(&m).unwrap();
        let out = String::from_utf8(h.compose(None)).unwrap();
        (
            m.get("k").cloned(),
            out.lines()
                .find(|l| l.starts_with("k="))
                .map(str::to_string),
        )
    }

    #[test]
    fn every_token_of_a_free_key_goes_through_a_tool_as_it_came() {
        let bare = |s: &str| Value::Bare(s.into());
        let text = |s: &str| Value::Str(s.into());
        // the token as the header holds it, the value it reads as, and the
        // token written, which then reads as that value again
        let table: Vec<(&str, Value, &str)> = vec![
            ("42", Value::Int(42), "42"),
            ("-5", Value::Int(-5), "-5"),
            ("+5", bare("+5"), "+5"),
            ("007", bare("007"), "007"),
            ("-007", bare("-007"), "-007"),
            ("0", Value::Int(0), "0"),
            ("-0", bare("-0"), "-0"),
            ("0.5", Value::Float(0.5), "0.5"),
            ("0.004", Value::Float(0.004), "0.004"),
            ("0.50", bare("0.50"), "0.50"),
            (".5", bare(".5"), ".5"),
            ("5.", bare("5."), "5."),
            ("2.0", Value::Float(2.0), "2.0"),
            ("0.0", Value::Float(0.0), "0.0"),
            ("-0.0", Value::Float(-0.0), "-0.0"),
            ("1e5", bare("1e5"), "1e5"),
            ("1E5", bare("1E5"), "1E5"),
            ("1e-5", bare("1e-5"), "1e-5"),
            ("1e20", bare("1e20"), "1e20"),
            ("1e999", bare("1e999"), "1e999"),
            ("-1e999", bare("-1e999"), "-1e999"),
            ("inf", bare("inf"), "inf"),
            ("-inf", bare("-inf"), "-inf"),
            ("Inf", bare("Inf"), "Inf"),
            ("infinity", bare("infinity"), "infinity"),
            ("nan", bare("nan"), "nan"),
            ("NaN", bare("NaN"), "NaN"),
            ("NAN", bare("NAN"), "NAN"),
            ("-nan", bare("-nan"), "-nan"),
            ("0x10", bare("0x10"), "0x10"),
            ("1_000", bare("1_000"), "1_000"),
            ("1,5", bare("1,5"), "1,5"),
            (
                "12345678901234567891",
                bare("12345678901234567891"),
                "12345678901234567891",
            ),
            (
                "-12345678901234567891",
                bare("-12345678901234567891"),
                "-12345678901234567891",
            ),
            (
                "9223372036854775807",
                Value::Int(i64::MAX),
                "9223372036854775807",
            ),
            (
                "9223372036854775808",
                bare("9223372036854775808"),
                "9223372036854775808",
            ),
            (
                "-9223372036854775808",
                Value::Int(i64::MIN),
                "-9223372036854775808",
            ),
            ("1.10", bare("1.10"), "1.10"),
            ("1e3", bare("1e3"), "1e3"),
            ("y", bare("y"), "y"),
            ("n", bare("n"), "n"),
            ("true", bare("true"), "true"),
            ("native_float", bare("native_float"), "native_float"),
            ("a\"b", bare("a\"b"), "a\"b"),
            // a bare value ends at a blank
            ("7 ", Value::Int(7), "7"),
            ("\"7 \"", text("7 "), "\"7 \""),
            ("\"42\"", text("42"), "\"42\""),
            ("\"y\"", text("y"), "\"y\""),
            // a decimal epoch, a date, a version and a hex-like id are no numbers to respell
            (
                "1362117600.123456789",
                bare("1362117600.123456789"),
                "1362117600.123456789",
            ),
            ("2013.10", bare("2013.10"), "2013.10"),
            ("1234e56", bare("1234e56"), "1234e56"),
            // C's token for the double 1e20, and the writer's own
            (
                "100000000000000000000",
                bare("100000000000000000000"),
                "100000000000000000000",
            ),
            (
                "100000000000000000000.0",
                Value::Float(1e20),
                "100000000000000000000.0",
            ),
            // 2^62 to its last digit is not the writer's spelling of that double
            (
                "4611686018427387904.0",
                bare("4611686018427387904.0"),
                "4611686018427387904.0",
            ),
            (
                "4611686018427388000.0",
                Value::Float((1u64 << 62) as f64),
                "4611686018427388000.0",
            ),
        ];
        for (tok, want, out) in &table {
            let mut line = format!("k={tok}");
            for pass in 1..=2 {
                let (got, written) = rewritten(&format!("n1=2\n{line}\n"));
                let got = got.unwrap_or_else(|| panic!("{tok}: no key after read {pass}"));
                assert!(
                    identical(&got, want),
                    "{tok}: read {pass} gave {got:?}, not {want:?}"
                );
                assert_eq!(
                    written.as_deref(),
                    Some(format!("k={out}").as_str()),
                    "{tok}: write {pass}"
                );
                line = written.unwrap();
            }
        }
        // a key with no value binds nothing, so there is no key to write
        assert_eq!(rewritten("n1=2\nk=\n"), (None, None));
    }

    #[test]
    fn a_float_set_in_memory_is_positional_and_reads_back_as_the_same_float() {
        for (f, tok) in [
            (2.0, "2.0"),
            (-0.0, "-0.0"),
            (0.0, "0.0"),
            (1e5, "100000.0"),
            (1e20, "100000000000000000000.0"),
            ((1u64 << 62) as f64, "4611686018427388000.0"),
            (0.5, "0.5"),
            (1e-5, "0.00001"),
            (0.1 + 0.2, "0.30000000000000004"),
            (1362117600.1234567, "1362117600.1234567"),
        ] {
            let mut m = Meta::of_shape(&[2]);
            m.set("k", f).unwrap();
            assert_eq!(m.get("k").map(Value::to_string).as_deref(), Some(tok));
            let mut h = Header::default();
            h.set_meta(&m).unwrap();
            let out = String::from_utf8(h.compose(None)).unwrap();
            assert!(
                out.lines().any(|l| l == format!("k={tok}")),
                "k={tok} in {out}"
            );
            let back = Header::read(out.as_bytes()).unwrap().meta();
            assert!(
                identical(back.get("k").unwrap(), &Value::Float(f)),
                "{tok} read back as {:?}",
                back.get("k")
            );
        }
        // one that is no number is written as its word, and read back it
        // is that word, which still gives its number
        for (f, word) in [
            (f64::INFINITY, "inf"),
            (f64::NEG_INFINITY, "-inf"),
            (f64::NAN, "nan"),
        ] {
            let mut m = Meta::of_shape(&[2]);
            m.set("k", f).unwrap();
            let mut h = Header::default();
            h.set_meta(&m).unwrap();
            let out = String::from_utf8(h.compose(None)).unwrap();
            assert!(
                out.lines().any(|l| l == format!("k={word}")),
                "k={word} in {out}"
            );
            let back = Header::read(out.as_bytes()).unwrap().meta();
            assert_eq!(back.get("k"), Some(&Value::Bare(word.into())));
            assert_eq!(
                back.get("k").and_then(Value::as_f64).map(f64::to_bits),
                Some(f.to_bits())
            );
        }
    }

    #[test]
    fn a_bare_value_that_is_no_bare_token_is_written_quoted() {
        // a reader makes a Bare of a whole bare token, and gb put of an
        // integer or a decimal number as typed, so none of these comes
        // from either
        for v in ["a b", "", "\"x", "'x", "a\tb", "a\x0bb"] {
            let mut m = Meta::of_shape(&[2]);
            m.keys.push(Kv {
                key: "k".into(),
                val: Value::Bare(v.into()),
            });
            let mut h = Header::default();
            h.set_meta(&m).unwrap();
            let back = Header::read(&h.compose(None)).unwrap().meta();
            assert_eq!(back.get("k"), Some(&Value::Str(v.into())), "{v:?}");
        }
        let mut m = Meta::of_shape(&[2]);
        m.keys.push(Kv {
            key: "k".into(),
            val: Value::Bare("a\nb".into()),
        });
        assert!(Header::default().set_meta(&m).is_err());
    }

    #[test]
    fn the_free_keys_of_header_text_are_typed_as_a_reader_types_them() {
        let text = "n1=2 d1=0.004\nz=42\nnum=\"42\"\nflag=y\nx=2.0\nid=007\nd3=5\n";
        let keys = free_keys(text.as_bytes()).unwrap();
        assert_eq!(keys, Header::read(text.as_bytes()).unwrap().keys);
        let want = [
            Kv::new("z", 42i64),
            Kv::new("num", "42"),
            Kv {
                key: "flag".into(),
                val: Value::Bare("y".into()),
            },
            Kv::new("x", 2.0),
            Kv {
                key: "id".into(),
                val: Value::Bare("007".into()),
            },
        ];
        assert_eq!(keys, want);
        // the shape is not looked at, and a quote that never closes is
        // refused as a reader refuses it
        assert_eq!(free_keys(b"n1=x z=42").unwrap(), [Kv::new("z", 42i64)]);
        assert!(free_keys(b"k=\"never closed").is_err());
    }

    #[test]
    fn every_token_reads_back_exactly() {
        let mut x: u64 = 0x9e3779b97f4a7c15;
        for _ in 0..200_000 {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            let d = f64::from_bits(x);
            if d.is_finite() {
                let t = token::double(d);
                assert!(!t.contains(['e', 'E']), "{t} is in exponent form");
                assert_eq!(parse_double(&t).map(f64::to_bits), Some(d.to_bits()), "{t}");
                // a free key's token too, and it reads back as a float
                let t = token::key_double(d);
                assert!(!t.contains(['e', 'E']), "{t} is in exponent form");
                assert!(
                    matches!(bare(&t), Value::Float(f) if f.to_bits() == d.to_bits()),
                    "{t}"
                );
            }
        }
        assert_eq!(
            (token::double(f64::NAN), token::double(f64::NEG_INFINITY)),
            ("nan".into(), "-inf".into())
        );
    }

    /// Read every sample of `hdr` (then `bin`, packed after it) as floats.
    fn floats_of(tag: &str, hdr: &str, bin: &[u8]) -> (Vec<f32>, bool) {
        let dir = std::env::temp_dir().join(format!("gb-rsf-{tag}-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("x.rsf");
        let mut raw = hdr.as_bytes().to_vec();
        raw.extend_from_slice(SEP);
        raw.extend_from_slice(bin);
        fs::write(&path, raw).unwrap();
        let mut inp = RsfIn::open(Some(&path)).unwrap();
        assert_eq!(inp.header.dtype, Dtype::F32);
        let mut v = vec![0.0f32; inp.header.size().unwrap() as usize];
        inp.read_exact(bytemuck::cast_slice_mut(&mut v)).unwrap();
        let mapped = inp.mapped().is_some();
        fs::remove_dir_all(&dir).unwrap();
        (v, mapped)
    }

    #[test]
    fn a_rewound_file_reads_what_it_read_before_after_its_name_is_reused() {
        let dir = std::env::temp_dir().join(format!("gb-rsf-rewind-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let file = |name: &str, v: [f32; 3]| {
            let mut raw = b"n1=3 data_format=\"native_float\" in=\"stdin\"\n".to_vec();
            raw.extend_from_slice(SEP);
            raw.extend_from_slice(bytemuck::cast_slice(&v));
            fs::write(dir.join(name), raw).unwrap();
        };
        file("x.rsf", [1.0, 2.0, 3.0]);
        let mut inp = RsfIn::open(Some(&dir.join("x.rsf"))).unwrap();
        let mut first = [0.0f32; 3];
        inp.read_exact(bytemuck::cast_slice_mut(&mut first))
            .unwrap();
        // another file moved onto the name between the two reads (windows
        // refuses to replace a file that is mapped, so it cannot happen there)
        if cfg!(unix) {
            file("y.rsf", [7.0, 8.0, 9.0]);
            fs::rename(dir.join("y.rsf"), dir.join("x.rsf")).unwrap();
        }
        assert!(inp.rewind());
        let mut again = [0.0f32; 3];
        inp.read_exact(bytemuck::cast_slice_mut(&mut again))
            .unwrap();
        assert_eq!((first, again), ([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]));
        // a text binary is parsed whole, and goes back the same way
        let text = dir.join("t.rsf");
        fs::write(
            &text,
            [
                &b"n1=2 data_format=\"ascii_float\" in=\"stdin\"\n"[..],
                SEP,
                &b"4 5"[..],
            ]
            .concat(),
        )
        .unwrap();
        let mut inp = RsfIn::open(Some(&text)).unwrap();
        let mut v = [0.0f32; 2];
        inp.read_exact(bytemuck::cast_slice_mut(&mut v)).unwrap();
        assert!(inp.rewind());
        inp.read_exact(bytemuck::cast_slice_mut(&mut v)).unwrap();
        assert_eq!(v, [4.0, 5.0]);
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn xdr_and_ascii_read_as_native_floats() {
        let want = [1.0f32, -2.5, 3.25, 1e-3];
        let xdr: Vec<u8> = want.iter().flat_map(|x| x.to_be_bytes()).collect();
        let (got, mapped) = floats_of(
            "xdr",
            "n1=2 n2=2 data_format=\"xdr_float\" in=\"stdin\"\n",
            &xdr,
        );
        assert_eq!((got.as_slice(), mapped), (&want[..], false));
        let text = b" 1 -2.5\n3.25, 1e-3\n";
        let (got, mapped) = floats_of(
            "ascii",
            "n1=4 data_format=\"ascii_float\" in=\"stdin\"\n",
            text,
        );
        assert_eq!((got.as_slice(), mapped), (&want[..], true));
        assert!(parse_ascii(b"1 2 x", 3).is_err_and(|e| e.to_string().contains("'x'")));
        assert!(parse_ascii(b"1 2", 3).is_err());
        assert!(parse_ascii(b"1 2 3 4", 3).is_err());
    }

    #[test]
    fn xdr_and_ascii_write_and_read_back() {
        use crate::io::Sink;
        let want: Vec<f32> = vec![
            1.0,
            -2.5,
            0.1,
            1e-30,
            3e38,
            f32::INFINITY,
            -0.0,
            7.0,
            8.0,
            f32::MIN_POSITIVE,
        ];
        let m = Meta {
            axes: vec![crate::Axis::new(want.len(), 1.0, 0.0)],
            ..Default::default()
        };
        let dir = std::env::temp_dir().join(format!("gb-rsf-forms-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        for (form, name) in [
            (Encoding::Xdr, "xdr_float"),
            (Encoding::Ascii, "ascii_float"),
        ] {
            let path = dir.join(format!("{name}.rsf"));
            let mut out = RsfOut::create_guarded(Some(&path), Layout::Packed, form, &[]).unwrap();
            out.start(&m, Dtype::F32).unwrap();
            // in two writes, the second starting part way along an ascii line
            out.write(bytemuck::cast_slice(&want[..3])).unwrap();
            out.write(bytemuck::cast_slice(&want[3..])).unwrap();
            out.finish().unwrap();
            let raw = fs::read(&path).unwrap();
            let at = raw.windows(SEP.len()).position(|w| w == SEP).unwrap();
            assert!(
                String::from_utf8_lossy(&raw[..at]).contains(&format!("data_format=\"{name}\""))
            );
            if form == Encoding::Ascii {
                let text = String::from_utf8(raw[at + SEP.len()..].to_vec()).unwrap();
                assert_eq!(text, "1 -2.5 0.1 1e-30 3e38 inf -0 7 \n8 1.1754944e-38 \n");
            }
            let mut inp = RsfIn::open(Some(&path)).unwrap();
            let mut got = vec![0.0f32; want.len()];
            inp.read_exact(bytemuck::cast_slice_mut(&mut got)).unwrap();
            assert_eq!(
                bytemuck::cast_slice::<f32, u32>(&got),
                bytemuck::cast_slice::<f32, u32>(&want),
                "{name}"
            );
        }
        let mut out = RsfOut::create_guarded(
            Some(&dir.join("int.rsf")),
            Layout::Packed,
            Encoding::Xdr,
            &[],
        )
        .unwrap();
        assert!(
            out.start(&m, Dtype::I32)
                .is_err_and(|e| e.to_string().contains("float samples only, not int32"))
        );
        drop(out);
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_cube_rsf_cannot_describe_is_refused_before_anything_is_made() {
        let f = Dtype::F32;
        assert!(check_writable(&Meta::of_shape(&[2; 9]), f).is_ok());
        assert!(check_writable(&Meta::of_shape(&[2; 10]), f).is_err());
        assert!(check_writable(&Meta::of_shape(&[1 << 31]), f).is_err());
        for d in Dtype::ALL {
            let named = DATA_FORMATS.iter().any(|(_, t, _)| *t == d);
            assert_eq!(
                check_writable(&Meta::of_shape(&[4]), d).is_ok(),
                named,
                "{d}"
            );
        }
        assert!(
            check_writable(&Meta::of_shape(&[4]), Dtype::I64)
                .is_err_and(|e| e.to_string().contains("int64"))
        );
        let mut keyed = Meta::of_shape(&[4]);
        keyed.set("d1", 0.5).unwrap();
        assert!(
            check_writable(&keyed, f).is_err_and(|e| e.to_string().contains("can't be a free key"))
        );
        let mut long = Meta::of_shape(&[4]);
        long.set(&"k".repeat(KEY_MAX), 1).unwrap();
        assert!(check_writable(&long, f).is_err_and(|e| e.to_string().contains("as prose")));
        let mut sep = Meta::of_shape(&[4]);
        sep.set("note", "a\x0c\x0c\x04b").unwrap();
        assert!(check_writable(&sep, f).is_err_and(|e| e.to_string().contains("binary separator")));
        let mut label = Meta::of_shape(&[4]);
        label.axes[0].label = Some("a\x0c\x0c\x04b".into());
        assert!(
            check_writable(&label, f)
                .is_err_and(|e| e.to_string().contains("label or unit of axis 1"))
        );
        let dir = std::env::temp_dir().join(format!("gb-rsf-ten-{}", std::process::id()));
        let path = dir.join("ten.rsf");
        let ten = Meta::of_shape(&[2; 10]);
        let made = crate::io::Writer::create(Some(&path), &ten, f, Layout::Packed, &[]);
        assert!(made.is_err_and(|e| e.to_string().contains("at most 9 axes")));
        assert!(!path.exists());
    }

    #[test]
    fn set_meta_refuses_a_free_key_named_like_an_axis_key() {
        for key in [
            "n2",
            "d1",
            "o3",
            "label1",
            "unit9",
            "esize",
            "data_format",
            "in",
        ] {
            let mut m = Meta::of_shape(&[4, 3]);
            m.keys.push(Kv::new(key, "1"));
            let e = Header::default().set_meta(&m).unwrap_err().to_string();
            assert!(e.contains(&format!("'{key}'")), "{key}: {e}");
        }
        let mut m = Meta::of_shape(&[4, 3]);
        m.keys.push(Kv::new("n10", "1"));
        Header::default()
            .set_meta(&m)
            .expect("n10 names no axis RSF has");
    }

    #[test]
    fn a_free_key_is_one_key_token() {
        for key in ["survey name", "a\nesize=8", "1st", "", "k=v", "na\u{ef}ve"] {
            let mut m = Meta::of_shape(&[4]);
            m.keys.push(Kv::new(key, "1"));
            let e = check_writable(&m, Dtype::F32).unwrap_err().to_string();
            assert!(
                e.contains("letters, digits and underscores"),
                "{key:?}: {e}"
            );
        }
        let mut m = Meta::of_shape(&[4]);
        m.keys.push(Kv::new("_survey_2", "1"));
        check_writable(&m, Dtype::F32).expect("a key token");
    }

    #[test]
    fn every_history_line_reads_back_as_history() {
        let lines = [
            "# made by gb",
            "resampled to 4 ms",
            "scale=2 applied",
            "",
            "then nmo with v=1500",
        ];
        let mut h = Header::default();
        let mut m = Meta::of_shape(&[4]);
        m.history = lines.iter().map(|s| s.to_string()).collect();
        h.set_meta(&m).unwrap();
        let back = Header::read(&h.compose(None)).unwrap();
        assert_eq!(
            back.history,
            [
                "# made by gb",
                "# resampled to 4 ms",
                "# scale=2 applied",
                "# ",
                "then nmo with v=1500"
            ]
        );
        assert!(back.keys.is_empty(), "{:?}", back.keys);
    }

    #[test]
    fn a_binary_short_of_the_header_is_refused_and_removed() {
        let dir = std::env::temp_dir().join(format!("gb-rsf-short-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("short.rsf");
        let mut out = RsfOut::create(Some(&path), Layout::Packed).unwrap();
        out.header.set_meta(&Meta::of_shape(&[4])).unwrap();
        out.write(&[0u8; 12]).unwrap();
        let e = out.finish().unwrap_err().to_string();
        assert!(e.contains("12 bytes where the header gives 16"), "{e}");
        assert!(!path.exists());
        let mut out = RsfOut::create(Some(&path), Layout::Packed).unwrap();
        out.header.set_meta(&Meta::of_shape(&[4])).unwrap();
        out.write(&[0u8; 16]).unwrap();
        out.finish().unwrap();
        assert!(path.exists());
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn headers_compare_without_the_notes_of_how_they_were_read() {
        let mut a = Header::default();
        a.set_meta(&Meta::of_shape(&[4])).unwrap();
        let mut b = a.clone();
        b.not_numbers.push(("d1".into(), "x".into()));
        assert_eq!(a, b);
        b.axes[0].n = 5;
        assert_ne!(a, b);
    }
}
