// smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c.

use rayon::prelude::*;

use crate::{bail, Error, Real, Result};

/// Samples of one row the strided pass accumulates at a time.
const TILE: usize = 512;

/// `acc + w * x` as the C tool's build computes it. Apple clang
/// contracts `acc += w * x` into one fused multiply-add on aarch64
/// (`-ffp-contract=on`), and compilers for x86-64 without `-mfma`
/// round the product first; the bits follow the platform's C build.
#[inline(always)]
fn fmac(acc: f64, w: f64, x: f64) -> f64 {
    #[cfg(target_arch = "aarch64")]
    {
        w.mul_add(x, acc)
    }
    #[cfg(not(target_arch = "aarch64"))]
    {
        acc + w * x
    }
}

/// Mirror an index into 0..n-1 about the half-sample outside each end
/// (-1 maps to 0, n maps to n-1); the mirrored line repeats with
/// period 2n, so any index lands in one step.
#[inline(always)]
fn reflect(i: i64, n: i64) -> usize {
    let p = 2 * n;
    let m = i.rem_euclid(p);
    (if m < n { m } else { p - 1 - m }) as usize
}

/// One pass along axis 1 (stride 1): every line of `n` is independent.
/// `wk` is the whole kernel, `w[|l|]` for l = -(r-1)..=r-1. The interior
/// of a line, where every lag is in range, walks `s.windows(2r-1)`
/// against `wk`, so no index is checked per sample or per lag; only the
/// r-1 mirrored samples at each end index the line.
fn pass_fast<T: Real>(src: &[T], dst: &mut [T], n: usize, wk: &[f64]) {
    let span = wk.len();
    let half = span / 2; // r - 1
    let ni = n as i64;
    dst.par_chunks_mut(n).zip(src.par_chunks(n)).with_min_len((1 << 14) / n.max(1) + 1).for_each(|(d, s)| {
        // the lags summed in ascending order, as the C tool sums them
        let sum = |acc: f64, (&w, x): (&f64, f64)| fmac(acc, w, x);
        let (a, b) = if n >= span { (half, n - half) } else { (n, n) };
        // one window per interior sample; the zip stops at the shorter side
        debug_assert_eq!(s.len().saturating_sub(span - 1).min(b - a), b - a, "smooth: interior windows short");
        for (out, win) in d[a..b].iter_mut().zip(s.windows(span)) {
            *out = T::from_f64(wk.iter().zip(win.iter().map(|x| x.as_())).fold(0.0, sum)).unwrap();
        }
        for i in (0..a).chain(b..n) {
            let lags = (i as i64 - half as i64..).map(|j| s[reflect(j, ni)].as_());
            d[i] = T::from_f64(wk.iter().zip(lags).fold(0.0, sum)).unwrap();
        }
    });
}

/// One pass along an axis of length `n` whose samples are `stride`
/// apart (stride > 1). Output row t (`stride` contiguous samples) is
/// sample t % n of block t / n; its samples are independent, so each
/// keeps its own accumulator and sums the lags in the C tool's order.
fn pass_strided<T: Real>(src: &[T], dst: &mut [T], stride: usize, n: usize, wk: &[f64]) {
    let half = (wk.len() / 2) as i64; // r - 1
    let ni = n as i64;
    let rows_per_task = (1 << 14) / (stride * wk.len()).max(1) + 1;
    dst.par_chunks_mut(stride).enumerate().with_min_len(rows_per_task).for_each(|(t, d)| {
        let block = (t / n) * stride * n;
        let i = (t % n) as i64;
        let mut acc = [0.0f64; TILE];
        for (j0, out) in (0..stride).step_by(TILE).zip(d.chunks_mut(TILE)) {
            let acc = &mut acc[..out.len()];
            acc.fill(0.0);
            for (l, &wl) in (-half..).zip(wk) {
                let row = block + reflect(i + l, ni) * stride + j0;
                for (a, &x) in acc.iter_mut().zip(&src[row..row + out.len()]) {
                    *a = fmac(*a, wl, x.as_());
                }
            }
            for (o, &a) in out.iter_mut().zip(acc.iter()) {
                *o = T::from_f64(a).unwrap();
            }
        }
    });
}

/// Triangle smoothing of `data`, a contiguous array in RSF order (axis 1
/// fastest) with axis lengths `shape`, in place.
///
/// For each axis `k` whose `rect[k]` (r) is above 1, every line along
/// that axis becomes
///
/// `out[i] = (T) sum_{l=-(r-1)}^{r-1} w[|l|] * (f64) in[mirror(i+l)]`
///
/// with `w[l] = (r-l)/(r*r)` in f64, the lags summed in ascending order
/// into an f64 accumulator, one rounding to `T` per sample (none for
/// f64). The edges
/// mirror about the half-sample outside each end (-1 is 0, n is n-1,
/// periodic with period 2n), so a constant stays constant. Axes run 1,
/// 2, ... in turn, each on the previous result, and the whole sweep is
/// applied `repeat` times. For `T = f32` the bits match the C tool
/// `gb smooth`; `T = f64` is the same arithmetic without the rounding.
///
/// `rect` may be shorter than `shape` (missing axes are 1). Refused: an
/// empty array, a length that is not the product of `shape`, more
/// `rect` than axes, a `rect` or `repeat` below 1, or a `rect` past
/// `i32::MAX`.
pub fn smooth<T: Real>(data: &mut [T], shape: &[usize], rect: &[usize], repeat: usize) -> Result<()> {
    if rect.len() > shape.len() {
        bail!("axis {} outside the input's {}", rect.len(), shape.len());
    }
    for (k, &r) in rect.iter().enumerate() {
        if r < 1 {
            bail!("rect{}={r} must be positive", k + 1);
        }
        if r > i32::MAX as usize {
            bail!("rect{}={r} is out of range", k + 1);
        }
    }
    if repeat < 1 {
        bail!("repeat={repeat} must be positive");
    }
    let total = shape.iter().try_fold(1usize, |a, &n| a.checked_mul(n));
    if total != Some(data.len()) {
        bail!("{} samples do not fill the shape {shape:?}", data.len());
    }
    if data.is_empty() {
        bail!("the input holds nothing to smooth");
    }
    if rect.iter().all(|&r| r == 1) {
        return Ok(());
    }

    let maxrect = rect.iter().copied().max().unwrap_or(1);
    let mut wk: Vec<f64> = Vec::new();
    let mut work: Vec<T> = Vec::new();
    if wk.try_reserve_exact(2 * maxrect - 1).is_err() || work.try_reserve_exact(data.len()).is_err() {
        return Err(Error::out_of_memory("out of memory for the working copy"));
    }
    work.resize(data.len(), T::zero());

    // the C tool smooths into a working copy and copies it back after
    // every axis; swapping which buffer holds the current result is the
    // same arithmetic without the copy
    let mut in_data = true;
    for _ in 0..repeat {
        for (k, &r) in rect.iter().enumerate() {
            if r == 1 {
                continue;
            }
            // the whole kernel, w[|l|] for l = -(r-1)..=r-1, with w[l] = (r-l)/r^2
            let w = |l: usize| (r - l) as f64 / (r as f64 * r as f64);
            wk.clear();
            wk.extend((1..r).rev().map(w).chain((0..r).map(w)));
            let n = shape[k];
            let stride: usize = shape[..k].iter().product();
            let (src, dst): (&[T], &mut [T]) = if in_data { (&*data, &mut work[..]) } else { (&work[..], &mut *data) };
            if stride == 1 {
                pass_fast(src, dst, n, &wk);
            } else {
                pass_strided(src, dst, stride, n, &wk);
            }
            in_data = !in_data;
        }
    }
    if !in_data {
        data.copy_from_slice(&work);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spike_becomes_triangle() {
        let mut d = vec![0.0f32, 0.0, 1.0, 0.0, 0.0];
        smooth(&mut d, &[5], &[2], 1).unwrap();
        assert_eq!(d, vec![0.0, 0.25, 0.5, 0.25, 0.0]);
    }

    #[test]
    fn double_is_the_same_sum_unrounded() {
        let a: Vec<f64> = (0..6 * 5).map(|k| ((k * 29) % 13) as f64 * 0.1 - 0.6).collect();
        let mut s: Vec<f32> = a.iter().map(|&v| v as f32).collect();
        let mut d = a.clone();
        smooth(&mut s, &[6, 5], &[3, 2], 2).unwrap();
        smooth(&mut d, &[6, 5], &[3, 2], 2).unwrap();
        for (x, y) in s.iter().zip(&d) {
            assert!((*x as f64 - y).abs() < 1e-6);
        }
        // a constant stays exactly constant in f64 too
        let mut c = vec![0.7f64; 30];
        smooth(&mut c, &[6, 5], &[4, 9], 1).unwrap();
        assert!(c.iter().all(|&v| (v - 0.7).abs() < 1e-15));
    }

    #[test]
    fn constant_stays_constant_and_axes_agree() {
        let mut c = vec![3.0f32; 4 * 3 * 2];
        smooth(&mut c, &[4, 3, 2], &[3, 5, 2], 2).unwrap();
        assert!(c.iter().all(|&v| v == 3.0));

        // smoothing axis 2 of a 2-D array is smoothing axis 1 of its transpose
        let (n1, n2) = (3, 7);
        let a: Vec<f32> = (0..n1 * n2).map(|k| ((k * 37) % 11) as f32 - 5.0).collect();
        let mut t: Vec<f32> = (0..n1 * n2).map(|k| a[(k % n2) * n1 + k / n2]).collect();
        let mut b = a.clone();
        smooth(&mut b, &[n1, n2], &[1, 4], 3).unwrap();
        smooth(&mut t, &[n2, n1], &[4], 3).unwrap();
        for (k, x) in t.iter().enumerate() {
            assert_eq!(b[(k % n2) * n1 + k / n2].to_bits(), x.to_bits());
        }
    }

    #[test]
    fn mirror_and_refusals() {
        assert_eq!(reflect(-1, 3), 0);
        assert_eq!(reflect(3, 3), 2);
        assert_eq!(reflect(-7, 3), 0);
        let mut d = vec![1.0f32; 4];
        assert!(smooth(&mut d, &[4], &[0], 1).is_err());
        assert!(smooth(&mut d, &[4], &[2], 0).is_err());
        assert!(smooth(&mut d, &[4], &[2, 2], 1).is_err());
        assert!(smooth(&mut d, &[5], &[2], 1).is_err());
        assert!(smooth::<f32>(&mut [], &[0], &[2], 1).is_err());
    }
}
