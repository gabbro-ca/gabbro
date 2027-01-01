// gb combine: combine files element by element, through math.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/add/main.c, as a front end of math.

use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::io::Reader;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, Bind, MathArgs, Streamed};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// How the inputs are combined.
#[derive(clap::ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    Add,
    Mul,
    Div,
}

impl Mode {
    fn op(self) -> &'static str {
        match self {
            Mode::Add => "+",
            Mode::Mul => "*",
            Mode::Div => "/",
        }
    }
}

/// Combine files element by element
#[derive(clap::Parser)]
#[command(
    name = "combine",
    allow_negative_numbers = true,
    long_about = "Each input becomes scale*(value+add), and the results are added, multiplied or divided in order \
                  (--mode), as gb combine a.rsf b.rsf > out.rsf. Every positional is an input, and the output \
                  goes to standard output or the file --out (or -o) names; standard input is read only where a \
                  '-' names it, or when no positional names an input. --with=FILE names an input after those, as a \
                  step of gb chain or a call from python must, where the step's own input is the first. \
                  Every input must share one shape and one grid (the same origin and interval on every axis, \
                  since inputs of one shape on different grids sample different points); a difference is \
                  refused by name. combine writes a math expression and runs it (the history line records the \
                  call as combine), so math's rules hold: float, double or complex inputs, arithmetic in double \
                  (complex double) rounded once to the output, which is complex when any input is, and double \
                  when any input is. A real input joins a complex one as a real part with no imaginary one, so \
                  --add shifts the real part, --mode=mul applies a real mask or a complex filter to a spectrum of \
                  fft1 or fft3, and --mode=div divides by one. The inputs stream a block of traces at a time; \
                  nothing is held whole."
)]
pub struct Args {
    /// add, mul or div
    #[arg(long, value_enum, default_value_t = Mode::Add)]
    pub mode: Mode,
    /// factors, comma-separated, one per input; a short list repeats its last entry
    #[arg(long, value_name = "LIST", default_value = "1")]
    pub scale: String,
    /// constants added to each input before its factor, same list rules
    #[arg(long, value_name = "LIST", default_value = "0")]
    pub add: String,
    /// an input after the positional ones (or after the step's input in a chain), repeatable
    #[arg(long = "with", value_name = "FILE")]
    pub with: Vec<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// `n` numbers from a comma-separated `list`, a short one repeating its
/// last entry, as C's gbcli_list reads them, each finite (the expression
/// spells no infinity).
fn list(key: &str, list: &str, n: usize) -> Result<Vec<f64>> {
    let mut out = Vec::with_capacity(n);
    for word in list.split(',') {
        let v: f64 = word
            .trim()
            .parse()
            .map_err(|_| gabbro_core::Error::new(format!("--{key}: cannot parse '{list}'")))?;
        if !v.is_finite() {
            bail!("--{key}: '{}' is not a finite number", word.trim());
        }
        if out.len() == n {
            let s = if n == 1 { "y" } else { "ies" };
            bail!("--{key} lists more than {n} entr{s}");
        }
        out.push(v);
    }
    let last = *out.last().expect("split gives one word at least");
    out.resize(n, last);
    Ok(out)
}

/// The expression for inputs `names` combined under `mode` after each is
/// scaled and shifted. A factor of one is left out, since it changes no
/// value, but the shift is always there, as C adds it: a shift of zero
/// turns -0 into +0, which a quotient or a product keeps the sign of.
/// Every number is written so it reads back as the same double.
fn expression(mode: Mode, names: &[String], scale: &[f64], add: &[f64]) -> String {
    let terms: Vec<String> = names
        .iter()
        .zip(scale.iter().zip(add))
        .map(|(name, (&sc, &ad))| {
            if sc == 1.0 {
                format!("({name}+({ad:?}))")
            } else {
                format!("(({sc:?})*({name}+({ad:?})))")
            }
        })
        .collect();
    terms.join(mode.op())
}

/// The expression's name for input `k` (from 0): the first is the input
/// the step runs on, and the others are files bound beside it.
fn name(k: usize) -> String {
    if k == 0 {
        "input".to_string()
    } else {
        format!("input{}", k + 1)
    }
}

impl Args {
    /// The expression over `n` inputs and their names, the lists read
    /// before any file is opened.
    fn expression(&self, n: usize) -> Result<(String, Vec<String>)> {
        let names: Vec<String> = (0..n).map(name).collect();
        let scale = list("scale", &self.scale, n)?;
        let add = list("add", &self.add, n)?;
        Ok((expression(self.mode, &names, &scale, &add), names))
    }

    /// The math step of `expr` over the step's input and `others`, bound
    /// to `names` after the first, in order.
    fn math(expr: String, names: Vec<String>, others: Vec<Bind>) -> Result<Step> {
        steps::math(MathArgs {
            expr,
            bind: names.into_iter().skip(1).zip(others).collect(),
            grid: true,
        })
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "combine";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        if let Some(p) = self.with.iter().find(|p| p.as_os_str() == "-") {
            bail!(
                "as a step combine reads --with={} from a file, since standard input may be the data",
                p.display()
            );
        }
        let (expr, names) = self.expression(self.with.len() + 1)?;
        Self::math(
            expr,
            names,
            self.with.iter().cloned().map(Bind::File).collect(),
        )
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let c = &self.common;
        let output = c
            .out
            .as_ref()
            .or(c.o.as_ref())
            .filter(|p| p.as_os_str() != "-");
        // every input, None for standard input: the positionals, or the
        // standard input when there are none, then --with's
        let first = c.files.is_empty().then_some(None);
        let inputs: Vec<Option<PathBuf>> = first
            .into_iter()
            .chain(
                c.files
                    .iter()
                    .chain(&self.with)
                    .map(|p| (p.as_os_str() != "-").then(|| p.clone())),
            )
            .collect();
        if inputs.iter().filter(|p| p.is_none()).count() > 1 {
            bail!("standard input is named twice; it can be read once");
        }
        let (expr, names) = self.expression(inputs.len())?;
        let named: Vec<Option<&Path>> = inputs.iter().map(Option::as_deref).collect();
        cli::side_clash(output.map(PathBuf::as_path), &named)?;
        // the first input is the one the step runs on; the file on standard
        // input, when it is another, streams beside it as a bound one
        let first = Reader::open(inputs[0].as_deref())?;
        for note in first.notes() {
            eprintln!("combine: {note}");
        }
        let mut others = Vec::with_capacity(inputs.len() - 1);
        for p in &inputs[1..] {
            others.push(match p {
                Some(p) => Bind::File(p.clone()),
                None => {
                    let r = Reader::open(None)?;
                    for note in r.notes() {
                        eprintln!("combine: {note}");
                    }
                    let st = Streamed::new(r.meta(), r.dtype(), r.files(), Box::new(r));
                    Bind::Source(st.labeled("standard input"))
                }
            });
        }
        let step = Self::math(expr, names, others)?;
        let one = cli::Common {
            files: vec![inputs[0].clone().unwrap_or_else(|| PathBuf::from("-"))],
            out: output.cloned(),
            o: None,
            ..c.clone()
        };
        let mut p = gabbro_core::pipeline::Pipeline::new();
        p.push(Self::NAME, step, cli::stamp(Self::NAME, m, &inputs));
        cli::run_pipeline_on(Self::NAME, &one, None, p, first)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_expression_leaves_out_a_factor_of_one_and_a_shift_of_zero() {
        let names: Vec<String> = (0..3).map(name).collect();
        assert_eq!(
            expression(Mode::Add, &names, &[1.0; 3], &[0.0; 3]),
            "(input+(0.0))+(input2+(0.0))+(input3+(0.0))"
        );
        assert_eq!(
            expression(Mode::Div, &names, &[2.0, 1.0, -0.1], &[0.0, 1e-7, 3.0]),
            "((2.0)*(input+(0.0)))/(input2+(1e-7))/((-0.1)*(input3+(3.0)))"
        );
    }

    #[test]
    fn a_list_repeats_its_last_entry_and_refuses_a_long_one() {
        assert_eq!(list("scale", "2,-1", 3).unwrap(), [2.0, -1.0, -1.0]);
        assert_eq!(list("scale", "1", 2).unwrap(), [1.0, 1.0]);
        let e = list("add", "1,2,3", 2).unwrap_err();
        assert_eq!(e.message(), "--add lists more than 2 entries");
        let e = list("scale", "1,x", 2).unwrap_err();
        assert_eq!(e.message(), "--scale: cannot parse '1,x'");
        let e = list("scale", "inf", 2).unwrap_err();
        assert_eq!(e.message(), "--scale: 'inf' is not a finite number");
    }
}
