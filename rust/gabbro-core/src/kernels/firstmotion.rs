// firstmotion: blast labels for picked events by the first motion of each P
// pick, up or down.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/firstmotion/main.c, and of gb_parse_epoch,
//             gb_same_epoch and gb_ids_differ in src/cli/gbutil.c.
// Algorithm:  the first motion of an explosion after Stein and
//             Wysession (2003), An Introduction to Seismology,
//             Earthquakes, and Earth Structure, Blackwell; the SEG
//             sense of an upward motion after Thigpen, Dalby and
//             Landrum (1975), Geophysics 40:694-699,
//             doi:10.1190/1.1440562.

//! The numbers of `gb firstmotion` (docs/specs/blast-labels-v1.md sect. 2
//! and 3): the first motion of each P pick, from the level and the noise
//! of the samples ahead of it; each event's label from the counts of its
//! picks; and the checks that hold pickphase's tables to their record.
//! Nothing here reads a file.

use crate::axis::snap;
use crate::kernels::quantile::Notes;
use crate::meta::{Meta, parse_int64};
use crate::token;
use crate::{Result, bail};

/// The least noise window, in samples (sect. 2).
pub const NNOISE: usize = 3;

/// The refusal of a missing or bad `--up` (sect. 3).
pub const UP_LINE: &str = "--up must be given: --up=1 when a positive sample is upward ground motion, --up=-1 when \
                           it is downward; \"Which sign is up\" in the manual says how to tell from StationXML, SAC, \
                           the SEG standard or an event of known first motion";

/// The sense `--up` gives, 1 or -1, read as C reads an int; anything
/// else, and nothing, is refused with [`UP_LINE`].
pub fn up(s: Option<&str>) -> Result<i32> {
    match s.and_then(parse_int64) {
        Some(u @ (1 | -1)) => Ok(u as i32),
        _ => bail!("{UP_LINE}"),
    }
}

/// What `gb firstmotion` is asked, besides its files.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Params {
    /// 1 when a positive sample is upward ground motion, -1 when downward
    pub up: i32,
    /// seconds of noise ahead of each pick
    pub before: f64,
    /// seconds searched from each pick on
    pub after: f64,
    /// the departure from the level, in noise, that decides a first motion
    pub snr: f64,
    /// the first motions an event needs to be labelled
    pub nmin: i32,
    /// the fraction of upward first motions a blast needs
    pub frac: f64,
}

impl Params {
    pub const BEFORE: f64 = 0.5;
    pub const AFTER: f64 = 0.02;
    pub const SNR: f64 = 3.0;
    pub const NMIN: i32 = 60;
    pub const FRAC: f64 = 0.78;

    /// The checks of sect. 3, in C's order.
    pub fn check(&self) -> Result<()> {
        let positive = |v: f64| v > 0.0 && v.is_finite();
        if !positive(self.before) || !positive(self.after) {
            bail!(
                "--before={} and --after={} must each be positive and finite",
                token::double(self.before),
                token::double(self.after)
            );
        }
        if !positive(self.snr) {
            bail!(
                "--snr={} must be positive and finite",
                token::double(self.snr)
            );
        }
        if self.nmin < 1 {
            bail!(
                "--nmin={} must be 1 or more, the first motions an event needs",
                self.nmin
            );
        }
        let inside = self.frac > 0.5 && self.frac <= 1.0;
        if !inside {
            bail!(
                "--frac={} must be above 0.5 and at most 1, the fraction of upward first motions a blast needs",
                token::double(self.frac)
            );
        }
        Ok(())
    }
}

/// The samples `len` seconds span at `d1`, in whole samples: a millionth
/// of a sample short counts whole, as stalta counts its window; at most
/// `lim`.
pub fn span(len: f64, d1: f64, lim: usize) -> usize {
    let k = (len / d1 + 1e-6).min(lim as f64).floor();
    if k > 0.0 { k as usize } else { 0 }
}

/// Why a pick has the first motion it has.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Why {
    /// it has one
    #[default]
    Found,
    /// no sample within the search reaches snr times the noise
    NoSample,
    /// a noise window under three samples, or constant
    Noise,
    /// the pick's sample is outside the record
    Outside,
    /// a sample read is nan or inf
    Nan,
}

/// The first motion of the pick at sample `j` of the trace `x` (sect. 2):
/// the level mu is the mean of the `nb` samples before `j` and the noise
/// sigma their rms about it, and the motion the sign of the first of the
/// `na` samples from `j` on whose departure from mu is at least `snr`
/// times sigma, with that departure over sigma. 0 and 0 when there is
/// none, with the reason. Sums in double in order, as C does.
pub fn first_motion(x: &[f64], j: i64, nb: usize, na: usize, snr: f64) -> (i32, f64, Why) {
    let n1 = x.len() as i64;
    if j < 0 || j >= n1 {
        return (0, 0.0, Why::Outside);
    }
    let i0 = (j - nb as i64).max(0);
    if j - i0 < NNOISE as i64 {
        return (0, 0.0, Why::Noise);
    }
    let i1 = (j + na as i64).min(n1) as usize;
    let (i0, j) = (i0 as usize, j as usize);
    let mut s = 0.0;
    for &v in &x[i0..j] {
        if !v.is_finite() {
            return (0, 0.0, Why::Nan);
        }
        s += v;
    }
    let count = (j - i0) as f64;
    let mu = s / count;
    let mut ss = 0.0;
    for &v in &x[i0..j] {
        let dx = v - mu;
        ss += dx * dx;
    }
    let sigma = (ss / count).sqrt();
    if sigma.is_nan() || sigma <= 0.0 {
        return (0, 0.0, Why::Noise);
    }
    let thr = snr * sigma;
    for &v in &x[j..i1] {
        if !v.is_finite() {
            return (0, 0.0, Why::Nan);
        }
        let dx = v - mu;
        if dx.abs() >= thr {
            return (if dx > 0.0 { 1 } else { -1 }, dx.abs() / sigma, Why::Found);
        }
    }
    (0, 0.0, Why::NoSample)
}

// ---- the keys that hold a table to its record ----------------------------------

/// The blanks C's isspace finds.
fn c_space(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | 0x0b | 0x0c | b'\r')
}

/// sscanf's `%<width>d` at `*at` of `b`: blanks skipped, then a sign and
/// digits, `width` characters at most past the blanks, one digit at least.
fn scan_int(b: &[u8], at: &mut usize, width: usize) -> Option<i64> {
    let mut i = *at;
    while b.get(i).copied().is_some_and(c_space) {
        i += 1;
    }
    let (mut used, mut neg) = (0, false);
    if let Some(&c @ (b'+' | b'-')) = b.get(i) {
        neg = c == b'-';
        i += 1;
        used = 1;
    }
    let first = i;
    let mut v: i64 = 0;
    while used < width {
        match b.get(i) {
            Some(&c) if c.is_ascii_digit() => v = 10 * v + i64::from(c - b'0'),
            _ => break,
        }
        i += 1;
        used += 1;
    }
    if i == first {
        return None;
    }
    *at = i;
    Some(if neg { -v } else { v })
}

/// An epoch<i> value, YYYY-MM-DDTHH:MM:SS[.fffffffff]Z (rsf-v1.md), as
/// the whole seconds from 1970 and the nanoseconds past them, read as
/// gb_parse_epoch in src/cli/gbutil.c reads it; None when it is not of
/// that form, a fraction of more than nine digits among them.
pub fn parse_epoch(v: &str) -> Option<(i64, i64)> {
    let b = v.as_bytes();
    let mut at = 0;
    let mut f = [0i64; 6];
    for (k, w) in [4, 2, 2, 2, 2, 2].into_iter().enumerate() {
        f[k] = scan_int(b, &mut at, w)?;
        if let Some(&sep) = b"--T::".get(k) {
            if b.get(at) != Some(&sep) {
                return None;
            }
            at += 1;
        }
    }
    if at != 19 {
        return None;
    }
    let [y, mo, d, h, mi, se] = f;
    let mut rest = &b[at..];
    let (mut ns, mut nd) = (0i64, 0);
    if let Some((b'.', tail)) = rest.split_first() {
        rest = tail;
        while let Some((&c, tail)) = rest.split_first() {
            if !c.is_ascii_digit() {
                break;
            }
            if nd >= 9 {
                return None;
            }
            ns = 10 * ns + i64::from(c - b'0');
            nd += 1;
            rest = tail;
        }
    }
    if rest != b"Z"
        || !(1..=12).contains(&mo)
        || !(1..=31).contains(&d)
        || h > 23
        || mi > 59
        || se > 60
    {
        return None;
    }
    for _ in nd..9 {
        ns *= 10;
    }
    let yy = y - i64::from(mo <= 2);
    let era = (if yy >= 0 { yy } else { yy - 399 }) / 400;
    let yoe = yy - era * 400;
    let doy = (153 * (mo + if mo > 2 { -3 } else { 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let days = era * 146097 + doe - 719468;
    Some((days * 86400 + h * 3600 + mi * 60 + se, ns))
}

/// Whether two epoch<i> values name one instant, so .12 and .120 are
/// one; where either is not of the form, whether the two texts are the
/// same (gb_same_epoch).
pub fn same_epoch(a: &str, b: &str) -> bool {
    match (parse_epoch(a), parse_epoch(b)) {
        (Some(x), Some(y)) => x == y,
        _ => a == b,
    }
}

/// `s` cut to the 63 bytes C's buffer of an id holds.
fn id_text(s: &str) -> String {
    let mut n = s.len().min(63);
    while !s.is_char_boundary(n) {
        n -= 1;
    }
    s[..n].to_string()
}

/// The first index at which two comma lists of ids differ, a record's
/// mseed_ids and a table's record_mseed_ids, with the id of each there,
/// an empty one past the end of its list; None when they agree. A list
/// that is not there holds no id (gb_ids_differ).
pub fn ids_differ(a: Option<&str>, b: Option<&str>) -> Option<(usize, String, String)> {
    fn head(s: Option<&str>) -> &str {
        s.map_or("", |s| &s[..s.find(',').unwrap_or(s.len())])
    }
    // past the comma that ends the head, or none when no comma does
    fn next<'a>(s: Option<&'a str>, h: &str) -> Option<&'a str> {
        s.and_then(|s| s.get(h.len() + 1..))
    }
    let (mut a, mut b) = (a, b);
    let mut idx = 0;
    loop {
        if a.is_none() && b.is_none() {
            return None;
        }
        let (ha, hb) = (head(a), head(b));
        if a.is_none() || b.is_none() || ha != hb {
            return Some((idx, id_text(ha), id_text(hb)));
        }
        (a, b) = (next(a, ha), next(b, hb));
        idx += 1;
    }
}

/// The text of a header key, if the header binds it.
pub fn text(m: &Meta, key: &str) -> Option<String> {
    m.get(key).map(ToString::to_string)
}

/// The table `t` of `--name` held to its record, as pickphase holds
/// trig= (phase-picking-v1.md sect. 2): a record_epoch1 that names
/// another instant than the record's `epoch` (its epoch1), or a
/// record_mseed_ids other than its `ids` (its mseed_ids), is refused,
/// both named. Where only one of the two binds the instant (`times`) or
/// names the stations (`stations`), a line in `notes` says it is not
/// checked, in C's words.
pub fn hold(
    t: &Meta,
    name: &str,
    epoch: Option<&str>,
    ids: Option<&str>,
    times: bool,
    stations: bool,
    notes: &Notes,
) -> Result<()> {
    let tepoch = text(t, "record_epoch1");
    let tids = text(t, "record_mseed_ids");
    if let (Some(te), Some(e)) = (tepoch.as_deref(), epoch)
        && !same_epoch(te, e)
    {
        bail!(
            "--{name} was made on a record whose epoch1 is {te}, and this record's is {e}, so its times would give \
             wrong first motions"
        );
    }
    if times && tepoch.is_none() && epoch.is_some() {
        notes.say(format!(
            "the record has epoch1 and {name}= no record_epoch1, so whether {name}= was made on this record's times \
             is not checked"
        ));
    }
    if times && tepoch.is_some() && epoch.is_none() {
        notes.say(format!(
            "{name}= has record_epoch1 and the record no epoch1, so whether {name}= was made on this record's times \
             is not checked"
        ));
    }
    if let (Some(ti), Some(i)) = (tids.as_deref(), ids)
        && let Some((at, i1, i2)) = ids_differ(Some(ti), Some(i))
    {
        let none = |s: String| if s.is_empty() { "none".to_string() } else { s };
        bail!(
            "--{name} was made on stations in another order than this record's: trace {at} is {} in its \
             record_mseed_ids and {} in the record's mseed_ids, so its first motions would be read at the wrong \
             stations",
            none(i1),
            none(i2)
        );
    }
    if stations && tids.is_none() && ids.is_some() {
        notes.say(format!(
            "the record has mseed_ids and {name}= no record_mseed_ids, so the station order of {name}= is not checked"
        ));
    }
    if stations && tids.is_some() && ids.is_none() {
        notes.say(format!(
            "{name}= has record_mseed_ids and the record no mseed_ids, so the station order of {name}= is not checked"
        ));
    }
    Ok(())
}

// ---- the tables ------------------------------------------------------------------

/// A whole number of a table, at least 0 and below `lim`.
fn whole(v: f64, lim: f64) -> bool {
    v >= 0.0 && v < lim && v == v.floor()
}

/// The rows of `--events` (event, start, picks) against the record of
/// `n1` samples from `o1` at `d1`: every value finite, every event a
/// whole number, and every start a time the record holds. The first
/// row that fails is refused, named.
pub fn check_events(ev: &[f64], o1: f64, d1: f64, n1: usize) -> Result<()> {
    let lo = o1 - 0.5 * d1;
    let hi = o1 + (n1 as f64 - 0.5) * d1;
    for (r, t) in ev.as_chunks::<3>().0.iter().enumerate() {
        if t.iter().any(|v| !v.is_finite()) {
            bail!("--events holds a value that is nan or inf, in row {r}");
        }
        if !whole(t[0], 2147483647.0) {
            bail!(
                "--events row {r} names event {}, not a whole number of 0 or more",
                token::double(t[0])
            );
        }
        if t[1] < lo || t[1] > hi {
            bail!(
                "--events row {r} starts at {}, which the record does not hold: its axis 1 runs from {} to {}",
                token::double(t[1]),
                token::double(o1),
                token::double(snap(o1 + (n1 as f64 - 1.0) * d1))
            );
        }
    }
    Ok(())
}

/// The P picks of pickphase's table grouped by station, so each trace is
/// read once, and where each one's sample is.
#[derive(Debug, Clone)]
pub struct Picks {
    events: Vec<f64>,
    picks: Vec<f64>,
    /// the P picks of station s are bysta[first[s]..first[s + 1]]
    first: Vec<usize>,
    bysta: Vec<usize>,
    /// the P picks (phase 0)
    pub np0: usize,
    /// the picks of other phases, passed over
    pub nother: usize,
    /// the record's traces
    pub ntr: usize,
    o1: f64,
    d1: f64,
    nb: usize,
    na: usize,
    snr: f64,
    up: i32,
}

/// Each pick's first motion (times up=), the magnitude of its departure
/// over the noise, and why it has it.
#[derive(Debug, Clone)]
pub struct Motions {
    motion: Vec<i32>,
    ratio: Vec<f64>,
    why: Vec<Why>,
}

/// The labels of the events, n1 = 6 (event, start, label, up, down,
/// frac), the first motions of the P picks, n1 = 4 (event, station,
/// motion, ratio), and the counts the summary gives.
#[derive(Debug, Clone, Default)]
pub struct Labels {
    pub rows: Vec<f64>,
    pub pol: Vec<f64>,
    nev: usize,
    np0: usize,
    nother: usize,
    nblast: usize,
    nnot: usize,
    nunk: usize,
    nup: i64,
    ndown: i64,
    /// the P picks with no first motion, by why: no sample, noise,
    /// outside, nan
    none: [usize; 4],
}

impl Picks {
    /// The picks `pk` (event, station, phase, time after the event's
    /// start, unc) of the events `ev` (event, start, picks), on a record
    /// of `ntr` traces whose axis 1 is `o1` and `d1`, read with `nb`
    /// samples of noise and `na` searched. Every value of the picks is
    /// checked finite, every event a row of `ev` and every station a
    /// trace; the first row that fails is refused, named.
    #[allow(
        clippy::too_many_arguments,
        reason = "the record's axis and the counts its samples give"
    )]
    pub fn new(
        ev: Vec<f64>,
        pk: Vec<f64>,
        ntr: usize,
        o1: f64,
        d1: f64,
        nb: usize,
        na: usize,
        p: &Params,
    ) -> Result<Picks> {
        let nev = ev.len() / 3;
        let (mut np0, mut nother) = (0, 0);
        for (r, t) in pk.as_chunks::<5>().0.iter().enumerate() {
            if t.iter().any(|v| !v.is_finite()) {
                bail!("--picks holds a value that is nan or inf, in row {r}");
            }
            if !whole(t[0], nev as f64) {
                bail!(
                    "--picks row {r} names event {}, not a row of the {nev} of --events",
                    token::double(t[0])
                );
            }
            if !whole(t[1], ntr as f64) {
                bail!(
                    "--picks row {r} names station {}, not a trace of the {ntr} of the record",
                    token::double(t[1])
                );
            }
            if t[2] == 0.0 {
                np0 += 1;
            } else {
                nother += 1;
            }
        }
        // a counting sort of the P picks by station
        let mut first = vec![0usize; ntr + 1];
        for t in pk.as_chunks::<5>().0.iter().filter(|t| t[2] == 0.0) {
            first[t[1] as usize + 1] += 1;
        }
        let mut sum = 0;
        for f in first.iter_mut() {
            sum += *f;
            *f = sum;
        }
        let mut at = first.clone();
        let mut bysta = vec![0usize; np0];
        for (r, t) in pk
            .as_chunks::<5>()
            .0
            .iter()
            .enumerate()
            .filter(|(_, t)| t[2] == 0.0)
        {
            let s = t[1] as usize;
            bysta[at[s]] = r;
            at[s] += 1;
        }
        Ok(Picks {
            events: ev,
            picks: pk,
            first,
            bysta,
            np0,
            nother,
            ntr,
            o1,
            d1,
            nb,
            na,
            snr: p.snr,
            up: p.up,
        })
    }

    /// The events.
    pub fn nev(&self) -> usize {
        self.events.len() / 3
    }

    /// Room for every pick's first motion, none found yet.
    pub fn motions(&self) -> Motions {
        let np = self.picks.len() / 5;
        Motions {
            motion: vec![0; np],
            ratio: vec![0.0; np],
            why: vec![Why::Found; np],
        }
    }

    /// The first motion of every P pick on trace `tr`, whose samples are
    /// `x`: its time on axis 1 is its event's start plus its time, and
    /// its sample the nearest, half away from zero.
    pub fn trace(&self, tr: usize, x: &[f64], m: &mut Motions) {
        for &row in &self.bysta[self.first[tr]..self.first[tr + 1]] {
            let p = &self.picks[5 * row..5 * row + 5];
            let tp = self.events[3 * p[0] as usize + 1] + p[3];
            let at = (tp - self.o1) / self.d1;
            let near = at > -(self.nb as f64) - 2.0 && at < x.len() as f64 + 2.0;
            if !near {
                m.why[row] = Why::Outside;
                continue;
            }
            let (mo, ratio, why) = first_motion(x, at.round() as i64, self.nb, self.na, self.snr);
            m.motion[row] = self.up * mo;
            m.ratio[row] = ratio;
            m.why[row] = why;
        }
    }

    /// Each event's label from the first motions of its P picks (sect.
    /// 2): with fewer than `nmin` it is unknown (-1), otherwise a blast
    /// (1) where the fraction upward is `frac` or more and not one (0)
    /// below; frac is nan where none has a first motion.
    pub fn labels(&self, m: &Motions, nmin: i32, frac: f64) -> Labels {
        let nev = self.nev();
        let (mut nup, mut ndown) = (vec![0i64; nev], vec![0i64; nev]);
        let mut lab = Labels {
            nev,
            np0: self.np0,
            nother: self.nother,
            ..Labels::default()
        };
        lab.pol.reserve(4 * self.np0);
        for (r, t) in self
            .picks
            .as_chunks::<5>()
            .0
            .iter()
            .enumerate()
            .filter(|(_, t)| t[2] == 0.0)
        {
            let k = t[0] as usize;
            match (m.motion[r], m.why[r]) {
                (1, _) => nup[k] += 1,
                (-1, _) => ndown[k] += 1,
                (_, Why::NoSample) => lab.none[0] += 1,
                (_, Why::Noise) => lab.none[1] += 1,
                (_, Why::Outside) => lab.none[2] += 1,
                (_, Why::Nan) => lab.none[3] += 1,
                (_, Why::Found) => {}
            }
            lab.pol
                .extend([t[0], t[1], f64::from(m.motion[r]), m.ratio[r]]);
        }
        lab.rows.reserve(6 * nev);
        for (k, (&u, &d)) in nup.iter().zip(&ndown).enumerate() {
            let n = u + d;
            let f = if n > 0 { u as f64 / n as f64 } else { f64::NAN };
            let label = if n < i64::from(nmin) {
                -1.0
            } else if f >= frac {
                1.0
            } else {
                0.0
            };
            lab.rows.extend([
                k as f64,
                self.events[3 * k + 1],
                label,
                u as f64,
                d as f64,
                f,
            ]);
            lab.nup += u;
            lab.ndown += d;
            if label > 0.0 {
                lab.nblast += 1;
            } else if label == 0.0 {
                lab.nnot += 1;
            } else {
                lab.nunk += 1;
            }
        }
        lab
    }
}

impl Labels {
    /// The line the run ends with, `secs` its time, in C's words.
    pub fn summary(&self, secs: f64) -> String {
        let s = |n: usize| if n == 1 { "" } else { "s" };
        format!(
            "{} event{} labelled, {} blast{}, {} not {} and {} unknown; {} of {} P picks with a first motion, {} up \
             and {} down, and of the rest {} with no sample at snr= times the noise, {} with a noise window under \
             three samples or constant, {} outside the record and {} at a sample that is nan or inf; {} pick{} of \
             other phases passed over, {secs:.1} s",
            self.nev,
            s(self.nev),
            self.nblast,
            s(self.nblast),
            self.nnot,
            if self.nnot == 1 { "a blast" } else { "blasts" },
            self.nunk,
            self.nup + self.ndown,
            self.np0,
            self.nup,
            self.ndown,
            self.none[0],
            self.none[1],
            self.none[2],
            self.none[3],
            self.nother,
            s(self.nother)
        )
    }
}

/// The header of a table of `n1` columns and `n2` rows, axes unit and
/// without label, its columns named under `key`, with record_epoch1 and
/// record_mseed_ids when an input binds them (pickphase's tables).
pub fn table_meta(
    n1: usize,
    n2: usize,
    key: &str,
    cols: &str,
    epoch: Option<&str>,
    ids: Option<&str>,
) -> Result<Meta> {
    let mut m = Meta::of_shape(&[n1, n2]);
    m.set(key, cols)?;
    if let Some(e) = epoch {
        m.set("record_epoch1", e)?;
    }
    if let Some(i) = ids {
        m.set("record_mseed_ids", i)?;
    }
    Ok(m)
}

#[cfg(test)]
mod tests {
    use super::*;

    const P: Params = Params {
        up: 1,
        before: 0.5,
        after: 0.02,
        snr: 3.0,
        nmin: 1,
        frac: 0.78,
    };

    #[test]
    fn up_is_one_or_minus_one_and_nothing_else() {
        assert_eq!((up(Some("1")).unwrap(), up(Some("-1")).unwrap()), (1, -1));
        for bad in [
            None,
            Some("2"),
            Some("0"),
            Some("-2"),
            Some("x"),
            Some("1.5"),
            Some("+1"),
            Some(""),
        ] {
            assert_eq!(up(bad).unwrap_err().to_string(), UP_LINE, "{bad:?}");
        }
    }

    #[test]
    fn the_parameters_are_checked_in_c_order() {
        assert!(P.check().is_ok());
        let e = |p: Params| p.check().unwrap_err().to_string();
        assert_eq!(
            e(Params {
                before: f64::NAN,
                ..P
            }),
            "--before=nan and --after=0.02 must each be positive and finite"
        );
        assert_eq!(
            e(Params {
                after: -0.05,
                snr: 0.0,
                ..P
            }),
            "--before=0.5 and --after=-0.05 must each be positive and finite"
        );
        assert_eq!(
            e(Params {
                snr: f64::INFINITY,
                ..P
            }),
            "--snr=inf must be positive and finite"
        );
        assert!(e(Params { nmin: 0, ..P }).starts_with("--nmin=0 must be 1 or more"));
        for frac in [0.5, 1.01, f64::NAN, 0.0] {
            assert!(
                e(Params { frac, ..P }).contains("must be above 0.5 and at most 1"),
                "{frac}"
            );
        }
        assert!(Params { frac: 1.0, ..P }.check().is_ok());
    }

    #[test]
    fn a_span_counts_a_sample_a_millionth_short_and_stops_at_its_limit() {
        assert_eq!(span(0.5, 0.002, 4001), 250);
        assert_eq!(span(0.0019, 0.002, 4001), 0);
        assert_eq!(span(0.006 - 1e-12, 0.002, 4001), 3);
        assert_eq!(span(100.0, 0.002, 11), 11);
    }

    #[test]
    fn a_first_motion_is_the_first_departure_of_snr_noises_from_the_level() {
        // noise of rms 1 about a level of 10, then a dip and a rise
        let mut x = vec![9.0, 11.0, 9.0, 11.0, 9.0, 11.0, 9.0, 11.0];
        x.extend([10.5, 6.0, 20.0]);
        assert_eq!(first_motion(&x, 8, 8, 3, 3.0), (-1, 4.0, Why::Found));
        assert_eq!(first_motion(&x, 8, 8, 3, 5.0), (1, 10.0, Why::Found));
        assert_eq!(first_motion(&x, 8, 8, 1, 3.0), (0, 0.0, Why::NoSample));
        assert_eq!(first_motion(&x, 2, 8, 3, 3.0), (0, 0.0, Why::Noise));
        assert_eq!(first_motion(&x, -1, 8, 3, 3.0), (0, 0.0, Why::Outside));
        assert_eq!(first_motion(&x, 11, 8, 3, 3.0), (0, 0.0, Why::Outside));
        assert_eq!(first_motion(&[1.0; 6], 4, 4, 1, 3.0), (0, 0.0, Why::Noise));
        let mut y = x.clone();
        y[1] = f64::NAN;
        assert_eq!(first_motion(&y, 8, 8, 3, 3.0), (0, 0.0, Why::Nan));
        y = x.clone();
        y[9] = f64::INFINITY;
        assert_eq!(first_motion(&y, 8, 8, 3, 3.0), (0, 0.0, Why::Nan));
        // the sense turns with the samples, to the bit
        let neg: Vec<f64> = x.iter().map(|v| -v).collect();
        assert_eq!(first_motion(&neg, 8, 8, 3, 3.0), (1, 4.0, Why::Found));
    }

    #[test]
    fn an_epoch_reads_as_c_reads_it() {
        assert!(same_epoch(
            "2013-03-01T06:00:00.12Z",
            "2013-03-01T06:00:00.120Z"
        ));
        assert!(!same_epoch(
            "2013-03-01T06:00:00.12Z",
            "2013-03-01T07:00:00.12Z"
        ));
        assert_eq!(parse_epoch("1970-01-01T00:00:00Z"), Some((0, 0)));
        assert_eq!(
            parse_epoch("1970-01-02T00:00:01.5Z"),
            Some((86401, 500_000_000))
        );
        assert_eq!(parse_epoch("1969-12-31T23:59:59Z"), Some((-1, 0)));
        assert_eq!(parse_epoch("2000-03-01T00:00:00Z"), Some((951868800, 0)));
        // the day past a month's end is the next month's, as C counts it
        assert_eq!(
            parse_epoch("2013-02-31T00:00:00Z"),
            parse_epoch("2013-03-03T00:00:00Z")
        );
        for bad in [
            "2013-03-01T06:00:00",
            "2013-03-01T06:00:00.1234567890Z",
            "2013-3-01T06:00:00Z",
            "2013-13-01T06:00:00Z",
            "2013-03-01T24:00:00Z",
            "2013-03-01 06:00:00Z",
            "2013-03-01T06:00:00ZZ",
            "t1",
        ] {
            assert_eq!(parse_epoch(bad), None, "{bad}");
        }
        // texts not of the form are one when they are the same
        assert!(same_epoch("t1", "t1") && !same_epoch("t1", "t2"));
    }

    #[test]
    fn ids_differ_at_the_first_index_that_differs() {
        assert_eq!(ids_differ(Some("A,B,C"), Some("A,B,C")), None);
        assert_eq!(
            ids_differ(Some("A,C,B"), Some("A,B,C")),
            Some((1, "C".into(), "B".into()))
        );
        assert_eq!(
            ids_differ(Some("A,B"), Some("A,B,C")),
            Some((2, String::new(), "C".into()))
        );
        assert_eq!(ids_differ(None, None), None);
    }

    #[test]
    fn a_table_is_held_to_its_record() {
        let notes = Notes::default();
        let mut t = Meta::of_shape(&[3, 1]);
        hold(
            &t,
            "events",
            Some("2013-03-01T06:00:00Z"),
            None,
            true,
            false,
            &notes,
        )
        .unwrap();
        assert_eq!(
            notes.take(),
            [
                "the record has epoch1 and events= no record_epoch1, so whether events= was made \
                                   on this record's times is not checked"
            ]
        );
        t.set("record_epoch1", "2013-03-01T06:00:00.000Z").unwrap();
        t.set("record_mseed_ids", "X.A,X.C,X.B").unwrap();
        hold(
            &t,
            "events",
            Some("2013-03-01T06:00:00Z"),
            None,
            true,
            false,
            &notes,
        )
        .unwrap();
        assert!(notes.take().is_empty());
        let e = hold(&t, "picks", None, Some("X.A,X.B,X.C"), false, true, &notes)
            .unwrap_err()
            .to_string();
        assert_eq!(
            e,
            "--picks was made on stations in another order than this record's: trace 1 is X.C in its \
                       record_mseed_ids and X.B in the record's mseed_ids, so its first motions would be read at \
                       the wrong stations"
        );
        let e = hold(
            &t,
            "events",
            Some("2013-03-01T07:00:00Z"),
            None,
            true,
            false,
            &notes,
        )
        .unwrap_err()
        .to_string();
        assert!(
            e.starts_with("--events was made on a record whose epoch1 is 2013-03-01T06:00:00.000Z"),
            "{e}"
        );
    }

    #[test]
    fn the_rows_of_the_tables_are_checked_and_the_labels_counted() {
        let ev = vec![0.0, 1.0, 2.0, 5.0, 1.5, 1.0];
        assert!(check_events(&ev, 0.0, 0.01, 300).is_ok());
        let e = check_events(&[0.0, 9.0, 4.0], 0.0, 0.002, 2000)
            .unwrap_err()
            .to_string();
        assert_eq!(
            e,
            "--events row 0 starts at 9, which the record does not hold: its axis 1 runs from 0 to 3.998"
        );
        let e = check_events(&[0.5, 1.0, 4.0], 0.0, 0.002, 2000)
            .unwrap_err()
            .to_string();
        assert_eq!(
            e,
            "--events row 0 names event 0.5, not a whole number of 0 or more"
        );
        let bad = |pk: Vec<f64>| {
            Picks::new(ev.clone(), pk, 2, 0.0, 0.01, 10, 2, &P)
                .unwrap_err()
                .to_string()
        };
        assert_eq!(
            bad(vec![2.0, 0.0, 0.0, 0.0, 0.05]),
            "--picks row 0 names event 2, not a row of the 2 of --events"
        );
        assert_eq!(
            bad(vec![0.0, 2.0, 0.0, 0.0, 0.05]),
            "--picks row 0 names station 2, not a trace of the 2 of the record"
        );
        assert_eq!(
            bad(vec![0.0, 0.0, 0.0, f64::NAN, 0.05]),
            "--picks holds a value that is nan or inf, in row 0"
        );

        // two stations, a rise at sample 100 on station 0 and a dip on 1;
        // a pick of phase 1, and one past the record's end
        let noise = |k: usize| if k.is_multiple_of(2) { -1.0 } else { 1.0 };
        let mut x0: Vec<f64> = (0..300).map(noise).collect();
        let mut x1 = x0.clone();
        x0[100] = 10.0;
        x1[100] = -10.0;
        let pk = vec![
            0.0, 1.0, 0.0, 0.0, 0.05, //
            0.0, 0.0, 0.0, 0.0, 0.05, //
            0.0, 0.0, 1.0, 0.1, 0.05, //
            1.0, 1.0, 0.0, 9.0, 0.05,
        ];
        let p = Picks::new(ev, pk, 2, 0.0, 0.01, 10, 2, &P).unwrap();
        assert_eq!((p.np0, p.nother, p.nev()), (3, 1, 2));
        let mut m = p.motions();
        p.trace(0, &x0, &mut m);
        p.trace(1, &x1, &mut m);
        let lab = p.labels(&m, 2, 0.78);
        assert_eq!(
            lab.pol,
            [
                0.0, 1.0, -1.0, 10.0, 0.0, 0.0, 1.0, 10.0, 1.0, 1.0, 0.0, 0.0
            ]
        );
        assert_eq!(lab.rows[..5], [0.0, 1.0, 0.0, 1.0, 1.0]);
        assert_eq!(lab.rows[5], 0.5);
        assert_eq!(lab.rows[6..11], [1.0, 1.5, -1.0, 0.0, 0.0]);
        assert!(lab.rows[11].is_nan());
        assert!(lab.summary(0.04).starts_with(
            "2 events labelled, 0 blasts, 1 not a blast and 1 unknown; 2 of 3 P picks with a first motion, 1 up and \
             1 down, and of the rest 0 with no sample at snr= times the noise, 0 with a noise window under three \
             samples or constant, 1 outside the record and 0 at a sample that is nan or inf; 1 pick of other phases \
             passed over, 0.0 s"
        ));
        let m = table_meta(
            4,
            3,
            "firstmotion_polcolumns",
            "event,station,motion,ratio",
            None,
            Some("X.A"),
        )
        .unwrap();
        assert_eq!(
            (
                m.counts(),
                text(&m, "record_mseed_ids"),
                text(&m, "record_epoch1")
            ),
            (vec![4, 3], Some("X.A".into()), None)
        );
    }
}
