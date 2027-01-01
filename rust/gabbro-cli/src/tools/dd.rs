// gb dd: convert between element types and forms.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dd/main.c.

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::io::rsf::parse_data_format;
use gabbro_core::kernels::dd::{TYPES, type_named};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Dtype, Encoding, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Convert between element types and forms
#[derive(clap::Parser)]
#[command(
    name = "dd",
    long_about = "--type defaults to the input's. An RSF output's form is --rsf-form's (native unless said), \
                  which every tool takes; only float has an ascii and an xdr form, and naming either for \
                  another type is refused rather than ignored. --data-format names the type and the form \
                  together, as RSF's data_format does (xdr_float, native_int).\n\n\
                  Converting complex to a real type keeps the real part, and says so in one line on stderr \
                  (\"dd: complex data written as float keeps the real part only; the imaginary part is \
                  dropped\"); the line changes neither the output nor the exit status, and no other conversion \
                  prints one. Converting a real type to complex sets the imaginary part to zero. Narrowing to \
                  int or short truncates toward zero; narrowing to uchar also clamps to 0..255; past the range \
                  of any of them, a value saturates at the limit, and nan becomes 0. A value passes between any \
                  two types through a double, so double to double and int to double are exact. The input \
                  streams through a block at a time; nothing is held whole."
)]
pub struct Args {
    /// the output's element type [default: the input's]
    #[arg(long = "type", id = "type", value_name = "TYPE",
          value_parser = PossibleValuesParser::new(TYPES.map(|(n, _)| n)).try_map(|s| type_named(&s).ok_or("no such type")))]
    pub to: Option<Dtype>,
    /// the type and an RSF output's form together, as RSF's data_format
    /// names them (native_float, xdr_float, ascii_float, native_double,
    /// native_complex, native_int, native_short, native_uchar)
    #[arg(long, value_name = "DATA_FORMAT", value_parser = parse_data_format, conflicts_with_all = ["type", "rsf_form"])]
    pub data_format: Option<(Dtype, Encoding)>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn dd(&self, notes: Notes) -> Step {
        steps::dd(self.data_format.map(|(d, _)| d).or(self.to), notes)
    }
}

/// Trace by trace, a block at a time.
impl ToolArgs for Args {
    const NAME: &'static str = "dd";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    /// As a step (in a chain, or from python) the output's form is not
    /// the step's to say, so a --data-format naming one is refused.
    fn step(&self) -> Result<Step> {
        if let Some((_, form)) = self.data_format
            && form != Encoding::Native
        {
            bail!(
                "as a step dd gives the type only; the output's form is said where the output is (--rsf-form)"
            );
        }
        Ok(self.dd(Notes::default()))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        // --data-format's form is --rsf-form's, with which it can't be given
        let common = cli::Common {
            rsf_form: self
                .data_format
                .map(|(_, form)| form)
                .or(self.common.rsf_form),
            ..self.common.clone()
        };
        let notes = Notes::default();
        cli::run_noted(Self::NAME, m, &common, self.dd(notes.clone()), &notes, &[])
    }
}
