// eventmask: each window's loudest stretch of time, from the stack of
// its traces' envelopes, multiplied away.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/eventmask/main.c.

//! Step 1 of the ambient QC chain (docs/specs/qc-chain-v1.md). A window
//! is `n2` traces of `n1` samples. Their envelopes are stacked into one
//! mean trace, its own rms is subtracted and the negative part dropped,
//! the first and last `len` samples are tapered by the raised cosine
//! taper uses, and the excess is box-smoothed. The `pct` percent of
//! samples with the largest excess are multiplied by zero, the `ramp`
//! percent below them by a cosine falling from one to zero, and the rest
//! by one; the same mask multiplies every trace of the window. The
//! envelopes and the mask are worked in f64. A float window's mask is
//! narrowed to float before it multiplies, as the C tool's is.

use std::f64::consts::PI;
use std::num::NonZeroUsize;

use rayon::prelude::*;

use crate::kernels::dip::box_line;
use crate::kernels::envelope::envelope_into;
use crate::kernels::fft::{ComplexFft, ComplexScratch};
use crate::kernels::quantile::percentile;
use crate::token;
use crate::{Real, Result, bail};

/// What is masked: the loudest `pct` percent of a window's samples,
/// ramped over the `ramp` percent below them, the stack's ends tapered
/// over `len` samples, and the excess smoothed over the clipped box of
/// `2 rect - 1` samples (1 leaves it alone).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EventMask {
    pub pct: f64,
    pub ramp: f64,
    pub len: usize,
    pub rect: NonZeroUsize,
}

impl EventMask {
    /// Every value refused before any input is read.
    pub fn check(&self) -> Result<()> {
        let (pct, ramp) = (self.pct, self.ramp);
        if pct.is_nan() || pct <= 0.0 || pct >= 100.0 {
            bail!(
                "--pct={} must lie strictly between 0 and 100; 0 would mask nothing",
                token::double(pct)
            );
        }
        if ramp.is_nan() || ramp < 0.0 || pct + ramp >= 100.0 {
            bail!(
                "--ramp={} must not be negative and --pct plus --ramp ({}) must stay below 100",
                token::double(ramp),
                token::double(pct + ramp)
            );
        }
        Ok(())
    }

    /// The windows of `n1`-sample traces it can mask, refused here when
    /// the taper or the box does not fit one.
    pub fn plan(&self, n1: usize) -> Result<MaskPlan> {
        self.check()?;
        if n1 == 0 {
            bail!("axis 1 is empty, so a window has no envelope to stack");
        }
        // both counted wide: twice a --len or a --rect past half of what usize holds wraps in it to one that fits
        let tapered = 2 * self.len as u128;
        if tapered > n1 as u128 {
            bail!(
                "--len={} tapers {tapered} samples of a window of {n1}",
                self.len
            );
        }
        let boxed = 2 * self.rect.get() as u128 - 1;
        if boxed > n1 as u128 {
            bail!(
                "--rect={} puts a {boxed}-sample box on a window of {n1}",
                self.rect
            );
        }
        Ok(MaskPlan {
            op: *self,
            fft: ComplexFft::new(n1),
            n1,
        })
    }
}

/// The operator made ready for one trace length.
pub struct MaskPlan {
    op: EventMask,
    fft: ComplexFft,
    n1: usize,
}

/// One thread's rows: the transform's, a trace's envelope, the stack,
/// the box's sums and the sorted excess.
struct Rows {
    w: ComplexScratch,
    env: Vec<f64>,
    stk: Vec<f64>,
    pre: Vec<f64>,
    suf: Vec<f64>,
    sorted: Vec<f64>,
}

impl MaskPlan {
    /// The samples of a trace.
    pub fn n1(&self) -> usize {
        self.n1
    }

    /// Doubles one thread holds while it masks a window.
    pub fn rows(&self) -> usize {
        7 * self.n1
    }

    fn scratch(&self) -> Rows {
        let n1 = self.n1;
        Rows {
            w: self.fft.scratch(),
            env: vec![0.0; n1],
            stk: vec![0.0; n1],
            pre: vec![0.0; n1],
            suf: vec![0.0; n1],
            sorted: Vec::with_capacity(n1),
        }
    }

    /// The mask of one window of `n1`-sample traces, `w`, into `mask`:
    /// the stack of their envelopes, its excess over its rms, and the two
    /// levels, each value narrowed to `T` as it will multiply. A nan in
    /// the window makes its stack, and so its mask, nan, as in C.
    fn mask<T: Real>(&self, w: &[T], r: &mut Rows, mask: &mut [T]) {
        let n1 = self.n1;
        assert_eq!(mask.len(), n1, "a mask of another length than a trace");
        let Rows {
            w: scratch,
            env,
            stk,
            pre,
            suf,
            sorted,
        } = r;
        // the stack, each sample summed over the traces in order
        stk.fill(0.0);
        for t in w.chunks_exact(n1) {
            envelope_into(&self.fft, scratch, t, env);
            stk.iter_mut().zip(env.iter()).for_each(|(s, e)| *s += e);
        }
        let n2 = (w.len() / n1) as f64;
        stk.iter_mut().for_each(|s| *s /= n2);
        // the positive part of the excess over the stack's own rms,
        // tapered at the ends after the clip (qc-chain-v1.md D8), so the
        // ends of a window an event dominates are kept; a nan stays one
        let rms = (stk.iter().map(|s| s * s).sum::<f64>() / n1 as f64).sqrt();
        stk.iter_mut().for_each(|s| {
            let e = *s - rms;
            *s = if e < 0.0 { 0.0 } else { e };
        });
        let len = self.op.len;
        let (head, tail) = stk.split_at_mut(n1 - len);
        for (i, (a, b)) in head
            .iter_mut()
            .zip(tail.iter_mut().rev())
            .take(len)
            .enumerate()
        {
            let t = (PI * (i + 1) as f64 / (2.0 * (len + 1) as f64))
                .sin()
                .powi(2);
            *a *= t;
            *b *= t;
        }
        let k = self.op.rect.get();
        if k > 1 {
            box_line(stk, 0, 1, n1, k, pre, suf);
            for (i, s) in stk.iter_mut().enumerate() {
                *s /= ((i + k).min(n1) - i.saturating_sub(k - 1)) as f64;
            }
        }
        // the two levels, and the mask between them
        sorted.clear();
        sorted.extend_from_slice(stk);
        let lo = percentile(sorted, 100.0 - self.op.pct - self.op.ramp);
        let hi = percentile(sorted, 100.0 - self.op.pct);
        for (m, &s) in mask.iter_mut().zip(stk.iter()) {
            *m = T::of_f64(if s <= lo {
                1.0
            } else if s >= hi {
                0.0
            } else {
                0.5 * (1.0 + (PI * (s - lo) / (hi - lo)).cos())
            });
        }
    }

    /// Every window of `v` (whole windows of `window` samples, traces of
    /// `n1`) masked in place, windows in parallel, and their masks, one
    /// trace a window in order. Each window is its own, so the result does
    /// not depend on the threads.
    ///
    /// # Panics
    ///
    /// If `v` holds a partial window or a window a partial trace.
    pub fn apply<T: Real>(&self, v: &mut [T], window: usize) -> Vec<T> {
        assert!(
            window.is_multiple_of(self.n1),
            "a window of a partial trace"
        );
        assert!(v.len().is_multiple_of(window), "a partial window");
        let mut masks = vec![T::zero(); v.len() / window * self.n1];
        v.par_chunks_exact_mut(window)
            .zip(masks.par_chunks_exact_mut(self.n1))
            .for_each_init(
                || self.scratch(),
                |r, (w, mask)| {
                    self.mask(w, r, mask);
                    for t in w.chunks_exact_mut(self.n1) {
                        t.iter_mut()
                            .zip(mask.iter())
                            .for_each(|(x, &m)| *x = T::of_f64(x.as_() * m.as_()));
                    }
                },
            );
        masks
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn op(pct: f64, ramp: f64, len: usize, rect: usize) -> EventMask {
        EventMask {
            pct,
            ramp,
            len,
            rect: NonZeroUsize::new(rect).unwrap(),
        }
    }

    #[test]
    fn a_lone_spike_is_the_loudest_thing_in_its_window_and_goes() {
        let mut v = vec![0.0f32; 8];
        v[3] = 1.0;
        let masks = op(25.0, 0.0, 0, 1).plan(8).unwrap().apply(&mut v, 8);
        assert!(v.iter().all(|&x| x == 0.0), "{v:?}");
        assert_eq!(masks[3], 0.0);
        assert_eq!(
            masks.iter().filter(|&&m| m == 1.0).count(),
            7,
            "one everywhere but at the spike: {masks:?}"
        );
    }

    #[test]
    fn every_trace_of_a_window_takes_its_one_mask() {
        // two windows of three traces of 32, an event in the first only
        let mut v: Vec<f64> = (0..192)
            .map(|i| ((i % 32) as f64 * 0.9).sin() * 0.1)
            .collect();
        for t in 0..3 {
            v[t * 32 + 16] = 5.0;
        }
        let x = v.clone();
        let masks = op(10.0, 10.0, 2, 2).plan(32).unwrap().apply(&mut v, 96);
        assert_eq!(masks.len(), 64);
        for (k, (y, x)) in v.iter().zip(&x).enumerate() {
            assert_eq!(*y, x * masks[(k / 96) * 32 + k % 32]);
        }
        assert_eq!(masks[16], 0.0, "the event goes");
    }

    #[test]
    fn a_nan_in_a_window_makes_its_mask_nan_and_leaves_the_others() {
        let mut v: Vec<f32> = (0..64).map(|i| (i as f32 * 0.7).sin()).collect();
        v[5] = f32::NAN;
        let masks = op(20.0, 10.0, 0, 1).plan(16).unwrap().apply(&mut v, 32);
        assert!(masks[..16].iter().all(|m| m.is_nan()));
        assert!(masks[16..].iter().all(|m| !m.is_nan()));
    }

    #[test]
    fn what_cannot_be_masked_is_refused() {
        let msg = |o: EventMask, n1| o.plan(n1).err().map(|e| e.to_string()).unwrap_or_default();
        assert!(msg(op(0.0, 10.0, 0, 1), 8).contains("would mask nothing"));
        assert!(msg(op(50.0, 50.0, 0, 1), 8).contains("below 100"));
        assert_eq!(
            msg(op(20.0, 10.0, 150, 1), 8),
            "--len=150 tapers 300 samples of a window of 8"
        );
        assert_eq!(
            msg(op(20.0, 10.0, 0, 5), 8),
            "--rect=5 puts a 9-sample box on a window of 8"
        );
        assert!(msg(op(20.0, 10.0, 0, 1), 0).contains("empty"));
    }

    #[test]
    fn a_len_whose_taper_is_past_what_a_count_holds_is_refused_as_any_too_long() {
        // 2 len wraps to 0 in usize, a taper that would fit any window
        let len = usize::MAX / 2 + 1;
        let e = op(20.0, 10.0, len, 1)
            .plan(64)
            .err()
            .map(|e| e.to_string())
            .unwrap_or_default();
        assert_eq!(
            e,
            format!(
                "--len={len} tapers {} samples of a window of 64",
                2 * len as u128
            )
        );
    }

    #[test]
    fn a_rect_whose_box_is_past_what_a_count_holds_is_refused_as_any_too_wide() {
        // 2 rect - 1 wraps to 1 in usize, a box that would fit any window
        let rect = usize::MAX / 2 + 2;
        let e = op(20.0, 10.0, 0, rect)
            .plan(64)
            .err()
            .map(|e| e.to_string())
            .unwrap_or_default();
        assert_eq!(
            e,
            format!(
                "--rect={rect} puts a {}-sample box on a window of 64",
                2 * rect as u128 - 1
            )
        );
    }
}
