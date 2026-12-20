// nmo: normal moveout correction of a CMP gather.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/nmo/main.c.

use rayon::prelude::*;

use crate::axis::snap_sum;
use crate::kernels::spike::num;
use crate::Real;

/// The moveout of a gather: its time axis, the rms velocity at each
/// zero-offset time, and the offset of each of its traces, o2 + j d2 or
/// the values of `--x`. Every gather of the input (axes 3 and up) has
/// the same.
#[derive(Debug, Clone, PartialEq)]
pub struct Moveout {
    pub n1: usize,
    pub o1: f64,
    pub d1: f64,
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
        self.o1 + i as f64 * self.d1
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
        let mut turn = 0;
        for (i, ti) in t.iter_mut().enumerate() {
            let t0 = self.t0(i);
            let xv = x / self.vel[i];
            *ti = (t0 * t0 + xv * xv).sqrt();
        }
        for i in 0..n1 {
            if t[i].partial_cmp(&t[turn]) != Some(std::cmp::Ordering::Greater) {
                turn = i;
            }
        }
        let mut kept = vec![false; n1];
        kept[n1 - 1] = true;
        let mut low = t[n1 - 1];
        for i in (0..n1 - 1).rev() {
            kept[i] = t[i] < low;
            if kept[i] {
                low = t[i];
            }
        }
        Map { t, turn, kept }
    }
}

/// "sample" or "samples", for a count.
fn samples(n: u64) -> &'static str {
    if n == 1 { "sample" } else { "samples" }
}

/// The end of a line that names the longest band: `wide` samples from
/// sample `iwide` of the trace at offset `at`.
pub fn band_place(mo: &Moveout, wide: usize, iwide: usize, at: f64) -> String {
    let b1 = num(snap_sum(mo.o1, iwide as f64 * mo.d1));
    if wide == 1 {
        format!("at zero-offset time {b1} at offset {}", num(at))
    } else {
        let b2 = num(snap_sum(mo.o1, (iwide + wide - 1) as f64 * mo.d1));
        format!("from zero-offset time {b1} to {b2} at offset {}", num(at))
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
        (self.stretch != 0.0 && t > self.stretch * mo.t0(i)) || (t - mo.o1) / mo.d1 > (mo.n1 - 1) as f64
    }

    /// The gathers of `inp`, n2 traces of n1 samples each, corrected into
    /// `out`. The arithmetic is double for either type, in the C tool's
    /// order, and a float output takes each value narrowed once.
    pub fn apply<T: Real, U: Real>(&self, inp: &[T], out: &mut [U]) {
        let mo = &self.mo;
        let n1 = mo.n1;
        out.par_chunks_mut(n1).zip(inp.par_chunks(n1)).enumerate().for_each(|(tr, (o, g))| {
            let x = mo.offset(tr % mo.n2);
            for (i, oi) in o.iter_mut().enumerate() {
                let t0 = mo.t0(i);
                let xv = x / mo.vel[i];
                let t = (t0 * t0 + xv * xv).sqrt();
                if self.stretch != 0.0 && t > self.stretch * t0 {
                    *oi = U::zero();
                    continue;
                }
                let mut p = (t - mo.o1) / mo.d1;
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
            for i in m.turn + 1..mo.n1 {
                if m.kept[i] || self.gone(i, m.t[i]) {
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
            // the offset as o2 + j d2, as the C tool names it, --x or not
            lines.push(format!(
                "wrote twice the input times of {ncorn} {} before the turn of the moveout map, which folds at \
                 {nturn} of {} offsets, up to zero-offset time {} at offset {}",
                samples(ncorn),
                mo.n2,
                num(snap_sum(mo.o1, ideep as f64 * mo.d1)),
                num(snap_sum(mo.o2, jdeep as f64 * mo.d2))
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

#[cfg(test)]
mod tests {
    use super::*;

    fn moveout(n1: usize, d1: f64, vel: Vec<f64>, n2: usize, d2: f64) -> Moveout {
        Moveout { n1, o1: 0.0, d1, vel, n2, o2: 0.0, d2, x: None }
    }

    #[test]
    fn the_3_4_5_hyperbola_flattens() {
        // a spike at t=5 on the trace at x=4 under v=1 moves to t0=3
        let nmo = Nmo { mo: moveout(8, 1.0, vec![1.0; 8], 2, 4.0), stretch: 0.0 };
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
        let nmo = Nmo { mo: moveout(4, 1.0, vec![3.0; 4], 2, 1.0), stretch: 0.0 };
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
        let nmo = Nmo { mo: moveout(8, 1.0, vec![1.0; 8], 2, 4.0), stretch: 1.5 };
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
        let nmo = Nmo { mo: moveout(20, 1.0, vel, 2, 10.0), stretch: 0.0 };
        assert_eq!(
            nmo.notes(3),
            ["wrote twice the input times of 15 samples before the turn of the moveout map, which folds at 1 of 2 \
              offsets, up to zero-offset time 5 at offset 10"]
        );
    }

    #[test]
    fn a_velocity_that_jumps_up_is_counted_where_the_map_turns_back() {
        // from 1 to 3 at sample 10: at x=10 the map falls from t0=9 to
        // t0=10, below the times of t0=4 to 9
        let vel = (0..20).map(|i| if i < 10 { 1.0 } else { 3.0 }).collect();
        let nmo = Nmo { mo: moveout(20, 1.0, vel, 2, 10.0), stretch: 0.0 };
        assert_eq!(
            nmo.notes(3),
            ["wrote twice the input times of 18 samples before the moveout map turns back past its minimum, which \
              it does at 1 of 2 offsets, at most 6 in a row, from zero-offset time 4 to 9 at offset 10"]
        );
    }
}
