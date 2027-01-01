// gb pad: pad a hypercube with zeros.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pad/main.c.

use gabbro_core::Result;
use gabbro_core::kernels::pad::AxisPad;
use gabbro_core::pipeline::{Step, steps};

use crate::cli;
use crate::tools::ToolArgs;

/// Pad a hypercube with zeros
#[derive(clap::Parser)]
#[command(
    name = "pad",
    allow_negative_numbers = true,
    long_about = "Each option takes AXIS=VALUE, axes counted from 1, and repeats for more axes: --beg=1=2 \
                  --end=1=1 --n=2=7 puts two zeros before every trace and one after, and pads axis 2 to seven \
                  traces. Zeros before an axis move its origin back by as many samples. Padding never removes \
                  anything: a --n smaller than what the axis holds is refused, as is a --n that disagrees with \
                  --beg and --end given with it, before the output exists. On a header table, the names key1=, \
                  key2=, ... follow their rows when --beg=1 moves them, and a padded row is unnamed. Any \
                  element type; the traces stream through a block at a time."
)]
pub struct Args {
    /// zeros before an axis; the origin moves with them
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_value::<i64>)]
    pub beg: Vec<(usize, i64)>,
    /// zeros after an axis
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_value::<i64>)]
    pub end: Vec<(usize, i64)>,
    /// total samples on an axis once padded; sets --end when that is not given
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_value::<i64>)]
    pub n: Vec<(usize, i64)>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The option given for axis `k + 1`, if any.
fn at<T: Copy>(v: &[Option<T>], k: usize) -> Option<T> {
    v.get(k).copied().flatten()
}

/// Trace by trace, a block at a time, on samples of any type.
impl ToolArgs for Args {
    const NAME: &'static str = "pad";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let (beg, end, n) = (
            cli::by_axis("beg", &self.beg)?,
            cli::by_axis("end", &self.end)?,
            cli::by_axis("n", &self.n)?,
        );
        let axes = [beg.len(), end.len(), n.len()]
            .into_iter()
            .max()
            .unwrap_or(0);
        Ok(steps::pad(
            (0..axes)
                .map(|k| AxisPad {
                    beg: at(&beg, k),
                    end: at(&end, k),
                    n: at(&n, k),
                })
                .collect(),
        ))
    }
}
