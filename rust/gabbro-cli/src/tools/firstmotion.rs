// gb firstmotion: blast labels for picked events by the first motion of each
// P pick, up or down.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/firstmotion/main.c.
// Algorithm:  the first motion of an explosion after Stein and
//             Wysession (2003), An Introduction to Seismology,
//             Earthquakes, and Earth Structure, Blackwell; the SEG
//             sense of an upward motion after Thigpen, Dalby and
//             Landrum (1975), Geophysics 40:694-699,
//             doi:10.1190/1.1440562.

use std::io::IsTerminal;
use std::path::PathBuf;
use std::time::Instant;

use clap::ArgMatches;
use gabbro_core::io::{Block, Reader, Sink, Source};
use gabbro_core::kernels::firstmotion::{self, Params};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, FirstmotionArgs};
use gabbro_core::{Dtype, Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Blast labels for picked events by the first motion of each P pick, up or down
#[derive(clap::Parser)]
#[command(
    name = "firstmotion",
    allow_negative_numbers = true,
    long_about = "The step after pickphase in the classic picker (docs/specs/blast-labels-v1.md): each event is \
                  labelled a blast, not a blast or unknown by the first motions of its P picks, with the counts \
                  that decided it. An explosion pushes the rock outward, so the first motion of its P wave is upward \
                  at every station (Stein and Wysession 2003); a slip gives both senses, and a collapse downward. \
                  examples/blast_labels runs the whole chain from SEG-Y.\n\n\
                  The input is the record as recorded, not the band stalta ran on: on a zero-phase band a first \
                  motion can be a lobe spread ahead of the arrival (the spec's S7). It is float or double, time in \
                  seconds on axis 1 (a unit1 other than s is refused), one trace per station on axis 2. --picks is \
                  pickphase's output, n1 = 5 (event, station, phase, time after the event's start, unc), and \
                  --events its --eventsout, n1 = 3, whose row k is the event k of the picks; a pick's time on axis 1 \
                  is its event's start plus its time, and a phase other than 0 is passed over. Both are held to the \
                  record as pickphase holds its triggers: a record_epoch1 or record_mseed_ids that disagrees with \
                  the record's is refused, and a line on stderr says when they are not checked.\n\n\
                  For each P pick the level and the noise are the mean and the rms about it of the --before seconds \
                  of samples ahead of the pick's sample, and the first motion is the sign of the first departure \
                  from the level, from the pick's sample on within --after seconds, of at least --snr times the \
                  noise, times --up, so that 1 is upward. A pick with none, with under three samples of noise or a \
                  constant noise window, or with a nan or an inf among the samples read is not counted. Of an \
                  event's picks with a first motion, up are upward and down downward: with fewer than --nmin in all \
                  it is unknown (-1), otherwise a blast (1) where the fraction frac of upward ones is --frac or more \
                  and not a blast (0) below. The defaults were set on the Lalor Lake records, and the label is \
                  evidence for a blast where the array lies over or around its sources: to one side of them it says \
                  how the P left toward the array, and the WA DNR check's quarry blasts read downward (the spec's \
                  sect. 5).\n\n\
                  The output is double, n1 = 6 (the event as numbered in --picks, its start on axis 1, the label, \
                  up, down, frac, nan where none has a first motion), n2 = events. --polout writes each P pick's \
                  first motion, a station downward on every blast being a reversed channel or a wrong --up; it \
                  takes its format by name, as an output does without --format. Both carry the record's epoch1 and \
                  mseed_ids as record_epoch1 and record_mseed_ids when an input binds them: an event's absolute \
                  start is that instant plus its start, and a row of --polout names its station's id at that index, \
                  from 0. Also refused, in one line each: a --picks or --events not of its layout (stalta's events \
                  among them), or that names an event, a station or a start the record does not hold, the row \
                  named; an --after shorter than one sample; an --nmin below 1; a --frac outside (0.5, 1]. A \
                  --before, --after or --snr that is not finite and above zero is refused as the command line is \
                  read, before --up and the tables are looked at, in the lines every option's value is refused \
                  in (error: invalid value ..., then a line pointing to --help) at status 2. One trace is held at a \
                  time; as a step of gb chain the record is held whole, and --polout is refused.\n\n\
                  Which sign is up. A wrong --up turns every blast into one that is not, with frac near 0, so --up \
                  has no default: a run without it, or with a value other than 1 or -1, is refused with a line that \
                  points here. There are three ways to tell. The record's metadata: for FDSN data, the dip of the \
                  vertical channel in its StationXML, -90 degrees meaning a positive sample is upward (--up=1) and \
                  +90 downward (--up=-1); for SAC, the header's cmpinc, 0 meaning upward (--up=1) and 180 downward \
                  (--up=-1); a SEG-Y header's impulse polarity code is a hint only (the WA DNR nodes' is wrong). The \
                  recording system's convention: exploration recorders follow the SEG standard, under which an \
                  upward motion of a geophone is written as a negative number (Thigpen et al. 1975), so --up=-1, \
                  unless a later step has changed the sign. An event whose first motion is known (a blast, a shot \
                  of an active survey, or a teleseism from an earthquake of known mechanism): run with --up=1, and \
                  if --polout gives its first motions downward at most of the stations where they should be upward, \
                  the sense is --up=-1."
)]
pub struct Args {
    /// the picks pickphase writes: n1 = 5 (event, station, phase, time in seconds after the event's start, unc), n2
    /// = picks; only phase 0 is read; must be given
    #[arg(long, value_name = "FILE")]
    pub picks: Option<PathBuf>,
    /// the events pickphase's --eventsout writes: n1 = 3 (the event in stalta's tables, its start on axis 1, its
    /// picks), row k the event k of --picks; must be given
    #[arg(long, value_name = "FILE")]
    pub events: Option<PathBuf>,
    /// 1 when a positive sample is upward ground motion, -1 when it is downward; no default, and any other value is
    /// refused (the help's "Which sign is up" says how to tell)
    #[arg(long)]
    pub up: Option<String>,
    /// the level is the mean, and the noise the root mean square about it, of this many seconds of samples ahead
    /// of each pick's sample, s; positive and finite; under three samples gives no first motion [default: 0.5]
    #[arg(long, value_parser = cli::positive)]
    pub before: Option<Positive>,
    /// the first motion is searched for in this many seconds of samples from each pick's sample on, s; positive
    /// and finite, one sample or more [default: 0.02]
    #[arg(long, value_parser = cli::positive)]
    pub after: Option<Positive>,
    /// the first sample from the pick whose departure from the level is at least this many times the noise decides
    /// the first motion; positive and finite [default: 3]
    #[arg(long, value_parser = cli::positive)]
    pub snr: Option<Positive>,
    /// an event with fewer picks with a first motion than this is unknown; 1 or more; 60 suits an array of
    /// hundreds of stations, as the Lalor check's 336: on another, twice the most first motions noise alone gives
    /// an event (the spec's D3), as examples/blast_labels sets it [default: 60]
    #[arg(long)]
    pub nmin: Option<i32>,
    /// an event is a blast when this fraction of its first motions or more is upward, not a blast below; above 0.5
    /// and at most 1 [default: 0.78]
    #[arg(long)]
    pub frac: Option<f64>,
    /// where to write each P pick's first motion: double, n1 = 4 (the event, the station, the first motion: 1,
    /// -1, or 0 for none, and the magnitude of the departure from the level of the sample that decided it over the
    /// noise, 0 for none), n2 = P picks
    #[arg(long, value_name = "FILE")]
    pub polout: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    /// What the run is asked, checked in C's order: --up first, then the
    /// two tables named, then --nmin and --frac. A --before, --after or
    /// --snr that is not finite and above zero never comes this far:
    /// its parser has refused it as the command line was read.
    fn args(&self) -> Result<FirstmotionArgs> {
        let up = firstmotion::up(self.up.as_deref())?;
        let Some(picks) = self.picks.clone() else {
            bail!("--picks must be given, the picks pickphase writes")
        };
        let Some(events) = self.events.clone() else {
            bail!("--events must be given, the events pickphase --eventsout writes")
        };
        let params = Params {
            up,
            before: self.before.unwrap_or(Params::BEFORE),
            after: self.after.unwrap_or(Params::AFTER),
            snr: self.snr.unwrap_or(Params::SNR),
            nmin: self.nmin.unwrap_or(Params::NMIN),
            frac: self.frac.unwrap_or(Params::FRAC),
        };
        params.check()?;
        Ok(FirstmotionArgs {
            params,
            picks,
            events,
        })
    }
}

/// The traces done, as C says them: a line each under --verbose, one
/// updating line when stderr is a terminal (mode 2), nothing otherwise.
fn progress(mode: u8, done: usize, total: usize, t0: Instant) {
    if mode == 0 {
        return;
    }
    let now = t0.elapsed().as_secs_f64();
    let left = if done > 0 {
        now * (total - done) as f64 / done as f64
    } else {
        0.0
    };
    let (head, pad) = if mode == 2 {
        ("\r", "      ")
    } else {
        ("", "")
    };
    let end = if mode == 2 && done < total { "" } else { "\n" };
    eprint!(
        "{head}firstmotion: {done} of {total} traces, {now:.0} s elapsed, about {left:.0} s left{pad}{end}"
    );
}

/// The record is read one trace at a time, after --events and --picks are
/// read whole and every check is made; the labels are written, then
/// --polout, then the line that ends the run. Every file a side option
/// names is checked before anything opens.
impl ToolArgs for Args {
    const NAME: &'static str = "firstmotion";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let args = self.args()?;
        if self.polout.is_some() {
            bail!(
                "--polout is written by gb firstmotion run alone; as a step of a chain it gives the labels only"
            );
        }
        steps::firstmotion(args, Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let t_run = Instant::now();
        let (picks, events) = (self.picks.as_deref(), self.events.as_deref());
        // the files the call names, as C's front end holds them as it parses
        cli::side_clash(
            self.common.out.as_deref().or(self.common.o.as_deref()),
            &[picks, events],
        )?;
        cli::side_outputs(
            &self.common,
            &[picks, events],
            &[("polout", self.polout.as_deref())],
        )?;
        let (inputs, output) = self.common.files(1)?;
        cli::side_clash(output.as_deref(), &[picks, events])?;
        let args = self.args()?;
        // the labels are double whatever the record holds, so what the
        // output's options cannot give is refused before the record opens
        self.common.check_output(output.as_deref(), Dtype::F64)?;

        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("firstmotion: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let notes = Notes::default();
        let plan = steps::firstmotion_plan(&args, &meta, dtype, &notes);
        for line in notes.take() {
            eprintln!("firstmotion: {line}");
        }
        let plan = plan?;

        // the first motions, one trace at a time (sect. 2)
        let (n1, ntr) = (plan.n1, plan.picks.ntr);
        let mode = if self.common.verbose {
            1
        } else if std::io::stderr().is_terminal() {
            2
        } else {
            0
        };
        let t0 = Instant::now();
        progress(mode, 0, ntr, t0);
        let mut b = if dtype == Dtype::F64 {
            Block::F64(vec![0.0; n1])
        } else {
            Block::F32(vec![0.0; n1])
        };
        let mut x = vec![0.0; n1];
        let mut motions = plan.picks.motions();
        for tr in 0..ntr {
            inp.read(b.bytes_mut())?;
            match &b {
                Block::F32(v) => x.iter_mut().zip(v).for_each(|(x, &s)| *x = f64::from(s)),
                Block::F64(v) => x.copy_from_slice(v),
                _ => bail!("firstmotion was handed samples of the wrong type"),
            }
            plan.picks.trace(tr, &x, &mut motions);
            if mode == 1 || (tr + 1) % 64 == 0 || tr + 1 == ntr {
                progress(mode, tr + 1, ntr, t0);
            }
        }
        inp.end()?;

        // the labels (sect. 2), then the writes
        let mut lab = plan.labels(&motions);
        let mut files = inp.files();
        files.extend([picks, events].into_iter().flatten().map(PathBuf::from));
        let stamp = cli::stamp(Self::NAME, m, &inputs);
        let mut out_meta = plan.meta.clone();
        out_meta.history.push(stamp.clone());
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, Dtype::F64, &files)?;
        if let Some(note) = out.note() {
            eprintln!("firstmotion: {note}");
        }
        out.start(&out_meta, Dtype::F64)?;
        out.write_block(Block::F64(std::mem::take(&mut lab.rows)))?;
        if let Some(path) = &self.polout {
            let mut pol_meta = plan.pol_meta.clone();
            pol_meta.history.push(stamp);
            let pol = Block::F64(std::mem::take(&mut lab.pol));
            cli::write_side(
                Self::NAME,
                &self.common,
                path,
                &pol_meta,
                Dtype::F64,
                pol,
                &files,
            )?;
        }
        eprintln!(
            "firstmotion: {}",
            lab.summary(t_run.elapsed().as_secs_f64())
        );
        out.finish()
    }
}
