// the header text grammar: key=value lines, history lines, quoting, and the
// ordered dictionary they bind into.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/hdr.c and src/libgb/dict.c; implements
// docs/specs/rsf-v1.md.

use std::collections::HashMap;

use crate::meta::Kv;
use crate::{bail, Result};

/// The bytes that separate header text from a binary in the same stream.
pub const SEP: &[u8] = b"\x0c\x0c\x04";
/// The longest header a reader accepts.
pub const HDR_MAX: usize = 1 << 20;
/// A key this long or longer is prose, not a key (rsf-v1).
const KEY_MAX: usize = 256;

/// The bindings of a header: iteration is in first-assignment order,
/// while each value follows last-assignment-wins.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Dict {
    items: Vec<Kv>,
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
                self.items.push(Kv { key: key.into(), val: val.into(), quoted });
            }
        }
    }

    pub fn get(&self, key: &str) -> Option<&str> {
        self.index.get(key).map(|&i| self.items[i].val.as_str())
    }

    pub fn quoted(&self, key: &str) -> bool {
        self.index.get(key).map(|&i| self.items[i].quoted).unwrap_or(false)
    }

    pub fn remove(&mut self, key: &str) -> bool {
        let Some(i) = self.index.remove(key) else { return false };
        self.items.remove(i);
        for v in self.index.values_mut() {
            if *v > i {
                *v -= 1;
            }
        }
        true
    }

    pub fn iter(&self) -> impl Iterator<Item = &Kv> {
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

#[cfg(test)]
mod tests {
    use super::*;

    /// A binding starts at some position: the definition `has_binding`
    /// computes in one pass.
    fn has_binding_by_scan(s: &[u8]) -> bool {
        (0..s.len()).any(|j| token_at(s, j) != 0)
    }

    #[test]
    fn one_pass_binding_search_agrees_with_the_scan() {
        // every short line over an alphabet with each class in it, and
        // pseudo-random longer ones
        let alpha = b"a_1 \t=x#.";
        let mut lines: Vec<Vec<u8>> = vec![vec![]];
        for _ in 0..5 {
            lines = lines.iter().flat_map(|l| alpha.iter().map(move |&c| [l.clone(), vec![c]].concat())).collect();
            for l in &lines {
                assert_eq!(has_binding(l), has_binding_by_scan(l), "{:?}", String::from_utf8_lossy(l));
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
            assert_eq!(has_binding(&l), has_binding_by_scan(&l), "{:?}", String::from_utf8_lossy(&l));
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
}
