// gb segment: cut axis 1 into overlapping segments on a new axis 2.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/segment/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::io::{Nans, Reader, Sink, Source};
use gabbro_core::kernels::segment::Segment;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Bytes of segments gathered before they are written.
const HOLD_BYTES: usize = 8 << 20;

/// Cut axis 1 into overlapping segments on a new axis 2
#[derive(clap::Parser)]
#[command(
    name = "segment",
    allow_negative_numbers = true,
    long_about = "Every trace of axis 1 is cut into segments of --len samples starting every --hop samples, as \
                  many as fit whole, and the segments become a new axis 2 with the axes above shifted up by one. \
                  The segment's own time axis starts at zero; the segment axis carries the start times, o2 the \
                  input's origin and d2 --hop times d1, labelled Window. The input's epoch1, the absolute time of \
                  its axis 1, moves with it to epoch2 and an epoch of a higher axis moves up by one, so axis 1 \
                  carries none. A disjoint cut (--hop equal to --len) is what put achieves by relabelling; an \
                  overlapping one duplicates samples, so the output is larger than the input and this tool \
                  writes it, one trace in and its segments out, from a file or a pipe. The last samples that do \
                  not fill a segment are dropped. Any element type passes through unchanged."
)]
pub struct Args {
    /// samples per segment; must be given, positive, and at most n1
    #[arg(long, value_parser = cli::count)]
    pub len: Option<NonZeroUsize>,
    /// samples between segment starts; must be given and positive
    #[arg(long, value_parser = cli::count)]
    pub hop: Option<NonZeroUsize>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn cut(&self) -> Result<Segment> {
        let (Some(len), Some(hop)) = (self.len, self.hop) else {
            bail!("--len and --hop must both be given")
        };
        Ok(Segment { len, hop })
    }
}

/// Trace by trace: gb segment reads one trace and writes its segments as
/// it cuts them; as a step of a chain a block of traces at a time.
impl ToolArgs for Args {
    const NAME: &'static str = "segment";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::segment(self.cut()?))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let cut = self.cut()?;
        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("segment: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        // every refusal the step makes, and the output's header
        let mut out_meta = steps::segment(cut).start(&meta, dtype)?.meta;
        let n1 = meta.axes.first().map_or(1, |a| a.n);
        let ntr: usize = meta.counts().iter().skip(1).product();
        let nseg = out_meta.axes[1].n;

        out_meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, dtype, &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("segment: {note}");
        }
        // samples moved, not computed: each NaN keeps its bits
        out.nans(Nans::Kept);
        out.start(&out_meta, dtype)?;
        let es = dtype.size();
        let (len, hop) = (cut.len.get() * es, cut.hop.get() * es);
        let mut tr = vec![0u8; n1 * es];
        let mut buf = Vec::with_capacity(HOLD_BYTES + len);
        for _ in 0..ntr {
            inp.read(&mut tr)?;
            for s in 0..nseg {
                buf.extend_from_slice(&tr[s * hop..][..len]);
                if buf.len() >= HOLD_BYTES {
                    out.write(&buf)?;
                    buf.clear();
                }
            }
        }
        if !buf.is_empty() {
            out.write(&buf)?;
        }
        inp.end()?;
        out.finish()
    }
}
