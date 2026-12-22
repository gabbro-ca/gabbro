// gb attr: report statistics over the values in a file.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/attr/main.c.

use std::io::Write;

use clap::ArgMatches;
use gabbro_core::io::{Reader, Source};
use gabbro_core::kernels::attr::{Stats, WANTS};
use gabbro_core::pipeline::Step;
use gabbro_core::{bail, Result};

use crate::cli;
use crate::tools::disfil::{report_begin, report_files, samples};
use crate::tools::ToolArgs;

/// Elements a read takes at a time.
const CHUNK: usize = 4096;

/// Report statistics over the values in a file
#[derive(clap::Parser)]
#[command(
    name = "attr",
    long_about = "The rms, mean, 2-norm, sample variance and standard deviation of every value, the largest and the \
                  smallest with where they are, and the counts of nonzero and of all values. For complex data the \
                  statistics are taken over the amplitude, and the extremes are reported apart for the real and \
                  the imaginary part. The variance is accumulated in one pass (Welford, 1962), so a mean large \
                  against the spread does not cancel it, and the sums of squares are kept in three parts by size \
                  (Blue, 1978), so double data past 1e154 or below 1e-154 keeps its rms, 2-norm and standard \
                  deviation. The text report gives the nine digits a float holds; \
                  --json gives every number in full. The input streams through a block at a time; nothing is \
                  held whole. The report is text on the standard output, or in the file --out (-o) names. It is \
                  of one file: a second is refused."
)]
pub struct Args {
    /// print one statistic bare: rms, mean, norm, variance, stddev, min, max, nonzero, or total
    #[arg(long)]
    pub want: Option<String>,
    /// emit a json object instead
    #[arg(long)]
    pub json: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// One pass, a block at a time, then the report.
impl ToolArgs for Args {
    const NAME: &'static str = "attr";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        bail!("attr prints a report, so it is no step of a chain")
    }

    fn run(&self, _m: &ArgMatches) -> Result<()> {
        if let Some(w) = self.want.as_deref()
            && !WANTS.contains(&w)
        {
            bail!("--want={w} is not one of {}, or {}", WANTS[..WANTS.len() - 1].join(", "), WANTS[WANTS.len() - 1]);
        }
        let (inputs, out) = report_files(&self.common, true)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("attr: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let counts = meta.counts();
        let mut stats = Stats::new(dtype.is_complex());
        let mut left = counts.iter().product::<usize>();
        let mut buf = vec![0u8; CHUNK.min(left) * dtype.size()];
        while left > 0 {
            let n = CHUNK.min(left);
            let b = &mut buf[..n * dtype.size()];
            inp.read(b)?;
            samples(dtype, b, |v| stats.sample(v));
            left -= n;
        }
        inp.end()?;
        if stats.n == 0 {
            bail!("file holds no elements");
        }
        let report = match self.want.as_deref() {
            Some(w) => format!("{}\n", stats.one(w).unwrap_or_default()),
            None if self.json => stats.json("gabbro.attr/1"),
            None => stats.text(&counts),
        };
        let mut w = report_begin(out.as_deref())?;
        w.write_all(report.as_bytes())?;
        Ok(w.flush()?)
    }
}
