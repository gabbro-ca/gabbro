// in: the report of a header, its shape, format and size, as text or json.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/in/main.c.

use crate::io::rsf::quote;
use crate::meta::parse_double;
use crate::token;

/// The columns the fields of an axis line start at, laid out to line up
/// with the reference tool's report.
const COL_D: usize = 19;
const COL_O: usize = 34;
const COL_LABEL: usize = 48;

/// One axis as its header states it: the count, and the tokens of d, o,
/// label and unit as written (None where the header has none).
#[derive(Debug, Clone, PartialEq, Default)]
pub struct AxisTokens {
    pub n: usize,
    pub d: Option<String>,
    pub o: Option<String>,
    pub label: Option<String>,
    pub unit: Option<String>,
}

/// What a header says, as `gb in` reports it.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Report {
    /// The file's name, as given.
    pub name: String,
    /// The `in=` of the header, if any.
    pub in_val: Option<String>,
    /// The RSF data_format (None for a store or a stream, which have
    /// none), and the type and form.
    pub data_format: Option<String>,
    pub kind: String,
    pub form: String,
    /// Bytes an element takes; 0 for a text binary, which has no width.
    pub esize: usize,
    pub elements: i64,
    /// The binary's byte count, when it has a width and fits int64.
    pub bytes: Option<i64>,
    pub axes: Vec<AxisTokens>,
    /// The free keys in the order first bound, each at its last binding.
    pub keys: Vec<(String, String)>,
    pub history: Vec<String>,
}

/// An axis value as the header holds it, laid out positionally: ? for
/// none and for an infinity, and a token that is not a number as it is.
fn axis_num(tok: Option<&str>) -> String {
    match tok {
        None => "?".into(),
        Some(t) => match parse_double(t) {
            Some(v) if v.is_infinite() => "?".into(),
            Some(v) => token::double(v),
            None => t.into(),
        },
    }
}

/// Spaces from the end of the line `s` out to column `to`, or one when
/// it is there already, so a long value never runs into the next.
fn pad_to(s: &mut String, to: usize) {
    let n = if s.len() >= to { 1 } else { to - s.len() };
    s.extend(std::iter::repeat_n(' ', n));
}

/// A string as json: quotes, backslashes and control characters escaped.
pub fn json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

/// Whether a token is a json number as it stands.
fn is_json_number(s: &str) -> bool {
    let b = s.as_bytes();
    let mut i = usize::from(b.first() == Some(&b'-'));
    let digits = |i: &mut usize| {
        let at = *i;
        while b.get(*i).is_some_and(u8::is_ascii_digit) {
            *i += 1;
        }
        *i > at
    };
    match b.get(i) {
        Some(b'0') => i += 1,
        Some(b'1'..=b'9') => {
            digits(&mut i);
        }
        _ => return false,
    }
    if b.get(i) == Some(&b'.') {
        i += 1;
        if !digits(&mut i) {
            return false;
        }
    }
    if matches!(b.get(i), Some(b'e' | b'E')) {
        i += 1;
        if matches!(b.get(i), Some(b'+' | b'-')) {
            i += 1;
        }
        if !digits(&mut i) {
            return false;
        }
    }
    i == b.len()
}

/// A header token as a json value: the number as stored, a negative zero
/// written -0.0 so a reader keeps its sign, and anything that is not a
/// json number as a string.
fn json_num(tok: &str) -> String {
    if !is_json_number(tok) {
        json_str(tok)
    } else if tok.len() > 1 && tok.starts_with('-') && tok[1..].bytes().all(|c| c == b'0') {
        "-0.0".into()
    } else {
        tok.into()
    }
}

impl Report {
    /// The text report: the file, its in= and format, an axis a line in
    /// fixed columns, the free keys (a number bare, anything else
    /// quoted), and the element and byte counts.
    pub fn text(&self) -> String {
        let mut s = format!("{}:\n", self.name);
        if let Some(v) = &self.in_val {
            s.push_str(&format!("    in={}\n", quote(v)));
        }
        s.push_str(&format!(
            "    esize={} type={} form={} \n",
            self.esize, self.kind, self.form
        ));
        for (i, ax) in self.axes.iter().enumerate().map(|(i, a)| (i + 1, a)) {
            let mut line = format!("    n{i}={}", ax.n);
            pad_to(&mut line, COL_D);
            line.push_str(&format!("d{i}={}", axis_num(ax.d.as_deref())));
            pad_to(&mut line, COL_O);
            line.push_str(&format!("o{i}={}", axis_num(ax.o.as_deref())));
            pad_to(&mut line, COL_LABEL);
            if let Some(l) = &ax.label {
                line.push_str(&format!("label{i}={} ", quote(l)));
            }
            if let Some(u) = &ax.unit {
                line.push_str(&format!("unit{i}={} ", quote(u)));
            }
            s.push_str(&line);
            s.push('\n');
        }
        for (k, v) in &self.keys {
            if parse_double(v).is_some() {
                s.push_str(&format!("    {k}={v}\n"));
            } else {
                s.push_str(&format!("    {k}={}\n", quote(v)));
            }
        }
        match self.bytes {
            Some(b) => s.push_str(&format!("\t{} elements {b} bytes\n", self.elements)),
            None => s.push_str(&format!("\t{} elements\n", self.elements)),
        }
        s
    }

    /// The json report, `schema` naming it: the tokens of the axes as
    /// stored, the free keys under "keys" and the history lines under
    /// "history".
    pub fn json(&self, schema: &str) -> String {
        let mut s = format!(
            "{{\"schema\":\"{schema}\",\"file\":{}",
            json_str(&self.name)
        );
        s.push_str(&format!(
            ",\"in\":{}",
            self.in_val.as_deref().map_or("null".into(), json_str)
        ));
        s.push_str(&format!(
            ",\"data_format\":{},\"type\":\"{}\",\"form\":\"{}\",\"esize\":{},\"ndim\":{},\"elements\":{}",
            self.data_format.as_deref().map_or("null".into(), json_str),
            self.kind,
            self.form,
            self.esize,
            self.axes.len(),
            self.elements
        ));
        if let Some(b) = self.bytes {
            s.push_str(&format!(",\"bytes\":{b}"));
        }
        let axes: Vec<String> = self
            .axes
            .iter()
            .map(|ax| {
                let mut a = format!("{{\"n\":{}", ax.n);
                if let Some(d) = &ax.d {
                    a.push_str(&format!(",\"d\":{}", json_num(d)));
                }
                if let Some(o) = &ax.o {
                    a.push_str(&format!(",\"o\":{}", json_num(o)));
                }
                if let Some(l) = &ax.label {
                    a.push_str(&format!(",\"label\":{}", json_str(l)));
                }
                if let Some(u) = &ax.unit {
                    a.push_str(&format!(",\"unit\":{}", json_str(u)));
                }
                a.push('}');
                a
            })
            .collect();
        let keys: Vec<String> = self
            .keys
            .iter()
            .map(|(k, v)| format!("{}:{}", json_str(k), json_str(v)))
            .collect();
        let history: Vec<String> = self.history.iter().map(|h| json_str(h)).collect();
        s.push_str(&format!(
            ",\"axes\":[{}],\"keys\":{{{}}},\"history\":[{}]}}\n",
            axes.join(","),
            keys.join(","),
            history.join(",")
        ));
        s
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn one() -> Report {
        Report {
            name: "a.rsf".into(),
            in_val: Some("stdin".into()),
            data_format: Some("native_float".into()),
            kind: "float".into(),
            form: "native".into(),
            esize: 4,
            elements: 3,
            bytes: Some(12),
            axes: vec![AxisTokens {
                n: 3,
                d: Some("4e-3".into()),
                o: Some("-0".into()),
                label: Some("Time".into()),
                unit: Some("s".into()),
            }],
            keys: vec![("shot".into(), "7".into()), ("note".into(), "field".into())],
            history: vec!["# spike".into()],
        }
    }

    #[test]
    fn the_text_lines_up_in_columns() {
        let t = one().text();
        // the fields of an axis start at columns 19, 34 and 48
        let axis = format!(
            "{:<19}{:<15}{:<14}label1=\"Time\" unit1=\"s\" ",
            "    n1=3", "d1=0.004", "o1=-0"
        );
        assert_eq!(
            t,
            format!(
                "a.rsf:\n    in=\"stdin\"\n    esize=4 type=float form=native \n{axis}\n    shot=7\n    note=\"field\"\n\t3 \
                 elements 12 bytes\n"
            )
        );
    }

    #[test]
    fn the_json_carries_the_tokens_as_stored() {
        let j = one().json("gabbro.in/1");
        assert!(
            j.contains(
                "\"axes\":[{\"n\":3,\"d\":4e-3,\"o\":-0.0,\"label\":\"Time\",\"unit\":\"s\"}]"
            ),
            "{j}"
        );
        assert!(
            j.contains("\"keys\":{\"shot\":\"7\",\"note\":\"field\"}"),
            "{j}"
        );
        assert_eq!(json_num("abc"), "\"abc\"");
        assert_eq!(json_num("1."), "\"1.\"");
        assert_eq!(json_str("a\"b\u{1}"), "\"a\\\"b\\u0001\"");
    }
}
