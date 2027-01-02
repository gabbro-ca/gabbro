// gb math: evaluate an expression over data, coordinates and bound files.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/math/main.c, with complex values added.

use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::io::Source;
use gabbro_core::kernels::spike::Spike;
use gabbro_core::pipeline::steps::{self, Bind, MathArgs};
use gabbro_core::pipeline::{Pipeline, Step};
use gabbro_core::{Dtype, Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Evaluate an expression over data, coordinates and bound files
#[derive(clap::Parser)]
#[command(
    name = "math",
    allow_negative_numbers = true,
    long_about = "--result=EXPR is evaluated at every sample (--expr says the same). In it, input is the \
                  input's sample, x1..x9 the coordinates of the sample on axes 1..9 (o + i*d), pi itself, and any \
                  other name a file bound by --bind=NAME=FILE, of the input's shape, whose sample is read beside \
                  the input's. A coordinate past the frame's axes, a name not bound and a binding the expression does \
                  not use are refused. Without an input, --n=AXIS=N generates the frame instead, with --d, --o, \
                  --label and --unit as spike takes them (beside an input they are not read), and the expression \
                  may not name input. \
                  The operators are + - * / and ^ (which binds tighter than a sign and to the right: -x^2 is \
                  -(x^2)), and the functions sin cos tan asin acos atan sinh cosh tanh exp log log10 sqrt abs floor \
                  ceil re im arg conj. \
                  Float, double or complex data and bound files; run dd first for anything else. Arithmetic is in \
                  double (complex double), rounded once to the output. The output is real or complex as the \
                  expression's value is, and double when the input or any bound file is double: complex when any \
                  operand the value depends on is complex, and real where a function makes it so, as abs(input) or \
                  re(input) of complex data. \
                  Complex values: a real operand joins a complex one as a real part with no imaginary one, so a \
                  real factor scales both parts and a real term shifts the real part only. A quotient is Smith's, and a \
                  quotient by zero is not a number. re, im, abs (the modulus) and arg give reals, and conj the \
                  conjugate; on a real value they give x, 0, |x|, 0 or pi, and x. exp, log, log10, sqrt, ^ and the \
                  trigonometric and hyperbolic functions take the principal branch: arg and the imaginary part of \
                  log are in [-pi, pi] (pi on the negative real axis, -pi where the imaginary part is -0), the real \
                  part of sqrt is zero or more, and z^w is exp(w log z), with z^0 one, and 0^w zero when the real \
                  part of w is positive and not a number otherwise. floor and ceil of a complex value are refused. A real expression stays \
                  real: sqrt(-1) is not a number, since no operand is complex. \
                  The input and every bound file stream a block of traces at a time; nothing is held whole."
)]
pub struct Args {
    /// the expression to evaluate at every sample
    #[arg(long, value_name = "EXPR")]
    pub result: Option<String>,
    /// the expression, as --result (the traditional spelling)
    #[arg(long, value_name = "EXPR")]
    pub expr: Option<String>,
    /// a file bound to a name the expression uses, of the input's shape
    #[arg(long, value_name = "NAME=FILE", value_parser = binding)]
    pub bind: Vec<(String, PathBuf)>,
    /// samples on an axis of a generated frame, with no input
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_value::<i64>)]
    pub n: Vec<(usize, i64)>,
    /// sampling interval on an axis of a generated frame, positive [default: 0.004 on axis 1, 0.1 on the others]
    #[arg(long, value_name = "AXIS=D", value_parser = cli::axis_positive)]
    pub d: Vec<(usize, Positive)>,
    /// origin of an axis of a generated frame [default: 0]
    #[arg(id = "origin", long = "o", value_name = "AXIS=O", value_parser = cli::axis_value::<f64>)]
    pub o: Vec<(usize, f64)>,
    /// label of an axis of a generated frame [default: Time on axis 1, Distance on the others]
    #[arg(long, value_name = "AXIS=TEXT", value_parser = cli::axis_value::<String>)]
    pub label: Vec<(usize, String)>,
    /// unit of an axis of a generated frame [default: s on axis 1, km on the others]
    #[arg(long, value_name = "AXIS=TEXT", value_parser = cli::axis_value::<String>)]
    pub unit: Vec<(usize, String)>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// `NAME=FILE`: clap's value parser for a binding. The name is one the
/// expression can spell, a letter or an underscore and then letters, digits
/// and underscores.
fn binding(s: &str) -> std::result::Result<(String, PathBuf), String> {
    let (name, file) = s
        .split_once('=')
        .ok_or_else(|| format!("'{s}' is not NAME=FILE (e.g. y=other.rsf)"))?;
    let mut chars = name.chars();
    let spelled = chars
        .next()
        .is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
        && chars.all(|c| c.is_ascii_alphanumeric() || c == '_');
    if !spelled {
        return Err(format!("'{name}' is not a name an expression can use"));
    }
    if name == "input" || name == "pi" || matches!(name.as_bytes(), [b'x', b'1'..=b'9']) {
        return Err(format!(
            "{name} is not a file's name: the expression gives it its own meaning"
        ));
    }
    if file.is_empty() {
        return Err(format!("--bind={name}= names no file"));
    }
    Ok((name.to_string(), PathBuf::from(file)))
}

/// Per-axis text values as one entry per axis (None where not given).
fn texts(name: &str, given: &[(usize, String)]) -> Result<Vec<Option<String>>> {
    let at: Vec<(usize, usize)> = given
        .iter()
        .enumerate()
        .map(|(i, (ax, _))| (*ax, i))
        .collect();
    Ok(cli::by_axis(name, &at)?
        .into_iter()
        .map(|i| i.map(|i| given[i].1.clone()))
        .collect())
}

/// The samples of a generated frame, which the expression never reads: it
/// names no input.
struct Zeros;

impl Source for Zeros {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        buf.fill(0);
        Ok(())
    }
}

impl Args {
    /// The expression, from --result or --expr, one of them.
    fn expression(&self) -> Result<&str> {
        match (&self.result, &self.expr) {
            (Some(_), Some(_)) => bail!("--result and --expr together; they are the same thing"),
            (Some(f), None) | (None, Some(f)) => Ok(f),
            (None, None) => {
                bail!("--result names the expression and is required (--expr says the same)")
            }
        }
    }

    fn args(&self) -> Result<MathArgs> {
        Ok(MathArgs {
            expr: self.expression()?.to_string(),
            bind: self
                .bind
                .iter()
                .map(|(n, p)| (n.clone(), Bind::File(p.clone())))
                .collect(),
            grid: false,
        })
    }

    fn generates(&self) -> bool {
        !self.n.is_empty()
    }

    /// A frame of no input, generated from --n and the rest, through the
    /// step that runs on an input.
    fn generate(&self, m: &ArgMatches) -> Result<()> {
        let step = steps::math(self.args()?)?;
        if steps::math_uses_input(self.expression()?)? {
            bail!("the expression uses input but --n generates a frame without one");
        }
        let spike = Spike {
            n: cli::by_axis("n", &self.n)?,
            d: cli::by_axis("d", &self.d)?,
            o: cli::by_axis("o", &self.o)?,
            label: texts("label", &self.label)?,
            unit: texts("unit", &self.unit)?,
            nsp: Some(0),
            ..Spike::default()
        };
        let mut meta = spike.plan()?.meta;
        meta.history.clear();
        let (_, output) = self.common.files(0)?;
        let bound: Vec<Option<&std::path::Path>> =
            self.bind.iter().map(|(_, p)| Some(p.as_path())).collect();
        cli::side_clash(output.as_deref(), &bound)?;
        let mut p = Pipeline::new();
        p.push(Self::NAME, step, cli::stamp(Self::NAME, m, &[]));
        let plan = p.plan(&meta, Dtype::F32)?;
        let held = plan.reads();
        let mut out = self
            .common
            .writer(output.as_deref(), plan.meta(), plan.dtype(), &held)?;
        if let Some(note) = out.note() {
            eprintln!("math: {note}");
        }
        plan.run(&mut Zeros, &mut out)?;
        out.finish()
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "math";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        if self.generates() {
            bail!(
                "math with --n generates a frame from nothing and reads no input, so it is no step of a chain"
            );
        }
        steps::math(self.args()?)
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        if self.generates() {
            return self.generate(m);
        }
        let step = self.step()?;
        let (_, output) = self.common.files(1)?;
        let bound: Vec<Option<&std::path::Path>> =
            self.bind.iter().map(|(_, p)| Some(p.as_path())).collect();
        cli::side_clash(output.as_deref(), &bound)?;
        cli::run_step(Self::NAME, m, &self.common, None, step)
    }
}
