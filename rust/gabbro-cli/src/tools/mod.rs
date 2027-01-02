// the registry: every tool's clap command and its entry point.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use clap::{ArgMatches, Command, CommandFactory, FromArgMatches};
use gabbro_core::Result;
use gabbro_core::pipeline::Step;

use crate::cli;

pub mod agc;
pub mod attr;
pub mod bandpass;
pub mod beamsteer;
pub mod chain;
pub mod clip;
pub mod combine;
pub mod convolve;
pub mod correlate;
pub mod cp;
pub mod cut;
pub mod dd;
pub mod deburst;
pub mod deco;
pub mod detrend;
pub mod dip;
pub mod disfil;
pub mod dispersion;
pub mod dix;
pub mod envelope;
pub mod eventmask;
pub mod fft1;
pub mod fft3;
pub mod filter;
pub mod firstmotion;
pub mod gain;
pub mod histogram;
pub mod r#in;
pub mod inmo;
pub mod mask;
pub mod matchfilter;
pub mod math;
pub mod mutter;
pub mod nmo;
pub mod noise;
pub mod pad;
pub mod psd;
pub mod put;
pub mod pwd;
pub mod pwsmooth;
pub mod quantile;
pub mod resamp;
pub mod reverse;
pub mod rotate;
pub mod scale;
pub mod segment;
pub mod slant;
pub mod smooth;
pub mod sort;
pub mod spike;
pub mod spray;
pub mod stack;
pub mod stretch;
pub mod taper;
pub mod threshold;
pub mod timeshift;
pub mod transp;
pub mod velan;
pub mod wavelet;
pub mod window;
pub mod winselect;
pub mod zerocross;

/// A tool's parsed arguments, and what it does with them: one shape for
/// every tool, where the C tools each had a main of their own.
pub trait ToolArgs: CommandFactory + FromArgMatches {
    /// The tool's name, as `gb <name>` and in its messages.
    const NAME: &'static str;

    /// The options every tool takes (files, formats, verbose).
    fn common(&self) -> &cli::Common;

    /// The tool's `--mem`, if it takes one, in gigabytes.
    fn mem(&self) -> Option<f64> {
        None
    }

    /// The tool as a pipeline step; its own checks happen here, before
    /// any input is opened.
    fn step(&self) -> Result<Step>;

    /// The tool run on its files: by default its step as a pipeline of
    /// one. `m` is what these arguments were parsed from, for the order
    /// the history line gives the options in.
    fn run(&self, m: &ArgMatches) -> Result<()> {
        cli::run_step(Self::NAME, m, self.common(), self.mem(), self.step()?)
    }
}

fn run_of<T: ToolArgs>(m: &ArgMatches) -> Result<()> {
    cli::parse::<T>(m)?.run(m)
}

fn step_of<T: ToolArgs>(m: &ArgMatches) -> Result<Step> {
    cli::parse::<T>(m)?.step()
}

/// The registry's entry for a tool with `ToolArgs`.
const fn tool<T: ToolArgs>() -> Tool {
    Tool {
        name: T::NAME,
        command: T::command,
        run: run_of::<T>,
        step: Some(step_of::<T>),
    }
}

pub struct Tool {
    pub name: &'static str,
    pub command: fn() -> Command,
    pub run: fn(&ArgMatches) -> Result<()>,
    /// The tool as a pipeline step, for `gb chain` and the python bindings.
    pub step: Option<fn(&ArgMatches) -> Result<Step>>,
}

impl Tool {
    /// The tool's command line. Every long option that takes a value takes
    /// it after an `=` (`--rect=1=5`, `--out=x.rsf`), never as the next
    /// word, as the C tools' `key=value` has it. A short one (`-o x.rsf`)
    /// takes either.
    pub fn cli(&self) -> Command {
        (self.command)().mut_args(|a| {
            if a.get_long().is_some() && a.get_action().takes_values() {
                a.require_equals(true)
            } else {
                a
            }
        })
    }
}

/// The tool registered as `name`.
pub fn find(name: &str) -> Option<&'static Tool> {
    TOOLS.iter().find(|t| t.name == name)
}

pub const TOOLS: &[Tool] = &[
    Tool {
        name: "chain",
        command: chain::Args::command,
        run: chain::run,
        step: None,
    },
    tool::<agc::Args>(),
    tool::<attr::Args>(),
    tool::<bandpass::Args>(),
    tool::<beamsteer::Args>(),
    tool::<clip::Args>(),
    tool::<combine::Args>(),
    tool::<convolve::Args>(),
    tool::<correlate::Args>(),
    tool::<cp::Args>(),
    tool::<cut::Args>(),
    tool::<dd::Args>(),
    tool::<deco::Args>(),
    tool::<detrend::Args>(),
    tool::<dip::Args>(),
    tool::<dispersion::Args>(),
    tool::<disfil::Args>(),
    tool::<dix::Args>(),
    tool::<deburst::Args>(),
    tool::<envelope::Args>(),
    tool::<eventmask::Args>(),
    tool::<fft1::Args>(),
    tool::<fft3::Args>(),
    tool::<filter::Args>(),
    tool::<firstmotion::Args>(),
    tool::<gain::Args>(),
    tool::<histogram::Args>(),
    tool::<inmo::Args>(),
    tool::<mask::Args>(),
    tool::<math::Args>(),
    tool::<matchfilter::Args>(),
    tool::<mutter::Args>(),
    tool::<nmo::Args>(),
    tool::<noise::Args>(),
    tool::<pad::Args>(),
    tool::<psd::Args>(),
    tool::<put::Args>(),
    tool::<pwd::Args>(),
    tool::<pwsmooth::Args>(),
    tool::<quantile::Args>(),
    tool::<r#in::Args>(),
    tool::<resamp::Args>(),
    tool::<reverse::Args>(),
    tool::<rotate::Args>(),
    tool::<scale::Args>(),
    tool::<segment::Args>(),
    tool::<slant::Args>(),
    tool::<smooth::Args>(),
    tool::<sort::Args>(),
    tool::<spike::Args>(),
    tool::<spray::Args>(),
    tool::<stack::Args>(),
    tool::<stretch::Args>(),
    tool::<taper::Args>(),
    tool::<threshold::Args>(),
    tool::<timeshift::Args>(),
    tool::<transp::Args>(),
    tool::<velan::Args>(),
    tool::<wavelet::Args>(),
    tool::<window::Args>(),
    tool::<winselect::Args>(),
    tool::<zerocross::Args>(),
];

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_two_arguments_of_a_tool_share_an_id_or_a_name() {
        // clap checks this itself only in a debug build, and ci tests a
        // release one; two arguments that share an id or a name take each
        // other's values (spray's --o took -o's)
        use std::collections::HashSet;
        for t in TOOLS {
            let mut cmd = t.cli();
            cmd.build();
            let (mut ids, mut longs, mut shorts) = (HashSet::new(), HashSet::new(), HashSet::new());
            for a in cmd.get_arguments() {
                let id = a.get_id().as_str();
                assert!(ids.insert(id), "{}: two arguments have the id {id}", t.name);
                let aliases = a.get_all_aliases().unwrap_or_default();
                for l in a.get_long().into_iter().chain(aliases) {
                    assert!(longs.insert(l), "{}: two arguments are --{l}", t.name);
                }
                let aliases = a.get_all_short_aliases().unwrap_or_default();
                for c in a.get_short().into_iter().chain(aliases) {
                    assert!(shorts.insert(c), "{}: two arguments are -{c}", t.name);
                }
            }
        }
    }
}
