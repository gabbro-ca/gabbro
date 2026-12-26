// gb cut: zero a portion of a hypercube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/cut/main.c.

use std::num::NonZeroUsize;

use gabbro_core::Result;
use gabbro_core::kernels::window::AxisSel;
use gabbro_core::pipeline::{Step, steps};

use crate::cli;
use crate::tools::ToolArgs;

/// Zero a portion of a hypercube: what window would keep, erased in place
#[derive(clap::Parser)]
#[command(
    name = "cut",
    allow_negative_numbers = true,
    long_about = "The complement of window: the same selection, erased in place of extracted, the shape and \
                  header untouched. Each option takes AXIS=VALUE, axes counted from 1, and repeats for more \
                  axes: --f=1=2 --n=1=3 --j=2=2 zeroes three samples from the third of every other trace. An \
                  explicit f or n wins over min or max, whatever the sign of d. An element is zeroed only where \
                  every axis selects it. A bound that is not a number, or on an axis whose d is 0, is refused. \
                  Float or double data, and the output keeps the input's type; run dd first for anything else. \
                  The traces stream through a block at a time."
)]
pub struct Args {
    /// samples to zero on an axis [default: all that remain]
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_count)]
    pub n: Vec<(usize, NonZeroUsize)>,
    /// first sample to zero on an axis, 0-based; negative counts from the end
    #[arg(long, value_name = "AXIS=F", value_parser = cli::axis_value::<isize>)]
    pub f: Vec<(usize, isize)>,
    /// zero every j-th sample on an axis
    #[arg(long, value_name = "AXIS=J", value_parser = cli::axis_count)]
    pub j: Vec<(usize, NonZeroUsize)>,
    /// lowest coordinate to zero on an axis, inclusive; --f wins when both are given
    #[arg(long, value_name = "AXIS=X", value_parser = cli::axis_value::<f64>)]
    pub min: Vec<(usize, f64)>,
    /// highest coordinate to zero on an axis, inclusive; --n wins when both are given
    #[arg(long, value_name = "AXIS=X", value_parser = cli::axis_value::<f64>)]
    pub max: Vec<(usize, f64)>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The option given for axis `k + 1`, if any.
fn at<T: Copy>(v: &[Option<T>], k: usize) -> Option<T> {
    v.get(k).copied().flatten()
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "cut";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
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
        Ok(steps::cut(sels))
    }
}
