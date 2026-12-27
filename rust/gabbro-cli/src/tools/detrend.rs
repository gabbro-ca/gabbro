// gb detrend: remove a slow trend from each trace, a spline through
// smoothed knots or a Gaussian running mean, in passes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/detrend/main.c.

use std::path::PathBuf;

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::io::{Block, Reader, Sink, Source};
use gabbro_core::kernels::detrend::{Kind, Params};
use gabbro_core::pipeline::{Step, side, steps};
use gabbro_core::{Positive, Result, bail, token};

use crate::cli;
use crate::tools::ToolArgs;

/// Bytes of input a block of traces holds, about.
const BLOCK_BYTES: usize = 8 << 20;

/// Remove a slow trend from each trace: a spline through smoothed knots, or a Gaussian running mean, in passes
#[derive(clap::Parser)]
#[command(
    name = "detrend",
    allow_negative_numbers = true,
    long_about = "Per trace along axis 1. --type=spline puts knots every --knot from the trace's start, the last at \
                  its end, takes at each knot the Gaussian-weighted mean of the trace with standard deviation \
                  --smooth (default --knot/2; 0 takes the trace at the knot, linear between samples), weights truncated at three standard \
                  deviations, and draws the natural cubic spline through the knots; --type=gauss takes the \
                  Gaussian running mean with standard deviation --smooth as the trend. Either way the trace is \
                  first extended by those three deviations at each end along the least-squares line through the \
                  samples nearest that end, so every window is whole and a line comes off exactly. --npass passes \
                  each work on the residual of the last, and stop early once a pass's trend rms falls below --conv \
                  times the data rms (0 never stops early). --taper of cosine at both ends shapes the trend \
                  estimate only; the subtraction uses the untapered trace. The output is the residual, or the \
                  trend with --no-subtract; --trendout writes the trend beside it. A trace shorter than two knots \
                  is refused, and so is a knot closer than a sample; --type=gauss takes any trace, one sample \
                  included. A --smooth far narrower than a sample takes the nearest sample. A sample that is not \
                  finite spoils its trace's trend (the spline's knots are solved together, and the running mean \
                  is a transform), so that trace's output is nan. Traces stream through, detrended in parallel \
                  with as many scratch sets as --mem allows, the same bytes at any thread count. Each trace is \
                  extended by three --smooth at both ends, and a --smooth so wide that one scratch set doesn't \
                  fit --mem is refused before anything is written. Float or double \
                  data; the trend is double either way, and the output and --trendout keep the input's type."
)]
pub struct Args {
    /// spline draws the natural cubic spline through smoothed knots; gauss takes the Gaussian running mean
    #[arg(id = "type", long = "type", value_parser = PossibleValuesParser::new(Kind::NAMES).try_map(|s| s.parse::<Kind>()), default_value = "spline")]
    pub kind: Kind,
    /// --type=spline: the knot spacing in axis-1 units; must be given
    #[arg(long)]
    pub knot: Option<f64>,
    /// the Gaussian's standard deviation in axis-1 units; spline: for the knot values (0 takes the trace at the knot), default
    /// --knot/2; gauss: the running mean's, and must be given
    #[arg(long)]
    pub smooth: Option<f64>,
    /// passes at most, each on the residual of the last
    #[arg(long, default_value_t = 1)]
    pub npass: usize,
    /// stop after a pass whose trend rms is below this fraction of the data rms; 0 never stops early
    #[arg(long, default_value_t = 1e-4)]
    pub conv: f64,
    /// cosine taper at both ends, in axis-1 units, on the copy the trend is estimated from
    #[arg(long, default_value_t = 0.0)]
    pub taper: f64,
    /// write the trend instead of the residual
    #[arg(id = "no-subtract", long = "no-subtract")]
    pub no_subtract: bool,
    /// where to write the trend beside the residual; its format is by name, as an output's is without --format
    #[arg(long, value_name = "FILE")]
    pub trendout: Option<PathBuf>,
    /// gigabytes the tool may hold at once, which sets how many traces it detrends in parallel (each thread holds
    /// a scratch set of a few trace copies); a read of a compressed zarr input, a row of chunks, is held to it
    /// too [default: 70 percent of the tightest of the cgroup, SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    /// The options as the kernel takes them. --knot is the spline's: the
    /// running mean never reads it, as in C, so whatever it holds under
    /// --type=gauss is let by, and only a spline holds it to a spacing.
    fn params(&self) -> Result<Params> {
        let knot = match (self.kind, self.knot) {
            (Kind::Spline, Some(k)) if !k.is_finite() => {
                bail!("--knot={} is not finite", token::double(k))
            }
            (Kind::Spline, Some(k)) => match Positive::new(k) {
                Some(k) => Some(k),
                None => bail!(
                    "--knot={} must be positive, the spline's knot spacing in axis-1 units",
                    token::double(k)
                ),
            },
            _ => None,
        };
        Ok(Params {
            kind: self.kind,
            knot,
            smooth: self.smooth,
            npass: self.npass,
            conv: self.conv,
            taper: self.taper,
            subtract: !self.no_subtract,
        })
    }

    fn budget(&self) -> Result<u64> {
        Ok(cli::mem_bytes(self.mem)?.unwrap_or_else(gabbro_core::mem::default_budget))
    }
}

/// Without --trendout, a step of the pipeline, traces streaming through a
/// block at a time. With it, the same blocks written to the output and the
/// trend to --trendout as they go, so neither is held whole.
impl ToolArgs for Args {
    const NAME: &'static str = "detrend";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        if self.trendout.is_some() {
            bail!(
                "--trendout writes a second file, which a step of a chain cannot; run gb detrend alone for it"
            );
        }
        steps::detrend(self.params()?)
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let Some(tpath) = self.trendout.as_deref() else {
            return cli::run_step(
                Self::NAME,
                m,
                &self.common,
                self.mem,
                steps::detrend(self.params()?)?,
            );
        };
        // the same-file rule first, as C's front end has it while it parses
        cli::side_outputs(&self.common, &[], &[("trendout", Some(tpath))])?;
        let params = self.params()?;
        params.check()?;
        let budget = self.budget()?;
        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open_within(inputs[0].as_deref(), Some(budget))?;
        for note in inp.notes() {
            eprintln!("detrend: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let plan = steps::detrend_plan(&params, budget, &meta, dtype)?;
        let mut out_meta = meta.clone();
        out_meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let files = inp.files();
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, dtype, &files)?;
        if let Some(note) = out.note() {
            eprintln!("detrend: {note}");
        }
        let mut tout = side::writer(
            tpath,
            &out_meta,
            dtype,
            self.common.layout(),
            self.common.form(),
            &files,
        )?;
        if let Some(note) = tout.note() {
            eprintln!("detrend: {note}");
        }
        out.start(&out_meta, dtype)?;
        tout.start(&out_meta, dtype)?;
        // no samples in: both outputs are the header alone
        let Some(plan) = plan else {
            inp.end()?;
            tout.finish()?;
            return out.finish();
        };
        let n1 = plan.n1();
        let ntr = meta.counts().iter().product::<usize>() / n1;
        let per = (BLOCK_BYTES / (n1 * dtype.size())).clamp(1, ntr);
        for done in (0..ntr).step_by(per) {
            let k = per.min(ntr - done);
            let mut b = Block::decode(dtype, &vec![0u8; k * n1 * dtype.size()]);
            inp.read(b.bytes_mut())?;
            let t = match &mut b {
                Block::F32(v) => {
                    let mut t = vec![0.0f32; v.len()];
                    plan.apply(v, Some(&mut t))?;
                    Block::F32(t)
                }
                Block::F64(v) => {
                    let mut t = vec![0.0f64; v.len()];
                    plan.apply(v, Some(&mut t))?;
                    Block::F64(t)
                }
                _ => unreachable!("detrend_plan takes float or double alone"),
            };
            out.write_block(b)?;
            tout.write_block(t)?;
        }
        inp.end()?;
        tout.finish()?;
        out.finish()
    }
}
