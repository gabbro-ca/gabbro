// zerocross: every zero crossing of every pair's cross-spectrum, matched to
// every zero of the kernel.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/zerocross/main.c.
// Algorithm:  after Girard (2026), Kilauea_ambient DELIVERABLES/src
//             Mbessel_disp.c, a maintainer's program; the zero
//             crossings matched to the kernel's zeros after Ekstrom,
//             Abers and Webb (2009), Geophysical Research Letters
//             36(18):L18301, doi:10.1029/2009GL039131; the kernels
//             after Aki (1957), Bull. Earthq. Res. Inst. 35:415-456.

//! docs/specs/crossing-heatmap-v1.md sect. 9. Per pair, the folded
//! correlation's one-sided spectrum is formed, every sign change of its
//! real part (the imaginary part for the odd kernel) inside fmin to fmax
//! is interpolated to a crossing, a narrowband signal-to-noise ratio gates
//! it, and the crossing gives one candidate velocity per zero of the
//! kernel. The program's arithmetic is kept as C writes it, its binary32
//! transform with twiddles by recurrence included (not [`super::fft`]), so
//! the dots are C's; the pairs of a master run in parallel, and every
//! output sample is made by one of them, so the bytes do not depend on the
//! thread count.

use std::f64::consts::PI;
use std::str::FromStr;
use std::sync::{Mutex, PoisonError};

use num_complex::Complex;
use rayon::prelude::*;

use crate::axis::Axis;
use crate::meta::Meta;
use crate::{Error, Positive, Result, bail};

/// The most crossings per branch, and the most branches.
pub const MAXZ: usize = 256;

// the Bessel functions of the system's libm, the xsi j0, j1 and jn C
// calls, so the zeros are C's (Windows names them with a leading
// underscore)
#[cfg_attr(all(unix, not(target_vendor = "apple")), link(name = "m"))]
unsafe extern "C" {
    #[cfg_attr(windows, link_name = "_j0")]
    safe fn j0(x: f64) -> f64;
    #[cfg_attr(windows, link_name = "_j1")]
    safe fn j1(x: f64) -> f64;
    #[cfg_attr(windows, link_name = "_jn")]
    safe fn jn(n: i32, x: f64) -> f64;
}

/// The kernel the crossings are matched to.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kernel {
    /// J0, for ZZ
    J0,
    /// (J0 - J2)/2, the derivative of J1, for RR and TT
    Dj1,
    /// J1, for ZR and RZ, read on the imaginary part
    J1,
}

impl Kernel {
    pub const NAMES: [&'static str; 3] = ["j0", "dj1", "j1"];

    pub fn name(self) -> &'static str {
        Self::NAMES[self as usize]
    }

    /// The kernel at `x`.
    fn at(self, x: f64) -> f64 {
        match self {
            Kernel::J0 => j0(x),
            Kernel::J1 => j1(x),
            Kernel::Dj1 => 0.5 * (j0(x) - jn(2, x)),
        }
    }

    /// The first `n` positive zeros: sign changes on a grid of 0.05 from
    /// 0.5 (consecutive zeros lie about pi apart, and J1's zero at the
    /// origin is passed over), then 80 bisections, as the program finds
    /// them, each narrowed to float.
    pub fn zeros(self, n: usize) -> Vec<f32> {
        let mut z = Vec::with_capacity(n);
        let (mut x0, mut f0) = (0.5, self.at(0.5));
        while z.len() < n {
            let x1 = x0 + 0.05;
            let f1 = self.at(x1);
            if f0 * f1 < 0.0 {
                let (mut lo, mut hi, mut flo) = (x0, x1, f0);
                for _ in 0..80 {
                    let mid = 0.5 * (lo + hi);
                    let fm = self.at(mid);
                    if flo * fm <= 0.0 {
                        hi = mid;
                    } else {
                        lo = mid;
                        flo = fm;
                    }
                }
                z.push((0.5 * (lo + hi)) as f32);
            }
            x0 = x1;
            f0 = f1;
        }
        z
    }
}

impl FromStr for Kernel {
    type Err = Error;

    fn from_str(s: &str) -> Result<Kernel> {
        match Self::NAMES.iter().position(|&k| k == s) {
            Some(0) => Ok(Kernel::J0),
            Some(1) => Ok(Kernel::Dj1),
            Some(_) => Ok(Kernel::J1),
            None => bail!("--kernel={s} is not j0, dj1 or j1"),
        }
    }
}

/// The fold about zero lag.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fold {
    /// half the sum of the two sides
    Even,
    /// half their difference
    Odd,
    /// the causal side alone (`none`)
    Causal,
}

impl Fold {
    pub const NAMES: [&'static str; 3] = ["even", "odd", "none"];

    pub fn name(self) -> &'static str {
        Self::NAMES[self as usize]
    }

    /// The sign the acausal side is added with, 0 for none.
    fn sign(self) -> i32 {
        match self {
            Fold::Even => 1,
            Fold::Odd => -1,
            Fold::Causal => 0,
        }
    }
}

impl FromStr for Fold {
    type Err = Error;

    fn from_str(s: &str) -> Result<Fold> {
        match Self::NAMES.iter().position(|&k| k == s) {
            Some(0) => Ok(Fold::Even),
            Some(1) => Ok(Fold::Odd),
            Some(_) => Ok(Fold::Causal),
            None => bail!("--fold={s} is not even, odd or none"),
        }
    }
}

/// The options of `gb zerocross`, C's defaults when not given.
#[derive(Debug, Clone, PartialEq)]
pub struct Zerocross {
    /// the block by name or index (None: C's default)
    pub block: Option<String>,
    /// the kernel, when given (None: the block's, or j0)
    pub kernel: Option<Kernel>,
    /// the fold, when given (None: the kernel's parity)
    pub fold: Option<Fold>,
    pub fmin: f64,
    pub fmax: f64,
    pub dmin: f64,
    pub dmax: f64,
    /// the transform length asked for, when given
    pub pad: Option<i32>,
    pub ncross: i32,
    pub nbranch: i32,
    pub smin: f64,
    pub vmin: f64,
    pub v0min: f64,
    pub slopemax: f64,
    pub kmin: i32,
    pub kmax: i32,
    pub t0mute: i32,
    pub t0half: bool,
}

impl Default for Zerocross {
    fn default() -> Self {
        Zerocross {
            block: None,
            kernel: None,
            fold: None,
            fmin: 0.05,
            fmax: 2.0,
            dmin: 0.0,
            dmax: f64::INFINITY,
            pad: None,
            ncross: 58,
            nbranch: 40,
            smin: 2.0,
            vmin: 0.0,
            v0min: 0.0,
            slopemax: 0.0,
            kmin: 0,
            kmax: 0,
            t0mute: 0,
            t0half: false,
        }
    }
}

impl Zerocross {
    /// The options' own checks, in C's order, before any file is opened.
    pub fn check(&self) -> Result<()> {
        // C's !(a > b) and !(a >= b), which a nan fails
        let not_above = |a: f64, b: f64| a.is_nan() || b.is_nan() || a <= b;
        let below = |a: f64, b: f64| a.is_nan() || b.is_nan() || a < b;
        if not_above(self.fmin, 0.0) || not_above(self.fmax, self.fmin) || !self.fmax.is_finite() {
            bail!("need 0 < fmin < fmax");
        }
        let finite_not_negative = |v: f64| v >= 0.0 && v.is_finite();
        if below(self.dmin, 0.0)
            || below(self.dmax, self.dmin)
            || !finite_not_negative(self.smin)
            || !finite_not_negative(self.vmin)
            || !finite_not_negative(self.v0min)
            || !self.slopemax.is_finite()
            || self.t0mute < 0
        {
            bail!(
                "need 0 <= dmin <= dmax, and --smin, --vmin, --v0min and --t0mute not negative, --slopemax finite"
            );
        }
        let most = MAXZ as i32;
        if !(1..=most).contains(&self.ncross) || !(1..=most).contains(&self.nbranch) {
            bail!("--ncross and --nbranch run from 1 to 256");
        }
        if self.offsets().1 > 2 * MAXZ + 1 {
            bail!("--kmin to --kmax spans too many offsets");
        }
        Ok(())
    }

    /// The first diagonal offset of a curve and how many there are: kmin
    /// to kmax, taken the other way round when given so.
    pub fn offsets(&self) -> (i64, usize) {
        let (lo, hi) = (
            i64::from(self.kmin.min(self.kmax)),
            i64::from(self.kmin.max(self.kmax)),
        );
        (lo, (hi - lo + 1) as usize)
    }
}

/// The name at `idx` of a comma-separated list, trimmed of spaces, or ""
/// past its end.
fn list_item(names: &str, idx: usize) -> &str {
    names
        .split(',')
        .nth(idx)
        .map_or("", |s| s.trim_matches(' '))
}

/// `s` read whole as strtol reads base 10 (leading white space, a sign,
/// digits), past the range of a long held at its end; None when it is not
/// that.
fn c_long(s: &str) -> Option<i64> {
    let t = s.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    let (neg, digits) = match t.as_bytes().first() {
        Some(b'-') => (true, &t[1..]),
        Some(b'+') => (false, &t[1..]),
        _ => (false, t),
    };
    if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    Some(digits.bytes().fold(0i64, |v, b| {
        let d = i64::from(b - b'0');
        if neg {
            v.saturating_mul(10).saturating_sub(d)
        } else {
            v.saturating_mul(10).saturating_add(d)
        }
    }))
}

/// At most `n` bytes of `s`, as a C buffer of that size keeps it, cut
/// back to a character boundary.
fn head(s: &str, n: usize) -> &str {
    let mut k = s.len().min(n);
    while !s.is_char_boundary(k) {
        k -= 1;
    }
    &s[..k]
}

/// The block named or numbered by `blk` among `nblk`, pickdisp's rule,
/// of the volume `src` whose xcorr_blocks= is `names`, and the block's
/// name in the list ("" when the volume has none). A list whose count of
/// names is not `nblk`, as a window of axis 4 (`n4` long) leaves, is
/// refused (issue #368). With no `blk` it is ZZ where the list names it,
/// the only block of a volume of one block whatever its name, and block 0
/// where there is no list; several blocks with no ZZ are refused with the
/// values to give (issue #270).
pub fn block(
    src: &str,
    names: Option<&str>,
    blk: Option<&str>,
    nblk: usize,
    n4: usize,
) -> Result<(usize, String)> {
    let given = blk.is_some();
    let blk = blk.unwrap_or(if names.is_some() { "ZZ" } else { "0" });
    let mut ib = None;
    if let Some(names) = names {
        let nn = names.split(',').count();
        if nn != nblk {
            bail!(
                "{src} names {nn} blocks in xcorr_blocks= but holds {nblk} (n4={n4}): the list no longer matches its \
                 blocks, as after a window of axis 4; select the block with --block on the whole volume, or put \
                 xcorr_blocks= to name the blocks kept"
            );
        }
        ib = (0..nn).find(|&idx| list_item(names, idx) == blk);
        if ib.is_none() && !given {
            if nblk > 1 {
                bail!(
                    "--block is not given and the default ZZ is not among {names}: give --block one of those names, \
                     or an index from 0 to {}",
                    nblk - 1
                );
            }
            ib = Some(0);
        }
    }
    let ib = match ib {
        Some(ib) => ib,
        None => {
            let Some(v) = c_long(blk) else {
                bail!(
                    "--block={blk} is not among {}",
                    names.unwrap_or("the blocks, which have no names")
                );
            };
            match usize::try_from(v).ok().filter(|&v| v < nblk) {
                Some(v) => v,
                None => bail!("block index {v} outside {nblk} blocks"),
            }
        }
    };
    let bname = names.map_or("", |n| head(list_item(n, ib), 31));
    Ok((ib, bname.to_string()))
}

/// The kernel and the fold of the block `bname`, given as `blk` (by name
/// or index; its name when not given), as C chooses them: a block the
/// list names (`named`) decides its kernel, by name or by index (ADR
/// 0072, issue #368), and another `kernel` is refused; RT, TR, ZT and TZ
/// are refused, having none. The fold is the kernel's parity unless
/// given. Also the line to say when the fold cancels the kernel.
pub fn kernel_of(
    named: bool,
    blk: &str,
    bname: &str,
    kernel: Option<Kernel>,
    fold: Option<Fold>,
) -> Result<(Kernel, Fold, Option<String>)> {
    let lbl = if blk == bname {
        bname.to_string()
    } else {
        format!("{} ({bname})", head(blk, 32))
    };
    let want = match bname {
        _ if !named => None,
        "ZZ" => Some(Kernel::J0),
        "RR" | "TT" => Some(Kernel::Dj1),
        "ZR" | "RZ" => Some(Kernel::J1),
        "RT" | "TR" | "ZT" | "TZ" => {
            bail!(
                "block {lbl} has no diffuse-field kernel: it vanishes in a diffuse field (ADR 0072)"
            )
        }
        _ => None,
    };
    let kern = kernel.or(want).unwrap_or(Kernel::J0);
    if let Some(w) = want.filter(|&w| w != kern) {
        bail!(
            "block {lbl} reads with --kernel={}, not --kernel={}",
            w.name(),
            kern.name()
        );
    }
    let fold = fold.unwrap_or(if kern == Kernel::J1 {
        Fold::Odd
    } else {
        Fold::Even
    });
    let odd = kern == Kernel::J1;
    let note = ((odd && fold == Fold::Even) || (!odd && fold == Fold::Odd)).then(|| {
        format!(
            "fold={} does not match kernel={}: the folded trace cancels the signal",
            fold.name(),
            kern.name()
        )
    });
    Ok((kern, fold, note))
}

/// The pairs, in the program's order: master i3, and the receivers i2
/// below it, each between dmin and dmax metres apart.
#[derive(Debug, Clone, PartialEq)]
pub struct Pairs {
    pub master: Vec<usize>,
    pub receiver: Vec<usize>,
    /// the separation, metres, narrowed to float
    pub dist: Vec<f32>,
    /// where each master's pairs start, and the count of pairs last
    pub start: Vec<usize>,
    /// the pairs of two stations at one point, dropped
    pub same: usize,
}

impl Pairs {
    /// The pairs of the stations `xy` (x and y of each, double) between
    /// `dmin` and `dmax`; none is refused, and so is the first pair taken
    /// whose separation r, 2 pi fmax r or r over the lag interval `d1`
    /// passes half the largest float, as C refuses it: the velocities are
    /// float, and such a pair's would be inf.
    pub fn of(xy: &[f64], dmin: f64, dmax: f64, fmax: f64, d1: Positive) -> Result<Pairs> {
        let half = 0.5 * f64::from(f32::MAX);
        let nrec = xy.len() / 2;
        let mut p = Pairs {
            master: Vec::new(),
            receiver: Vec::new(),
            dist: Vec::new(),
            start: Vec::new(),
            same: 0,
        };
        for i3 in 0..nrec {
            p.start.push(p.master.len());
            for i2 in 0..i3 {
                let d = (xy[2 * i2] - xy[2 * i3]).hypot(xy[2 * i2 + 1] - xy[2 * i3 + 1]);
                if d < dmin || d > dmax {
                    continue;
                }
                if d.is_nan() || d <= 0.0 {
                    p.same += 1;
                    continue;
                }
                if !(d <= half && 2.0 * PI * fmax * d <= half && d / d1.get() <= half) {
                    bail!(
                        "stations {i2} and {i3} of --recs are too far apart for velocities in float: their distance r \
                         must keep r, 2 pi --fmax r and r over d1 below half the largest float, about 1.7e38, or a \
                         velocity of the pair is inf; --recs holds x and y in metres, and --dmax leaves out longer \
                         pairs (--recs in the manual)"
                    );
                }
                p.master.push(i3);
                p.receiver.push(i2);
                p.dist.push(d as f32);
            }
        }
        p.start.push(p.master.len());
        if p.master.is_empty() {
            bail!("no pair between --dmin and --dmax");
        }
        Ok(p)
    }

    pub fn len(&self) -> usize {
        self.master.len()
    }

    pub fn is_empty(&self) -> bool {
        self.master.is_empty()
    }

    /// The pairs of master `m`: each one's receiver and separation.
    pub fn of_master(&self, m: usize) -> Vec<(usize, f32)> {
        (self.start[m]..self.start[m + 1])
            .map(|p| (self.receiver[p], self.dist[p]))
            .collect()
    }

    /// The rows of the pair table of master `m`: master, receiver, and
    /// their x and y, as float.
    pub fn table(&self, m: usize, xy: &[f64]) -> Vec<f32> {
        (self.start[m]..self.start[m + 1])
            .flat_map(|p| {
                let (a, b) = (self.master[p], self.receiver[p]);
                [
                    a as f32,
                    b as f32,
                    xy[2 * a] as f32,
                    xy[2 * a + 1] as f32,
                    xy[2 * b] as f32,
                    xy[2 * b + 1] as f32,
                ]
            })
            .collect()
    }
}

/// The line said when pairs of stations at one point are dropped.
pub fn same_note(same: usize) -> String {
    format!("{same} pair(s) of stations at one point dropped")
}

/// The line said when traces holding a sample that is not finite were
/// left out, in ftan's words (issue #681).
pub fn bad_note(bad: u64) -> String {
    format!("{bad} trace(s) held a sample that is not finite and were left out")
}

/// The side outputs a run makes besides the dots, which decide what is
/// computed: the curves (and their mask) and the group velocities, whose
/// ratio is taken even with no ratio gate.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Sides {
    pub curves: bool,
    pub gvel: bool,
}

/// A scan fitted to a volume: the transform, the band, the zeros, and
/// the options as the per-pair arithmetic takes them, and each thread's
/// scratch.
pub struct Scan {
    nt: usize,
    it0: usize,
    ntc: usize,
    nfft: usize,
    hn: usize,
    dt: f32,
    df: f32,
    fmin: f32,
    fmax: f32,
    kf_lo: usize,
    kf_hi: usize,
    kern: Kernel,
    fold: Fold,
    t0mute: usize,
    t0half: bool,
    smin: f64,
    vmin: f64,
    nz: usize,
    nb: usize,
    kmin: i64,
    noff: usize,
    kz: Vec<f32>,
    sides: Sides,
    curve_rules: (f32, f32, f32),
    /// one thread's scratch each, made when first needed, as C keeps one
    /// a thread; held while one pair runs, which waits on no other task
    pool: Vec<Mutex<Option<Work>>>,
}

/// One master's pairs, in order: the dots (axis 1 the crossings, then
/// the branches, then the pairs), and when asked for the curves, their
/// mask and the group velocities, and the counts of the crossings found,
/// dropped by the ratio and kept, and of the traces left out for a
/// sample that is not finite.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Master {
    pub dots: Vec<Complex<f32>>,
    pub curves: Vec<Complex<f32>>,
    pub mask: Vec<f32>,
    pub gvel: Vec<Complex<f32>>,
    pub crossings: u64,
    pub low: u64,
    pub kept: u64,
    pub bad: u64,
}

impl Scan {
    /// The scan of a volume of `nt` lags from `o1` in steps of `d1`
    /// (checked by the caller: o1 finite, nt from 2 to 2^26),
    /// under the options `z`, the kernel and the fold chosen, making the
    /// side outputs `sides`. The transform is four times nt rounded up to
    /// a power of 2, or pad rounded up; either past 2^26 is refused.
    pub fn new(
        z: &Zerocross,
        kern: Kernel,
        fold: Fold,
        nt: usize,
        o1: f64,
        d1: Positive,
        sides: Sides,
    ) -> Result<Scan> {
        let d1 = d1.get();
        let it0 = if o1 < 0.0 {
            let v = (-o1 / d1).round();
            if v >= nt as f64 { nt - 1 } else { v as usize }
        } else {
            0
        };
        let mut nfft = nt.next_power_of_two() * 4;
        if let Some(pad) = z.pad {
            if !(2..=1 << 26).contains(&pad) {
                bail!("--pad runs from 2 to 2^26");
            }
            nfft = (pad as usize).next_power_of_two();
        }
        if nfft > 1 << 26 {
            bail!("the transform is too long");
        }
        let nfs = nfft / 2 + 1;
        let ntc = (nt - it0).max(1);
        let (nz, nb) = (z.ncross as usize, z.nbranch as usize);
        let (kmin, noff) = z.offsets();
        let dt = d1 as f32;
        let (fmin, fmax) = (z.fmin as f32, z.fmax as f32);
        let df = 1.0f32 / (nfft as f32 * dt);
        let kf_lo = ((fmin / df) as i32).max(1) as usize;
        let kf_hi = (((fmax / df) as i32).saturating_add(1).max(0) as usize).min(nfs - 1);
        Ok(Scan {
            nt,
            it0,
            ntc,
            nfft,
            hn: ntc.next_power_of_two(),
            dt,
            df,
            fmin,
            fmax,
            kf_lo,
            kf_hi,
            kern,
            fold,
            t0mute: z.t0mute as usize,
            t0half: z.t0half,
            smin: z.smin,
            vmin: z.vmin,
            nz,
            nb,
            kmin,
            noff,
            kz: kern.zeros(nb),
            sides,
            curve_rules: (z.vmin as f32, z.v0min as f32, z.slopemax as f32),
            pool: (0..rayon::current_num_threads().max(1))
                .map(|_| Mutex::new(None))
                .collect(),
        })
    }

    /// The transform length.
    pub fn nfft(&self) -> usize {
        self.nfft
    }

    /// The kernel's zeros, one per branch.
    pub fn zeros(&self) -> &[f32] {
        &self.kz
    }

    /// The dots' header: complex, axis 1 the crossings, axis 2 the
    /// branches, axis 3 the `npair` pairs, the kernel recorded as kernel=.
    pub fn dots_meta(&self, npair: usize) -> Meta {
        self.side_meta(
            vec![
                labelled(self.nz, 0.0, "Crossing"),
                labelled(self.nb, 0.0, "Branch"),
                labelled(npair, 0.0, "Pair"),
            ],
            true,
        )
    }

    /// The curves' header (complex, with kernel=), and their mask's
    /// (float, `kernel` false): axis 1 the branches, axis 2 the offsets
    /// from kmin, axis 3 the pairs.
    pub fn curves_meta(&self, npair: usize, kernel: bool) -> Meta {
        let axes = vec![
            labelled(self.nb, 0.0, "Branch"),
            labelled(self.noff, self.kmin as f64, "Offset"),
            labelled(npair, 0.0, "Pair"),
        ];
        self.side_meta(axes, kernel)
    }

    /// The pair table's header: float, six values (master, receiver,
    /// their x and y) on axis 1, the pairs on axis 2.
    pub fn pairs_meta(&self, npair: usize) -> Meta {
        self.side_meta(
            vec![Axis::new(6, 1.0, 0.0), labelled(npair, 0.0, "Pair")],
            false,
        )
    }

    /// The group velocities' header: complex (f, U), axis 1 the
    /// crossings, axis 2 the pairs, with kernel=.
    pub fn gvel_meta(&self, npair: usize) -> Meta {
        self.side_meta(
            vec![
                labelled(self.nz, 0.0, "Crossing"),
                labelled(npair, 0.0, "Pair"),
            ],
            true,
        )
    }

    fn side_meta(&self, axes: Vec<Axis>, kernel: bool) -> Meta {
        let mut m = Meta {
            axes,
            ..Meta::default()
        };
        if kernel {
            // a name of three letters at most, which a header always holds
            let _ = m.set("kernel", self.kern.name());
        }
        m
    }

    /// The pairs of one master, `slab` its receivers' traces (nt lags
    /// each, receiver r at r nt), each pair its receiver and separation in
    /// metres, in order: the pairs in parallel, each with the scratch of
    /// the thread it runs on.
    pub fn master(&self, slab: &[f32], pairs: &[(usize, f32)]) -> Master {
        let nt = self.nt;
        let each: Vec<Master> = pairs
            .par_iter()
            .map(|&(r, dist)| {
                let t = rayon::current_thread_index().unwrap_or(0) % self.pool.len();
                let mut held = self.pool[t].lock().unwrap_or_else(PoisonError::into_inner);
                let w = held.get_or_insert_with(|| Work::new(self));
                self.pair(&slab[r * nt..(r + 1) * nt], dist, w)
            })
            .collect();
        let mut out = Master::default();
        for p in each {
            out.dots.extend(p.dots);
            out.curves.extend(p.curves);
            out.mask.extend(p.mask);
            out.gvel.extend(p.gvel);
            out.crossings += p.crossings;
            out.low += p.low;
            out.kept += p.kept;
            out.bad += p.bad;
        }
        out
    }

    /// One pair: the trace `x` of nt lags, its stations `r_m` metres apart.
    fn pair(&self, x: &[f32], r_m: f32, w: &mut Work) -> Master {
        let (nt, it0, nfft, ntc, nz) = (self.nt, self.it0, self.nfft, self.ntc, self.nz);
        // a trace holding a sample that is not finite is left out, read
        // as zeros, and counted, as ftan has it (issue #681)
        let bad = x.iter().any(|v| !v.is_finite());
        // the causal trace, folded
        let fold = self.fold.sign();
        w.tbuf.fill(0.0);
        let kmv = (nt - 1 - it0).min(nfft - 1);
        for k in 0..=kmv {
            let fwd = if bad { 0.0 } else { x[it0 + k] };
            let rev = if !bad && fold != 0 && k <= it0 {
                x[it0 - k]
            } else {
                0.0
            };
            w.tbuf[k] = if fold != 0 {
                0.5f32 * (fwd + fold as f32 * rev)
            } else {
                fwd
            };
        }
        let m = self.t0mute;
        if m > 0 {
            w.tbuf[..m.min(kmv + 1)].fill(0.0);
            let end = m.saturating_mul(2).min(kmv + 1);
            for (i, v) in w.tbuf[m.min(end)..end].iter_mut().enumerate() {
                *v *= 0.5f32 * (1.0f32 - (PI as f32 * (i as f32 + 0.5f32) / m as f32).cos());
            }
        }
        let nc = ntc.min(nfft);
        w.causal[..nc].copy_from_slice(&w.tbuf[..nc]);
        w.causal[nc..ntc].fill(0.0);
        if self.t0half {
            w.tbuf[0] *= 0.5f32;
        }
        for (f, &t) in w.fbuf.iter_mut().zip(&w.tbuf) {
            *f = Complex::new(t, 0.0);
        }
        fft(&mut w.fbuf, -1);

        // the crossings, each a dot on every branch
        w.dots.fill((0.0, 0.0));
        w.cnt.fill(0);
        let mut out = Master {
            bad: u64::from(bad),
            ..Master::default()
        };
        if self.sides.gvel {
            out.gvel = vec![Complex::new(0.0, 0.0); nz];
        }
        let mut ngv = 0;
        let part = |c: Complex<f32>| if self.kern == Kernel::J1 { c.im } else { c.re };
        if self.kf_lo <= self.kf_hi {
            let bins = w.fbuf[self.kf_lo - 1..=self.kf_hi].windows(2);
            for (kf, pair) in (self.kf_lo..).zip(bins) {
                let (prev, cur) = (part(pair[0]), part(pair[1]));
                if prev * cur < 0.0f32 {
                    let frac = prev / (prev - cur);
                    let fx = ((kf - 1) as f32 + frac) * self.df;
                    if fx < self.fmin || fx > self.fmax {
                        continue;
                    }
                    out.crossings += 1;
                    let mut kpk = -1;
                    if (self.smin > 0.0 || self.sides.gvel) && ntc >= 4 {
                        let (s, k) = snr(
                            &w.causal,
                            self.dt,
                            fx,
                            r_m,
                            &mut w.filt,
                            &mut w.env,
                            &mut w.hbuf,
                        );
                        kpk = k;
                        if self.smin > 0.0 && s < self.smin as f32 {
                            out.low += 1;
                            continue;
                        }
                    }
                    out.kept += 1;
                    if kpk > 0 && ngv < nz && self.sides.gvel {
                        out.gvel[ngv] = Complex::new(fx, r_m / (kpk as f32 * self.dt));
                        ngv += 1;
                    }
                    let omega = (2.0 * PI * f64::from(fx)) as f32;
                    let branches = self.kz.iter().zip(&mut w.cnt);
                    for ((&kz, iz), row) in branches.zip(w.dots.chunks_exact_mut(nz)) {
                        let c = omega * r_m / kz;
                        if self.vmin > 0.0 && c < self.vmin as f32 {
                            continue;
                        }
                        if *iz >= nz {
                            continue;
                        }
                        row[*iz] = (fx, c);
                        *iz += 1;
                    }
                }
            }
        }
        out.dots = w.dots.iter().map(|&(f, c)| Complex::new(f, c)).collect();

        // the diagonal-offset curves
        if self.sides.curves {
            let (vmin, v0min, slopemax) = self.curve_rules;
            for ko in 0..self.noff {
                for (b, p) in w.pidx.iter_mut().enumerate() {
                    let iz = b as i64 + self.kmin + ko as i64;
                    *p = usize::try_from(iz).ok().filter(|&iz| iz < nz);
                }
                curve(
                    &w.dots,
                    &w.pidx,
                    nz,
                    (vmin, v0min, slopemax),
                    &mut w.cf,
                    &mut w.cc,
                    &mut w.mtmp,
                );
                out.curves
                    .extend(w.cf.iter().zip(&w.cc).map(|(&f, &c)| Complex::new(f, c)));
                out.mask
                    .extend(w.mtmp.iter().map(|&k| if k { 1.0f32 } else { 0.0 }));
            }
        }
        out
    }
}

fn labelled(n: usize, o: f64, label: &str) -> Axis {
    Axis {
        label: Some(label.into()),
        ..Axis::new(n, 1.0, o)
    }
}

/// One thread's scratch.
struct Work {
    tbuf: Vec<f32>,
    causal: Vec<f32>,
    filt: Vec<f32>,
    env: Vec<f32>,
    fbuf: Vec<Complex<f32>>,
    hbuf: Vec<Complex<f32>>,
    dots: Vec<(f32, f32)>,
    cnt: Vec<usize>,
    pidx: Vec<Option<usize>>,
    cf: Vec<f32>,
    cc: Vec<f32>,
    mtmp: Vec<bool>,
}

impl Work {
    fn new(s: &Scan) -> Work {
        Work {
            tbuf: vec![0.0; s.nfft],
            causal: vec![0.0; s.ntc],
            filt: vec![0.0; s.ntc],
            env: vec![0.0; s.ntc],
            fbuf: vec![Complex::new(0.0, 0.0); s.nfft],
            hbuf: vec![Complex::new(0.0, 0.0); s.hn],
            dots: vec![(0.0, 0.0); s.nb * s.nz],
            cnt: vec![0; s.nb],
            pidx: vec![None; s.nb],
            cf: vec![0.0; s.nb],
            cc: vec![0.0; s.nb],
            mtmp: vec![false; s.nb],
        }
    }
}

/// The program's in-place radix-2 transform, binary32 with its twiddles
/// by recurrence; `sign` -1 forward, +1 inverse, unnormalised.
fn fft(x: &mut [Complex<f32>], sign: i32) {
    let n = x.len();
    let mut j = 0;
    for i in 1..n {
        let mut bit = n >> 1;
        while j & bit != 0 {
            j ^= bit;
            bit >>= 1;
        }
        j ^= bit;
        if i < j {
            x.swap(i, j);
        }
    }
    let mut len = 2;
    while len <= n {
        let ang = f64::from(sign) * 2.0 * PI / len as f64;
        let (wlr, wli) = (ang.cos() as f32, ang.sin() as f32);
        let half = len / 2;
        for blk in x.chunks_exact_mut(len) {
            let (lo, hi) = blk.split_at_mut(half);
            let (mut wr, mut wi) = (1.0f32, 0.0f32);
            for (u, v) in lo.iter_mut().zip(hi.iter_mut()) {
                let tr = v.re * wr - v.im * wi;
                let ti = v.re * wi + v.im * wr;
                let (ur, ui) = (u.re, u.im);
                *u = Complex::new(ur + tr, ui + ti);
                *v = Complex::new(ur - tr, ui - ti);
                let nr = wr * wlr - wi * wli;
                let ni = wr * wli + wi * wlr;
                wr = nr;
                wi = ni;
            }
        }
        len <<= 1;
    }
}

/// A first-order or second-order section.
#[derive(Debug, Clone, Copy)]
struct Biquad {
    b0: f64,
    b1: f64,
    b2: f64,
    a1: f64,
    a2: f64,
}

/// The order-3 Butterworth low-pass at `wc` rad/sample as a first-order
/// and a second-order section, by the bilinear transform pre-warped.
fn butter3(wc: f64) -> [Biquad; 2] {
    let wd = 2.0 * (0.5 * wc).tan();
    let k = wd * 0.5;
    let a0 = 1.0 + k;
    let w2 = wd * wd;
    let d0 = 4.0 + 2.0 * wd + w2;
    let d1 = -8.0 + 2.0 * w2;
    let d2 = 4.0 - 2.0 * wd + w2;
    [
        Biquad {
            b0: k / a0,
            b1: k / a0,
            b2: 0.0,
            a1: -(1.0 - k) / a0,
            a2: 0.0,
        },
        Biquad {
            b0: w2 / d0,
            b1: 2.0 * w2 / d0,
            b2: w2 / d0,
            a1: d1 / d0,
            a2: d2 / d0,
        },
    ]
}

/// The two sections in place, direct form II transposed, in double.
fn biquads(s: &[Biquad; 2], x: &mut [f32]) {
    for q in s {
        let (mut w1, mut w2) = (0.0f64, 0.0f64);
        for v in x.iter_mut() {
            let xk = f64::from(*v);
            let yk = q.b0 * xk + w1;
            w1 = q.b1 * xk - q.a1 * yk + w2;
            w2 = q.b2 * xk - q.a2 * yk;
            *v = yk as f32;
        }
    }
}

/// The program's narrowband filter about `fc` of half-width `bw`:
/// multiplied by cos(phi k), the low-pass forward and backward,
/// multiplied by 2 cos(phi k) (spec D13).
fn narrowband(x: &mut [f32], fc: f32, bw: f32, dt: f32) {
    let wc = 2.0 * PI * f64::from(bw) * f64::from(dt);
    if wc <= 0.0 || wc >= PI {
        return;
    }
    let s = butter3(wc);
    let phi = 2.0 * PI * f64::from(fc) * f64::from(dt);
    for (k, v) in x.iter_mut().enumerate() {
        *v *= (phi * k as f64).cos() as f32;
    }
    biquads(&s, x);
    x.reverse();
    biquads(&s, x);
    x.reverse();
    for (k, v) in x.iter_mut().enumerate() {
        *v *= 2.0f32 * (phi * k as f64).cos() as f32;
    }
}

/// The envelope of `x` by the analytic signal, on `buf.len()` >= x.len()
/// points.
fn hilbert(x: &[f32], env: &mut [f32], buf: &mut [Complex<f32>]) {
    let (n, nf) = (x.len(), buf.len());
    assert_eq!(env.len(), n, "an envelope of another length than its trace");
    assert!(nf >= n, "a buffer shorter than the trace");
    for (b, &v) in buf.iter_mut().zip(x) {
        *b = Complex::new(v, 0.0);
    }
    buf[n..].fill(Complex::new(0.0, 0.0));
    fft(buf, -1);
    buf[0].im = 0.0;
    // the positive frequencies doubled, the negative ones zeroed
    let half = nf / 2;
    if half > 1 {
        for b in &mut buf[1..half] {
            b.re *= 2.0f32;
            b.im *= 2.0f32;
        }
        buf[nf - half + 1..].fill(Complex::new(0.0, 0.0));
    }
    if nf & 1 == 0 {
        buf[nf / 2].im = 0.0;
    }
    fft(buf, 1);
    let sc = 1.0f32 / nf as f32;
    for (e, b) in env.iter_mut().zip(buf.iter()) {
        let (vr, vi) = (b.re * sc, b.im * sc);
        *e = (vr * vr + vi * vi).sqrt();
    }
}

/// The program's ratio at `fc` of the trace `tr` (dt apart), its
/// stations `r_m` metres apart: the envelope's peak between r/5000 and
/// r/200 s (at most 0.95 of the trace) over the rms of the samples before
/// that window less five (at least two), and the peak's sample (-1 for
/// none). A window past the trace's end, where C reads past its buffers,
/// holds no peak, and the rms is of the samples there are.
fn snr(
    tr: &[f32],
    dt: f32,
    fc: f32,
    r_m: f32,
    filt: &mut [f32],
    env: &mut [f32],
    hbuf: &mut [Complex<f32>],
) -> (f32, isize) {
    let n = tr.len();
    let bw = fc * 0.15f32;
    let t_max = (n - 1) as f32 * dt;
    let grp_lo = r_m / 5000.0f32;
    let mut grp_hi = r_m / 200.0f32;
    if grp_hi > 0.95f32 * t_max {
        grp_hi = 0.95f32 * t_max;
    }
    let i_lo = i64::from(((grp_lo / dt) as i32).max(0));
    let mut i_hi = i64::from((grp_hi / dt) as i32);
    if i_hi >= n as i64 {
        i_hi = n as i64 - 1;
    }
    i_hi = i_hi.max(i_lo);
    filt.copy_from_slice(tr);
    narrowband(filt, fc, bw, dt);
    hilbert(filt, env, hbuf);
    let (mut peak, mut kbest) = (0.0f32, -1);
    for k in i_lo..=i_hi.min(n as i64 - 1) {
        let e = env[k as usize];
        if e > peak {
            peak = e;
            kbest = k as isize;
        }
    }
    let noise_end = (i_lo - 5).max(2) as usize;
    let mut rms2 = 0.0f64;
    let mut cnt = 0;
    for &v in &filt[..noise_end.min(n)] {
        rms2 += f64::from(v) * f64::from(v);
        cnt += 1;
    }
    let mut noise = if cnt > 0 {
        (rms2 / f64::from(cnt)).sqrt() as f32
    } else {
        1e-30f32
    };
    if noise < 1e-30f32 {
        noise = 1e-30f32;
    }
    (peak / noise, kbest)
}

/// One diagonal-offset curve: branch b takes its crossing `pick[b]` (or
/// none) of `dots` (nz per branch); kept in order of branch while the
/// frequency rises, every velocity at least vmin (when positive), the
/// first at least v0min (when positive), and no slope above slopemax
/// (`rules`); `mask` marks a dot dropped by those rules. The points kept
/// are packed from the first into `cf` and `cc`, zero after; returns
/// their count.
fn curve(
    dots: &[(f32, f32)],
    pick: &[Option<usize>],
    nz: usize,
    rules: (f32, f32, f32),
    cf: &mut [f32],
    cc: &mut [f32],
    mask: &mut [bool],
) -> usize {
    let (vmin, v0min, slope_max) = rules;
    let (mut prev_f, mut prev_c) = (-1.0f32, -1.0f32);
    let (mut first, mut np) = (true, 0);
    // cleared up front: the kept points are packed from cf[0], zero after
    cf.fill(0.0);
    cc.fill(0.0);
    mask.fill(false);
    let branches = pick.iter().zip(dots.chunks_exact(nz)).zip(mask.iter_mut());
    for ((&iz, row), mask) in branches {
        let Some(iz) = iz else { continue };
        let (f, c) = row[iz];
        if f <= 0.0f32 {
            continue;
        }
        if vmin > 0.0f32 && c < vmin {
            *mask = true;
            continue;
        }
        if !first && f <= prev_f {
            *mask = true;
            continue;
        }
        if first && v0min > 0.0f32 && c < v0min {
            *mask = true;
            continue;
        }
        if !first {
            let df = f - prev_f;
            let slope = if df > 1e-12f32 {
                (c - prev_c) / df
            } else {
                0.0
            };
            if slope > slope_max {
                *mask = true;
                continue;
            }
        }
        cf[np] = f;
        cc[np] = c;
        prev_f = f;
        prev_c = c;
        first = false;
        np += 1;
    }
    np
}

/// The line said once every master is done.
pub fn summary(npair: usize, m: &Master, smin: f64) -> String {
    let tail = if smin > 0.0 {
        if m.low > 0 {
            ", the rest below smin="
        } else {
            ""
        }
    } else {
        " (no ratio gate)"
    };
    format!(
        "{npair} pair(s), {} crossings, {} kept{tail}",
        m.crossings, m.kept
    )
}

/// The threads the pairs of a master run on.
pub fn threads() -> usize {
    rayon::current_num_threads()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    #[test]
    fn the_zeros_are_the_kernels_to_float() {
        let close = |z: &[f32], want: &[f64]| {
            z.iter()
                .zip(want)
                .all(|(&a, &b)| (f64::from(a) - b).abs() < 1e-6)
        };
        assert!(close(
            &Kernel::J0.zeros(3),
            &[2.404825557695773, 5.520078110286311, 8.653727912911013]
        ));
        assert!(close(
            &Kernel::J1.zeros(2),
            &[3.8317059702075125, 7.015586669815619]
        ));
        assert!(close(
            &Kernel::Dj1.zeros(2),
            &[1.8411837813406593, 5.331442773525033]
        ));
        assert_eq!(Kernel::J0.zeros(40).len(), 40);
    }

    #[test]
    fn the_transform_is_the_dft() {
        let n = 16;
        let x: Vec<Complex<f32>> = (0..n)
            .map(|k| Complex::new((k as f32 * 0.7).sin(), (k as f32 * 0.3).cos()))
            .collect();
        let mut y = x.clone();
        fft(&mut y, -1);
        for (f, yf) in y.iter().enumerate() {
            let want: Complex<f64> = x
                .iter()
                .enumerate()
                .map(|(t, v)| {
                    let a = -2.0 * PI * (f * t) as f64 / n as f64;
                    Complex::new(f64::from(v.re), f64::from(v.im)) * Complex::new(a.cos(), a.sin())
                })
                .sum();
            assert!(
                (f64::from(yf.re) - want.re).abs() < 1e-4
                    && (f64::from(yf.im) - want.im).abs() < 1e-4
            );
        }
        // forward then inverse is n times the input
        fft(&mut y, 1);
        assert!(
            y.iter()
                .zip(&x)
                .all(|(a, b)| (a.re / n as f32 - b.re).abs() < 1e-5
                    && (a.im / n as f32 - b.im).abs() < 1e-5)
        );
    }

    #[test]
    fn the_options_are_checked_in_cs_order() {
        let err = |z: Zerocross| z.check().unwrap_err().to_string();
        assert!(Zerocross::default().check().is_ok());
        assert_eq!(
            err(Zerocross {
                fmin: 2.0,
                fmax: 1.0,
                ..Default::default()
            }),
            "need 0 < fmin < fmax"
        );
        assert!(
            err(Zerocross {
                smin: -1.0,
                ..Default::default()
            })
            .starts_with("need 0 <= dmin <= dmax, and --smin")
        );
        assert!(
            err(Zerocross {
                dmin: 5.0,
                dmax: 1.0,
                ..Default::default()
            })
            .starts_with("need 0 <= dmin")
        );
        assert_eq!(
            err(Zerocross {
                ncross: 300,
                ..Default::default()
            }),
            "--ncross and --nbranch run from 1 to 256"
        );
        assert_eq!(
            err(Zerocross {
                kmin: 300,
                kmax: -300,
                ..Default::default()
            }),
            "--kmin to --kmax spans too many offsets"
        );
        assert_eq!(
            Zerocross {
                kmin: 6,
                kmax: -6,
                ..Default::default()
            }
            .offsets(),
            (-6, 13)
        );
    }

    #[test]
    fn a_block_is_found_by_name_or_index_as_c_finds_it() {
        assert_eq!(
            block("v", Some("ZZ,RR"), None, 2, 2).unwrap(),
            (0, "ZZ".into())
        );
        assert_eq!(
            block("v", Some("ZZ, RR"), Some("RR"), 2, 2).unwrap(),
            (1, "RR".into())
        );
        assert_eq!(
            block("v", Some("ZZ,RR"), Some("1"), 2, 2).unwrap(),
            (1, "RR".into())
        );
        assert_eq!(
            block("v", Some("self"), None, 1, 1).unwrap(),
            (0, "self".into())
        );
        assert_eq!(block("v", None, None, 3, 3).unwrap(), (0, String::new()));
        assert_eq!(
            block("v", None, Some(" +2"), 3, 3).unwrap(),
            (2, String::new())
        );
        let err = |names, blk, nblk| block("stdin", names, blk, nblk, 1).unwrap_err().to_string();
        assert!(
            err(Some("ZZ,RR"), None, 1)
                .starts_with("stdin names 2 blocks in xcorr_blocks= but holds 1 (n4=1): ")
        );
        assert!(
            err(Some("NN,EE"), None, 2)
                .ends_with("give --block one of those names, or an index from 0 to 1")
        );
        assert_eq!(
            err(Some("self"), Some("ZZ"), 1),
            "--block=ZZ is not among self"
        );
        assert_eq!(
            err(None, Some("x"), 1),
            "--block=x is not among the blocks, which have no names"
        );
        assert_eq!(err(None, Some("5"), 2), "block index 5 outside 2 blocks");
        assert_eq!(err(None, Some("-1"), 2), "block index -1 outside 2 blocks");
    }

    #[test]
    fn a_named_block_decides_its_kernel() {
        assert_eq!(
            kernel_of(true, "RR", "RR", None, None).unwrap(),
            (Kernel::Dj1, Fold::Even, None)
        );
        assert_eq!(
            kernel_of(true, "ZR", "ZR", None, None).unwrap(),
            (Kernel::J1, Fold::Odd, None)
        );
        assert_eq!(
            kernel_of(false, "0", "", Some(Kernel::J1), None).unwrap().1,
            Fold::Odd
        );
        let e = kernel_of(true, "1", "RT", None, None)
            .unwrap_err()
            .to_string();
        assert_eq!(
            e,
            "block 1 (RT) has no diffuse-field kernel: it vanishes in a diffuse field (ADR 0072)"
        );
        let e = kernel_of(true, "1", "RR", Some(Kernel::J0), None)
            .unwrap_err()
            .to_string();
        assert_eq!(e, "block 1 (RR) reads with --kernel=dj1, not --kernel=j0");
        let (_, _, note) = kernel_of(false, "0", "", Some(Kernel::J1), Some(Fold::Even)).unwrap();
        assert_eq!(
            note.as_deref(),
            Some("fold=even does not match kernel=j1: the folded trace cancels the signal")
        );
    }

    #[test]
    fn the_pairs_are_the_programs_order() {
        let xy = [0.0, 0.0, 3.0, 0.0, 0.0, 4.0, 0.0, 4.0];
        let p = Pairs::of(&xy, 0.0, f64::INFINITY, 2.0, pos(0.01)).unwrap();
        assert_eq!(
            (p.master.clone(), p.receiver.clone(), p.same),
            (vec![1, 2, 2, 3, 3], vec![0, 0, 1, 0, 1], 1)
        );
        assert_eq!(p.dist, vec![3.0, 4.0, 5.0, 4.0, 5.0]);
        assert_eq!(p.start, vec![0, 0, 1, 3, 5]);
        assert_eq!(p.table(1, &xy), vec![1.0, 0.0, 3.0, 0.0, 0.0, 0.0]);
        assert_eq!(
            Pairs::of(&xy, 4.5, 4.9, 2.0, pos(0.01))
                .unwrap_err()
                .to_string(),
            "no pair between --dmin and --dmax"
        );
    }

    #[test]
    fn a_pair_too_far_apart_for_velocities_in_float_is_refused_unless_dmax_leaves_it_out() {
        // the first far pair in the program's order is named; r, 2 pi fmax
        // r and r over d1 must each stay below half the largest float, and
        // a hypot that is inf, which the default dmax of inf does not leave
        // out, is refused too
        let far = |i2: usize, i3: usize| {
            format!(
                "stations {i2} and {i3} of --recs are too far apart for velocities in float: their distance r must \
                 keep r, 2 pi --fmax r and r over d1 below half the largest float, about 1.7e38, or a velocity of \
                 the pair is inf; --recs holds x and y in metres, and --dmax leaves out longer pairs (--recs in the \
                 manual)"
            )
        };
        let inf = f64::INFINITY;
        let err = |xy: &[f64], fmax: f64, d1: f64| {
            Pairs::of(xy, 0.0, inf, fmax, pos(d1))
                .unwrap_err()
                .to_string()
        };
        // r = 1e39 m is past the bound itself
        let xy = [0.0, 0.0, 10.0, 0.0, 1e39, 0.0];
        assert_eq!(err(&xy, 2.0, 1.0), far(0, 2));
        let p = Pairs::of(&xy, 0.0, 1e3, 2.0, pos(1.0)).unwrap();
        assert_eq!(
            (p.master, p.receiver, p.dist),
            (vec![1], vec![0], vec![10.0])
        );
        assert_eq!(err(&[1e308, 0.0, -1e308, 0.0], 2.0, 1.0), far(0, 1));
        // r = 1e38 m keeps r and r over d1 = 1 s below the bound, but not
        // 2 pi r at the default fmax of 2 Hz
        let r38 = [0.0, 0.0, 1e38, 0.0];
        assert_eq!(err(&r38, 2.0, 1.0), far(0, 1));
        // r = 1e30 m keeps r and 2 pi fmax r below it, and r over d1 = 1e-9 s
        // is 1e39
        let r30 = [0.0, 0.0, 1e30, 0.0, 5.0, 0.0];
        assert_eq!(err(&r30, 2.0, 1e-9), far(0, 1));
        let p = Pairs::of(&r30, 0.0, 1e3, 2.0, pos(1e-9)).unwrap();
        assert_eq!((p.master, p.dist), (vec![2], vec![5.0]));
        // within all three the pair is taken
        let p = Pairs::of(&r30, 0.0, inf, 2.0, pos(1.0)).unwrap();
        assert_eq!(p.dist, vec![1e30, 5.0, 1e30]);
    }

    #[test]
    fn a_curve_keeps_rising_points_and_marks_the_rest() {
        let dots = [(1.0, 900.0), (0.5, 800.0), (2.0, 850.0), (3.0, 1200.0)];
        let pick = [Some(0), Some(0), Some(0), None];
        let (mut cf, mut cc, mut mask) = ([9.0; 4], [9.0; 4], [false; 4]);
        // one per branch: 1 Hz kept, 0.5 Hz falls back, 2 Hz kept (its slope -50 under 0)
        let dots4: Vec<(f32, f32)> = dots.to_vec();
        let n = curve(
            &dots4,
            &pick,
            1,
            (0.0, 0.0, 0.0),
            &mut cf,
            &mut cc,
            &mut mask,
        );
        assert_eq!(
            (n, cf, cc, mask),
            (
                2,
                [1.0, 2.0, 0.0, 0.0],
                [900.0, 850.0, 0.0, 0.0],
                [false, true, false, false]
            )
        );
    }

    #[test]
    fn a_pair_of_two_spikes_crosses_where_its_cosine_does() {
        // an even pair of spikes j samples from zero lag folds to a spike at j,
        // whose spectrum's real part is cos(2 pi f j dt): crossings at (2k+1)/(4 j dt)
        let (nh, dt, j) = (100usize, 0.01, 10usize);
        let mut x = vec![0.0f32; 2 * nh + 1];
        x[nh + j] = 1.0;
        x[nh - j] = 1.0;
        let z = Zerocross {
            fmin: 1.0,
            fmax: 20.0,
            smin: 0.0,
            ncross: 8,
            nbranch: 3,
            pad: Some(4096),
            ..Default::default()
        };
        let s = Scan::new(
            &z,
            Kernel::J0,
            Fold::Even,
            x.len(),
            -(nh as f64) * dt,
            pos(dt),
            Sides::default(),
        )
        .unwrap();
        let r = 1000.0f32;
        let m = s.master(&x, &[(0, r)]);
        assert_eq!((m.dots.len(), m.crossings, m.kept, m.low), (24, 4, 4, 0));
        for (k, d) in m.dots[..4].iter().enumerate() {
            let want = (2 * k + 1) as f64 / (4.0 * j as f64 * dt);
            assert!((f64::from(d.re) - want).abs() < 0.05, "{k} {d}");
        }
        // every crossing is a dot on every branch at 2 pi f r / z
        for g in 0..3 {
            let d = m.dots[g * 8];
            assert_eq!(d.im, (2.0 * PI * f64::from(d.re)) as f32 * r / s.zeros()[g]);
        }
        assert!(m.dots[4..8].iter().all(|d| d.re == 0.0 && d.im == 0.0));
        assert_eq!(
            summary(1, &m, 0.0),
            "1 pair(s), 4 crossings, 4 kept (no ratio gate)"
        );
    }

    #[test]
    fn a_trace_holding_a_sample_that_is_not_finite_is_left_out_and_counted() {
        // issue #681: the same pair of spikes, beside a copy with one nan and
        // one with an inf; each spoiled pair keeps its place with zeros
        let (nh, dt, j) = (100usize, 0.01, 10usize);
        let n = 2 * nh + 1;
        let mut x = vec![0.0f32; 3 * n];
        for p in 0..3 {
            x[p * n + nh + j] = 1.0;
            x[p * n + nh - j] = 1.0;
        }
        x[n + 3] = f32::NAN;
        x[2 * n + nh] = f32::INFINITY;
        let z = Zerocross {
            fmin: 1.0,
            fmax: 20.0,
            smin: 0.0,
            ncross: 8,
            nbranch: 3,
            pad: Some(4096),
            ..Default::default()
        };
        let s = Scan::new(
            &z,
            Kernel::J0,
            Fold::Even,
            n,
            -(nh as f64) * dt,
            pos(dt),
            Sides::default(),
        )
        .unwrap();
        let m = s.master(&x, &[(0, 1000.0), (1, 1000.0), (2, 1000.0)]);
        assert_eq!((m.dots.len(), m.crossings, m.kept, m.bad), (72, 4, 4, 2));
        assert!(m.dots[..24].iter().any(|d| d.re != 0.0));
        assert!(m.dots[24..].iter().all(|d| d.re == 0.0 && d.im == 0.0));
        assert_eq!(
            bad_note(m.bad),
            "2 trace(s) held a sample that is not finite and were left out"
        );
        let clean = s.master(&x[..n], &[(0, 1000.0)]);
        assert_eq!(clean.dots[..], m.dots[..24]);
        assert_eq!(clean.bad, 0);
    }
}
