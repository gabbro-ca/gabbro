// nmo: normal moveout correction of a CMP gather, and inmo, its inverse.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/nmo/main.c and tools/inmo/main.c.

use rayon::prelude::*;

use crate::axis::snap_sum;
use crate::token;
use crate::{Positive, Real};

/// The moveout of a gather: its time axis, the rms velocity at each
/// zero-offset time, and the offset of each of its traces, o2 + j d2 or
/// the values of `--x`. Every gather of the input (axes 3 and up) has
/// the same.
#[derive(Debug, Clone, PartialEq)]
pub struct Moveout {
    pub n1: usize,
    pub o1: f64,
    pub d1: Positive,
    /// one positive velocity per time sample
    pub vel: Vec<f64>,
    pub n2: usize,
    pub o2: f64,
    pub d2: f64,
    /// one offset per trace in place of o2 + j d2
    pub x: Option<Vec<f64>>,
}

/// One offset's moveout map t(t0) on the time grid; its turn, the last
/// sample of its minimum (0 when the map rises from its first sample);
/// and the samples kept, those whose moveout time lies below that of
/// every deeper sample, the last always.
pub struct Map {
    pub t: Vec<f64>,
    pub turn: usize,
    pub kept: Vec<bool>,
}

impl Moveout {
    /// The zero-offset time of sample `i`.
    pub fn t0(&self, i: usize) -> f64 {
        self.o1 + i as f64 * self.d1.get()
    }

    /// The offset of trace `j` of a gather.
    pub fn offset(&self, j: usize) -> f64 {
        match &self.x {
            Some(x) => x[j],
            None => self.o2 + j as f64 * self.d2,
        }
    }

    /// The offset of trace `j` for a message: the value of `--x`, or
    /// o2 + j d2 as the header formatter would print it.
    pub fn shown(&self, j: usize) -> f64 {
        match &self.x {
            Some(x) => x[j],
            None => snap_sum(self.o2, j as f64 * self.d2),
        }
    }

    /// The moveout map of trace `j`, its turn and the samples kept.
    pub fn map(&self, j: usize) -> Map {
        let n1 = self.n1;
        let x = self.offset(j);
        let mut t = vec![0.0; n1];
        for (i, (ti, &vel)) in t.iter_mut().zip(&self.vel[..n1]).enumerate() {
            let t0 = self.t0(i);
            let xv = x / vel;
            *ti = (t0 * t0 + xv * xv).sqrt();
        }
        // the turn: the last sample not above the lowest time before it
        // (after a NaN, every later sample is)
        let (mut turn, mut low) = (0, t[0]);
        for (i, &ti) in t.iter().enumerate() {
            if ti.partial_cmp(&low) != Some(std::cmp::Ordering::Greater) {
                (turn, low) = (i, ti);
            }
        }
        let mut kept = vec![false; n1];
        kept[n1 - 1] = true;
        let mut low = t[n1 - 1];
        for (k, &ti) in kept[..n1 - 1].iter_mut().zip(&t[..n1 - 1]).rev() {
            *k = ti < low;
            if *k {
                low = ti;
            }
        }
        Map { t, turn, kept }
    }
}

/// A moveout one way or the other, as a step runs it on whole gathers.
pub trait Correction: Send + Sync {
    /// The gather's moveout.
    fn moveout(&self) -> &Moveout;
    /// The gathers of `inp`, n2 traces of n1 samples each, into `out`.
    fn apply<T: Real, U: Real>(&self, inp: &[T], out: &mut [U]);
    /// The lines the tool says of `nrest` gathers.
    fn notes(&self, nrest: usize) -> Vec<String>;
}

/// "sample" or "samples", for a count.
fn samples(n: u64) -> &'static str {
    if n == 1 { "sample" } else { "samples" }
}

/// The end of a line that names the longest band: `wide` samples from
/// sample `iwide` of the trace at offset `at`.
pub fn band_place(mo: &Moveout, wide: usize, iwide: usize, at: f64) -> String {
    let b1 = token::double(snap_sum(mo.o1, iwide as f64 * mo.d1.get()));
    if wide == 1 {
        format!("at zero-offset time {b1} at offset {}", token::double(at))
    } else {
        let b2 = token::double(snap_sum(mo.o1, (iwide + wide - 1) as f64 * mo.d1.get()));
        format!(
            "from zero-offset time {b1} to {b2} at offset {}",
            token::double(at)
        )
    }
}

/// Normal moveout: each output sample at zero-offset time t0 is read
/// from the input at t = sqrt(t0^2 + (x / v(t0))^2), linearly
/// interpolated, zero past the end of the trace and, under a stretch
/// mute above 1 (0 for none), where t exceeds `stretch` t0.
#[derive(Debug, Clone, PartialEq)]
pub struct Nmo {
    pub mo: Moveout,
    pub stretch: f64,
}

impl Nmo {
    /// Whether the sample at zero-offset time sample `i` and moveout time
    /// `t` is zeroed: muted, or past the end of the trace.
    fn gone(&self, i: usize, t: f64) -> bool {
        let mo = &self.mo;
        (self.stretch != 0.0 && t > self.stretch * mo.t0(i))
            || (t - mo.o1) / mo.d1.get() > (mo.n1 - 1) as f64
    }

    /// The gathers of `inp`, n2 traces of n1 samples each, corrected into
    /// `out`. The arithmetic is double for either type, in the C tool's
    /// order, and a float output takes each value narrowed once.
    ///
    /// # Panics
    ///
    /// If `inp` holds a partial gather, or `out` is not of its length.
    pub fn apply<T: Real, U: Real>(&self, inp: &[T], out: &mut [U]) {
        let mo = &self.mo;
        let n1 = mo.n1;
        assert!(inp.len().is_multiple_of(n1 * mo.n2), "a partial gather");
        assert_eq!(
            out.len(),
            inp.len(),
            "an output of another length than the input"
        );
        out.par_chunks_exact_mut(n1)
            .zip(inp.par_chunks_exact(n1))
            .enumerate()
            .for_each(|(tr, (o, g))| {
                let x = mo.offset(tr % mo.n2);
                for (i, (oi, &vel)) in o.iter_mut().zip(&mo.vel[..n1]).enumerate() {
                    let t0 = mo.t0(i);
                    let xv = x / vel;
                    let t = (t0 * t0 + xv * xv).sqrt();
                    if self.stretch != 0.0 && t > self.stretch * t0 {
                        *oi = U::zero();
                        continue;
                    }
                    let mut p = (t - mo.o1) / mo.d1.get();
                    if p > (n1 - 1) as f64 {
                        *oi = U::zero();
                        continue;
                    }
                    if p < 0.0 {
                        p = 0.0;
                    }
                    let k = (p as usize).min(n1 - 2);
                    let f = p - k as f64;
                    let (a, b): (f64, f64) = (g[k].as_(), g[k + 1].as_());
                    *oi = U::of_f64((1.0 - f) * a + f * b);
                }
            });
    }

    /// The lines the tool says of `nrest` gathers, none, one or both:
    /// the input times of the folded corner before the turn of the map
    /// it writes twice (issue 259), and those of the bands before each
    /// place the map turns back past its minimum (issue 440), each less
    /// the samples the mute or the end of the trace zeroes.
    pub fn notes(&self, nrest: usize) -> Vec<String> {
        let mo = &self.mo;
        let nrest = nrest as u64;
        let (mut nturn, mut ncorn, mut ideep, mut jdeep) = (0usize, 0u64, 0usize, 0usize);
        let (mut nback, mut nband) = (0usize, 0u64);
        let (mut wide, mut iwide, mut jwide) = (0usize, 0usize, 0usize);
        for j in 0..mo.n2 {
            let m = mo.map(j);
            let nc = (0..m.turn).filter(|&i| !self.gone(i, m.t[i])).count() as u64;
            if nc > 0 {
                nturn += 1;
                ncorn += nrest * nc;
                if m.turn > ideep {
                    ideep = m.turn;
                    jdeep = j;
                }
            }
            let (mut nb, mut run) = (0u64, 0usize);
            let after = m.kept.iter().zip(&m.t).enumerate().skip(m.turn + 1);
            for (i, (&kept, &t)) in after {
                if kept || self.gone(i, t) {
                    run = 0;
                    continue;
                }
                nb += 1;
                run += 1;
                if run > wide {
                    wide = run;
                    iwide = i + 1 - run;
                    jwide = j;
                }
            }
            if nb > 0 {
                nback += 1;
                nband += nrest * nb;
            }
        }
        let mut lines = Vec::new();
        if nturn > 0 {
            // the offset --x gives when it gives them, as main's #594 has it
            lines.push(format!(
                "wrote twice the input times of {ncorn} {} before the turn of the moveout map, which folds at \
                 {nturn} of {} offsets, up to zero-offset time {} at offset {}",
                samples(ncorn),
                mo.n2,
                token::double(snap_sum(mo.o1, ideep as f64 * mo.d1.get())),
                token::double(mo.shown(jdeep))
            ));
        }
        if nback > 0 {
            lines.push(format!(
                "wrote twice the input times of {nband} {} before the moveout map turns back past its minimum, \
                 which it does at {nback} of {} offsets, at most {wide} in a row, {}",
                samples(nband),
                mo.n2,
                band_place(mo, wide, iwide, mo.shown(jwide))
            ));
        }
        lines
    }
}

impl Correction for Nmo {
    fn moveout(&self) -> &Moveout {
        &self.mo
    }

    fn apply<T: Real, U: Real>(&self, inp: &[T], out: &mut [U]) {
        Nmo::apply(self, inp, out)
    }

    fn notes(&self, nrest: usize) -> Vec<String> {
        Nmo::notes(self, nrest)
    }
}

/// Inverse moveout under the same velocity: an event flat at t0 goes
/// back on its hyperbola. Each output time t is found on the map t(t0)
/// of the trace's offset, inverted on the grid from its turn on, and
/// the input interpolated linearly there; before the turn's moveout time
/// and past the last the output is zero. The samples before the turn
/// (the folded corner, issue 259) and those of each band before a place
/// the map turns back past its minimum (issue 440) are zeroed: no output
/// time reads them, and across a band the map is inverted between the
/// kept samples on either side, interpolated in moveout time. An offset
/// whose map never rises again is zero throughout.
#[derive(Debug, Clone, PartialEq)]
pub struct Inmo {
    pub mo: Moveout,
}

impl Inmo {
    /// One trace `g` of the offset whose map is `m`, into `o`.
    fn trace<T: Real, U: Real>(&self, m: &Map, g: &[T], o: &mut [U]) {
        let mo = &self.mo;
        let n1 = mo.n1;
        let (t, kept, turn) = (&m.t, &m.kept, m.turn);
        let none = turn == n1 - 1;
        let at = |k: usize| -> f64 { g[k].as_() };
        let mut lo = turn;
        let mut hi = next_kept(kept, turn + 1);
        for (i, oi) in o.iter_mut().enumerate() {
            let ti = mo.t0(i);
            if none || ti < t[turn] || ti > t[n1 - 1] {
                *oi = U::zero();
                continue;
            }
            // lo and hi are neighbours among the kept samples, hi the
            // first whose moveout time is not below ti
            while hi < n1 - 1 && t[hi] < ti {
                lo = hi;
                hi = next_kept(kept, lo + 1);
            }
            // across a band, interpolated in moveout time between the
            // kept samples on either side of it
            if hi > lo + 1 {
                let f = (ti - t[lo]) / (t[hi] - t[lo]);
                *oi = U::of_f64((1.0 - f) * at(lo) + f * at(hi));
                continue;
            }
            let t0 = mo.o1 + mo.d1.get() * (lo as f64 + (ti - t[lo]) / (t[hi] - t[lo]));
            let mut p = (t0 - mo.o1) / mo.d1.get();
            if p < 0.0 {
                p = 0.0;
            }
            if p > (n1 - 1) as f64 {
                p = (n1 - 1) as f64;
            }
            let mut k = (p as usize).min(n1 - 2);
            let mut f = p - k as f64;
            // rounding can leave p a hair outside lo to hi: a zeroed
            // neighbour there is not read either
            if k < lo && !kept[k] {
                k = lo;
                f = 0.0;
            }
            if k > lo && !kept[k + 1] {
                k = lo;
                f = 1.0;
            }
            *oi = U::of_f64((1.0 - f) * at(k) + f * at(k + 1));
        }
    }
}

/// The first kept sample from `from` on, the last sample standing in for
/// one when none before it is; `from` itself when it is already past that.
fn next_kept(kept: &[bool], from: usize) -> usize {
    let last = kept.len() - 1;
    from + kept[from.min(last)..last]
        .iter()
        .take_while(|&&k| !k)
        .count()
}

impl Correction for Inmo {
    fn moveout(&self) -> &Moveout {
        &self.mo
    }

    /// The arithmetic is double for either type, in the C tool's order,
    /// and a float output takes each value narrowed once.
    fn apply<T: Real, U: Real>(&self, inp: &[T], out: &mut [U]) {
        let mo = &self.mo;
        assert!(inp.len().is_multiple_of(mo.n1 * mo.n2), "a partial gather");
        assert_eq!(
            out.len(),
            inp.len(),
            "an output of another length than the input"
        );
        let maps: Vec<Map> = (0..mo.n2).into_par_iter().map(|j| mo.map(j)).collect();
        out.par_chunks_exact_mut(mo.n1)
            .zip(inp.par_chunks_exact(mo.n1))
            .enumerate()
            .for_each(|(tr, (o, g))| {
                self.trace(&maps[tr % mo.n2], g, o);
            });
    }

    /// None, one or both lines: the samples of the folded corner zeroed,
    /// naming the deepest turn, and those of the bands, naming the
    /// longest.
    fn notes(&self, nrest: usize) -> Vec<String> {
        let mo = &self.mo;
        let (n1, nrest) = (mo.n1, nrest as u64);
        let (mut nturn, mut nzero, mut ideep, mut jdeep) = (0usize, 0u64, 0usize, 0usize);
        let (mut nback, mut nband) = (0usize, 0u64);
        let (mut wide, mut iwide, mut jwide) = (0usize, 0usize, 0usize);
        for j in 0..mo.n2 {
            let m = mo.map(j);
            let (mut nb, mut run) = (0u64, 0usize);
            for (i, &kept) in m.kept.iter().enumerate().skip(m.turn + 1) {
                if kept {
                    run = 0;
                    continue;
                }
                nb += 1;
                run += 1;
                if run > wide {
                    wide = run;
                    iwide = i + 1 - run;
                    jwide = j;
                }
            }
            // a map whose minimum is its last sample never rises: the
            // offset is zero throughout
            if m.turn > 0 {
                nturn += 1;
                nzero += nrest
                    * if m.turn == n1 - 1 {
                        n1 as u64
                    } else {
                        m.turn as u64
                    };
                if m.turn > ideep {
                    ideep = m.turn;
                    jdeep = j;
                }
            }
            if nb > 0 {
                nback += 1;
                nband += nrest * nb;
            }
        }
        let mut lines = Vec::new();
        if nturn > 0 {
            lines.push(format!(
                "zeroed {nzero} {} before the turn of the moveout map, which folds at {nturn} of {} offsets, up \
                 to zero-offset time {} at offset {}",
                samples(nzero),
                mo.n2,
                token::double(snap_sum(mo.o1, ideep as f64 * mo.d1.get())),
                token::double(mo.shown(jdeep))
            ));
        }
        if nback > 0 {
            lines.push(format!(
                "zeroed {nband} {} before the moveout map turns back past its minimum, which it does at {nback} \
                 of {} offsets, at most {wide} in a row, {}",
                samples(nband),
                mo.n2,
                band_place(mo, wide, iwide, mo.shown(jwide))
            ));
        }
        lines
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn moveout(n1: usize, d1: f64, vel: Vec<f64>, n2: usize, d2: f64) -> Moveout {
        Moveout {
            n1,
            o1: 0.0,
            d1: pos(d1),
            vel,
            n2,
            o2: 0.0,
            d2,
            x: None,
        }
    }

    #[test]
    fn the_3_4_5_hyperbola_flattens() {
        // a spike at t=5 on the trace at x=4 under v=1 moves to t0=3
        let nmo = Nmo {
            mo: moveout(8, 1.0, vec![1.0; 8], 2, 4.0),
            stretch: 0.0,
        };
        let mut inp = vec![0.0f32; 16];
        inp[3] = 1.0;
        inp[8 + 5] = 1.0;
        let mut out = vec![0.0f32; 16];
        nmo.apply(&inp, &mut out);
        assert_eq!(out[3], 1.0);
        assert_eq!(out[8 + 3], 1.0);
        // past the end of the trace the output is zero
        assert_eq!(out[8 + 7], 0.0);
        assert!(nmo.notes(1).is_empty());
    }

    #[test]
    fn a_double_output_of_a_float_gather_is_not_narrowed() {
        let nmo = Nmo {
            mo: moveout(4, 1.0, vec![3.0; 4], 2, 1.0),
            stretch: 0.0,
        };
        let inp = [0.1f32, 0.7, 0.2, 0.9, 0.3, 0.6, 0.4, 0.8];
        let mut wide = vec![0.0f64; 8];
        let mut thin = vec![0.0f32; 8];
        nmo.apply(&inp, &mut wide);
        nmo.apply(&inp, &mut thin);
        for (w, t) in wide.iter().zip(&thin) {
            assert_eq!(*w as f32, *t);
        }
        assert_ne!(wide[5], wide[5] as f32 as f64);
    }

    #[test]
    fn the_stretch_mute_zeroes_the_far_shallow_corner() {
        let nmo = Nmo {
            mo: moveout(8, 1.0, vec![1.0; 8], 2, 4.0),
            stretch: 1.5,
        };
        let mut out = vec![1.0f32; 16];
        nmo.apply(&[1.0f32; 16], &mut out);
        // x=4, t0=2: t = sqrt(20) > 3, muted; t0=4: t = sqrt(32) < 6, kept
        assert_eq!((out[8 + 2], out[8 + 4]), (0.0, 1.0));
        assert_eq!(out[2], 1.0);
    }

    #[test]
    fn a_velocity_that_rises_from_zero_time_is_counted_before_the_turn() {
        // from 1 to 2 at sample 5: at x=10 the map falls to its minimum
        // at t0=5, and samples 0 to 4 read times past it read again
        let vel = (0..20).map(|i| if i < 5 { 1.0 } else { 2.0 }).collect();
        let nmo = Nmo {
            mo: moveout(20, 1.0, vel, 2, 10.0),
            stretch: 0.0,
        };
        assert_eq!(
            nmo.notes(3),
            [
                "wrote twice the input times of 15 samples before the turn of the moveout map, which folds at 1 of 2 \
              offsets, up to zero-offset time 5 at offset 10"
            ]
        );
    }

    #[test]
    fn a_velocity_that_jumps_up_is_counted_where_the_map_turns_back() {
        // from 1 to 3 at sample 10: at x=10 the map falls from t0=9 to
        // t0=10, below the times of t0=4 to 9
        let vel = (0..20).map(|i| if i < 10 { 1.0 } else { 3.0 }).collect();
        let nmo = Nmo {
            mo: moveout(20, 1.0, vel, 2, 10.0),
            stretch: 0.0,
        };
        assert_eq!(
            nmo.notes(3),
            [
                "wrote twice the input times of 18 samples before the moveout map turns back past its minimum, which \
              it does at 1 of 2 offsets, at most 6 in a row, from zero-offset time 4 to 9 at offset 10"
            ]
        );
    }

    #[test]
    fn the_3_4_5_hyperbola_rebuilt() {
        // a flat spike at t0=3 comes out at t=5 on the x=4 trace
        let inmo = Inmo {
            mo: moveout(8, 1.0, vec![1.0; 8], 2, 4.0),
        };
        let mut inp = vec![0.0f32; 16];
        inp[3] = 1.0;
        inp[8 + 3] = 1.0;
        let mut out = vec![0.0f32; 16];
        inmo.apply(&inp, &mut out);
        assert_eq!(&out[..8], &inp[..8]);
        assert_eq!(&out[8..], &[0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0]);
        assert!(Correction::notes(&inmo, 1).is_empty());
    }

    #[test]
    fn nmo_then_inmo_returns_a_linear_event_where_both_maps_stay_inside() {
        let mo = moveout(40, 1.0, vec![4.0; 40], 3, 20.0);
        let ramp: Vec<f64> = (0..120).map(|k| (k % 40) as f64).collect();
        let (mut mid, mut back) = (vec![0.0f64; 120], vec![0.0f64; 120]);
        Nmo {
            mo: mo.clone(),
            stretch: 0.0,
        }
        .apply(&ramp, &mut mid);
        Inmo { mo }.apply(&mid, &mut back);
        // the far trace (x=40, x/v=10) between t=12 and t=26, clear of
        // its shadow and of the end of the trace in both directions
        for i in 12..27 {
            assert!(
                (back[80 + i] - ramp[80 + i]).abs() < 1e-9,
                "{i}: {}",
                back[80 + i]
            );
        }
    }

    #[test]
    fn the_folded_corner_and_the_bands_are_zeroed_and_counted() {
        // from 1 to 2 at sample 5: at x=10 the map turns at t0=5, and the
        // corner before it is zeroed
        let vel = (0..20).map(|i| if i < 5 { 1.0 } else { 2.0 }).collect();
        let inmo = Inmo {
            mo: moveout(20, 1.0, vel, 2, 10.0),
        };
        assert_eq!(
            Correction::notes(&inmo, 3),
            [
                "zeroed 15 samples before the turn of the moveout map, which folds at 1 of 2 offsets, up to \
              zero-offset time 5 at offset 10"
            ]
        );
        // from 1 to 3 at sample 10: at x=10 samples 4 to 9 are a band
        let vel: Vec<f64> = (0..20).map(|i| if i < 10 { 1.0 } else { 3.0 }).collect();
        let inmo = Inmo {
            mo: moveout(20, 1.0, vel, 2, 10.0),
        };
        assert_eq!(
            Correction::notes(&inmo, 3),
            [
                "zeroed 18 samples before the moveout map turns back past its minimum, which it does at 1 of 2 \
              offsets, at most 6 in a row, from zero-offset time 4 to 9 at offset 10"
            ]
        );
        // no output time reads a sample of the band
        let mut inp = vec![1.0f32; 40];
        let mut out = vec![0.0f32; 40];
        inmo.apply(&inp, &mut out);
        for v in &mut inp[20 + 4..20 + 10] {
            *v = 9.0;
        }
        let mut again = vec![0.0f32; 40];
        inmo.apply(&inp, &mut again);
        assert_eq!(out, again);
    }

    #[test]
    fn an_offset_whose_map_never_rises_is_zero_and_counted_whole() {
        let vel = (0..10).map(|i| 1.0 + i as f64).collect();
        let inmo = Inmo {
            mo: moveout(10, 1.0, vel, 2, 1e6),
        };
        let mut out = vec![1.0f32; 20];
        inmo.apply(&[1.0f32; 20], &mut out);
        assert!(out[10..].iter().all(|v| *v == 0.0));
        let lines = Correction::notes(&inmo, 1);
        assert!(
            lines[0].starts_with("zeroed 10 samples before the turn"),
            "{lines:?}"
        );
    }
}
