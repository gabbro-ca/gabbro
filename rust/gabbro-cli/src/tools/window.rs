// gb window: keep a regular subset of every axis.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/window/main.c.

use std::num::NonZeroUsize;

use gabbro_core::kernels::window::AxisSel;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Keep a window of each axis: first sample, stride, and count, or a coordinate range
#[derive(clap::Parser)]
#[command(
    name = "window",
    allow_negative_numbers = true,
    long_about = "Each option takes AXIS=VALUE, axes counted from 1, and repeats for more axes: --n=1=256 \
                  --j=2=3 keeps 256 samples of axis 1 and every third trace. Each output axis starts at o+f*d \
                  and is sampled at j*d. An explicit f or n wins over min or max, whatever the sign of d. A min or \
                  max on a sample's coordinate keeps that sample however large the origin is next to d (the \
                  rounding of doubles that size is allowed for, never more than a hundredth of a sample). A \
                  window that selects nothing, \
                  or reaches outside the input, is refused before the output exists. --rows keeps axis-1 rows of \
                  a header table by the names key1=, key2=, ... give them, renamed key1..keym in the output."
)]
pub struct Args {
    /// samples to keep on an axis
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_count)]
    pub n: Vec<(usize, NonZeroUsize)>,
    /// first sample on an axis, 0-based; negative counts from the end
    #[arg(long, value_name = "AXIS=F", value_parser = cli::axis_value::<isize>)]
    pub f: Vec<(usize, isize)>,
    /// stride on an axis
    #[arg(long, value_name = "AXIS=J", value_parser = cli::axis_count)]
    pub j: Vec<(usize, NonZeroUsize)>,
    /// smallest coordinate to keep on an axis
    #[arg(long, value_name = "AXIS=X", value_parser = cli::axis_value::<f64>)]
    pub min: Vec<(usize, f64)>,
    /// largest coordinate to keep on an axis
    #[arg(long, value_name = "AXIS=X", value_parser = cli::axis_value::<f64>)]
    pub max: Vec<(usize, f64)>,
    /// axis-1 rows to keep by name, in the order given (needs key1=..keyN=)
    #[arg(long, value_delimiter = ',')]
    pub rows: Option<Vec<String>>,
    /// keep length-1 axes where they are
    #[arg(id = "no-squeeze", long = "no-squeeze")]
    pub no_squeeze: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The option given for axis `k + 1`, if any (each list is as long as the
/// highest axis it names).
fn at<T: Copy>(v: &[Option<T>], k: usize) -> Option<T> {
    v.get(k).copied().flatten()
}

/// Trace by trace, in a block at a time: a file input is memory-mapped
/// and a pipe streamed, so neither is held whole.
impl ToolArgs for Args {
    const NAME: &'static str = "window";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        if self.rows.as_ref().is_some_and(Vec::is_empty) {
            bail!("--rows names nothing");
        }
        let (n, f, j) = (
            cli::by_axis("n", &self.n)?,
            cli::by_axis("f", &self.f)?,
            cli::by_axis("j", &self.j)?,
        );
        let (min, max) = (
            cli::by_axis("min", &self.min)?,
            cli::by_axis("max", &self.max)?,
        );
        let axes = [n.len(), f.len(), j.len(), min.len(), max.len()]
            .into_iter()
            .max()
            .unwrap_or(0);
        let sels = (0..axes)
            .map(|k| AxisSel {
                f: at(&f, k),
                j: at(&j, k),
                n: at(&n, k),
                min: at(&min, k),
                max: at(&max, k),
            })
            .collect();
        Ok(steps::window(sels, self.rows.clone(), !self.no_squeeze))
    }
}
