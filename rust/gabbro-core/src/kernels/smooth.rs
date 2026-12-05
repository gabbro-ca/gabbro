// smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c (the sums are new: two running
// boxes in place of the C tool's direct sum over every lag).

use rayon::prelude::*;

use crate::{bail, Error, Real, Result};

/// Rows of one line a task runs its sums over. A task starts its sums
/// afresh (2r samples) at the top of its range, so the ranges depend only
/// on the line's length and the box, and the result is the same however
/// the array is laid out or how many threads run it.
fn rows_per_task(r: usize) -> usize {
    (4 * r).max(1 << 12)
}

/// Columns of a strided pass one task carries, at most, with a ring of r
/// rows of sums for each.
fn lanes(stride: usize, r: usize) -> usize {
    stride.min(512).min(((1 << 15) / r).max(1))
}

/// Mirror an index into 0..n-1 about the half-sample outside each end
/// (-1 maps to 0, n maps to n-1); the mirrored line repeats with
/// period 2n, so any index lands in one step.
#[inline(always)]
fn reflect(i: isize, n: isize) -> usize {
    let p = 2 * n;
    let m = i.rem_euclid(p);
    (if m < n { m } else { p - 1 - m }) as usize
}

/// `s + c += x` without losing what `s` can't hold (Knuth's two-sum, `c`
/// carries the error).
#[inline(always)]
fn add(s: &mut f64, c: &mut f64, x: f64) {
    let t = *s + x;
    let z = t - *s;
    *c += (*s - (t - z)) + (x - z);
    *s = t;
}

/// The sums of one task, reused from task to task.
#[derive(Default)]
struct Sums {
    s1: Vec<f64>,
    c1: Vec<f64>,
    s2: Vec<f64>,
    c2: Vec<f64>,
    b: Vec<f64>,
    ring: Vec<f64>,
    out: Vec<f64>,
}

impl Sums {
    fn reset(&mut self, w: usize, r: usize) -> Result<()> {
        let oom = |_| Error::out_of_memory("out of memory for the running sums");
        for v in [&mut self.s1, &mut self.c1, &mut self.s2, &mut self.c2, &mut self.b, &mut self.out] {
            v.clear();
            v.try_reserve(w).map_err(oom)?;
            v.resize(w, 0.0);
        }
        self.ring.clear();
        self.ring.try_reserve(w * r).map_err(oom)?;
        self.ring.resize(w * r, 0.0);
        Ok(())
    }
}

/// Rows `i0..i1` of `w` side-by-side lines of length `n`, smoothed by a
/// triangle of half-width `r`: two boxes of length r, one after the other.
///
/// `B[j] = sum_{a=0}^{r-1} x[mirror(j+a-(r-1))]` and
/// `out[i] = sum_{c=0}^{r-1} B[i+c] / r^2`, which is the triangle
/// `sum_l (r-|l|)/r^2 x[mirror(i+l)]`. Each box is a running sum (add the
/// sample coming in, take away the one going out) carried with its
/// rounding error, so the cost is O(1) per sample whatever r is and a long
/// line does not drift. `row(m)` is the `w` samples at line index m;
/// `put(i, v)` takes output row i.
fn stream<'a, T: Real + 'a>(
    row: impl Fn(usize) -> &'a [T],
    n: usize,
    r: usize,
    (i0, i1): (usize, usize),
    sums: &mut Sums,
    mut put: impl FnMut(usize, &[f64]),
) {
    let ni = n as isize;
    let lag = r as isize - 1;
    let x = |j: isize| row(reflect(j, ni));
    let Sums { s1, c1, s2, c2, b, ring, out } = sums;
    let rr = (r * r) as f64;
    for a in 0..r as isize {
        for ((s, c), v) in s1.iter_mut().zip(c1.iter_mut()).zip(x(i0 as isize + a - lag)) {
            add(s, c, v.as_());
        }
    }
    let w = b.len();
    for j in i0..i1 + r - 1 {
        let ji = j as isize;
        if j > i0 {
            // B[j] = B[j-1] + x[j] - x[j-r]
            for (((s, c), v), u) in s1.iter_mut().zip(c1.iter_mut()).zip(x(ji)).zip(x(ji - r as isize)) {
                add(s, c, v.as_());
                add(s, c, -u.as_());
            }
        }
        for ((bv, s), c) in b.iter_mut().zip(s1.iter()).zip(c1.iter()) {
            *bv = s + c;
        }
        let k = (j - i0) % r;
        let slot = &mut ring[k * w..(k + 1) * w];
        let full = j - i0 >= r;
        for (((s, c), bv), old) in s2.iter_mut().zip(c2.iter_mut()).zip(b.iter()).zip(slot.iter_mut()) {
            if full {
                add(s, c, -*old);
            }
            add(s, c, *bv);
            *old = *bv;
        }
        if j - i0 + 1 >= r {
            for ((o, s), c) in out.iter_mut().zip(s2.iter()).zip(c2.iter()) {
                *o = (s + c) / rr;
            }
            put(j + 1 - r, out);
        }
    }
}

/// One pass of the triangle `r` along an axis of length `n` whose samples
/// are `stride` apart, `src` into `dst`.
fn pass<T: Real>(src: &[T], dst: &mut [T], stride: usize, n: usize, r: usize) -> Result<()> {
    let blk = stride * n;
    let rows = rows_per_task(r).min(n);
    if stride == 1 {
        // every task is a run of one line, contiguous in `dst`
        let tasks: Vec<(usize, usize, &mut [T])> = dst
            .chunks_mut(n)
            .enumerate()
            .flat_map(|(l, d)| d.chunks_mut(rows).enumerate().map(move |(q, d)| (l * n, q * rows, d)))
            .collect();
        return tasks.into_par_iter().try_for_each_init(Sums::default, |sums, (base, i0, d)| {
            sums.reset(1, r)?;
            let row = |m: usize| &src[base + m..base + m + 1];
            stream(row, n, r, (i0, i0 + d.len()), sums, |i, v| d[i - i0] = T::of_f64(v[0]));
            Ok(())
        });
    }
    // a strided axis: every task is a run of rows of a few columns, each
    // row its own slice of `dst`
    let w = lanes(stride, r);
    let mut tasks: Vec<(usize, usize, usize, Vec<&mut [T]>)> = Vec::new();
    for (bk, block) in dst.chunks_mut(blk).enumerate() {
        for (q, run) in block.chunks_mut(rows * stride).enumerate() {
            let first = tasks.len();
            for (t, j0) in (0..stride).step_by(w).enumerate() {
                tasks.push((bk * blk + j0, q * rows, run.len() / stride, Vec::new()));
                debug_assert_eq!(tasks[first + t].0 % stride, j0 % stride);
            }
            for line in run.chunks_mut(stride) {
                for (t, cols) in line.chunks_mut(w).enumerate() {
                    tasks[first + t].3.push(cols);
                }
            }
        }
    }
    tasks.into_par_iter().try_for_each_init(Sums::default, |sums, (base, i0, len, mut out)| {
        let cols = out[0].len();
        sums.reset(cols, r)?;
        let row = |m: usize| &src[base + m * stride..base + m * stride + cols];
        stream(row, n, r, (i0, i0 + len), sums, |i, v| {
            for (o, &a) in out[i - i0].iter_mut().zip(v) {
                *o = T::of_f64(a);
            }
        });
        Ok(())
    })
}

/// Triangle smoothing of `data`, a contiguous array in RSF order (axis 1
/// fastest) with axis lengths `shape`, in place.
///
/// For each axis `k` whose `rect[k]` (r) is above 1, every line along
/// that axis becomes
///
/// `out[i] = sum_{l=-(r-1)}^{r-1} (r-|l|)/r^2 * in[mirror(i+l)]`
///
/// computed in f64 as two boxes of length r (see [`stream`]), O(1) per
/// sample whatever r is, and rounded to `T` once per sample per axis. The
/// edges mirror about the half-sample outside each end (-1 is 0, n is
/// n-1, periodic with period 2n), so a constant stays constant. Axes run
/// 1, 2, ... in turn, each on the previous result, and the whole sweep is
/// applied `repeat` times. The C tool `gb smooth` sums the 2r-1 lags
/// directly, so the two agree to rounding.
///
/// `rect` may be shorter than `shape` (missing axes are 1). Refused: an
/// empty array, a length that is not the product of `shape`, more
/// `rect` than axes, or a `rect` or `repeat` below 1.
pub fn smooth<T: Real>(data: &mut [T], shape: &[usize], rect: &[usize], repeat: usize) -> Result<()> {
    if rect.len() > shape.len() {
        bail!("axis {} outside the input's {}", rect.len(), shape.len());
    }
    for (k, &r) in rect.iter().enumerate() {
        if r < 1 {
            bail!("rect{}={r} must be positive", k + 1);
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

    let mut work: Vec<T> = Vec::new();
    if work.try_reserve_exact(data.len()).is_err() {
        return Err(Error::out_of_memory("out of memory for the working copy"));
    }
    work.resize(data.len(), T::zero());

    // each pass reads one buffer and writes the other
    let mut in_data = true;
    for _ in 0..repeat {
        for (k, &r) in rect.iter().enumerate() {
            if r == 1 {
                continue;
            }
            let n = shape[k];
            let stride: usize = shape[..k].iter().product();
            let (src, dst): (&[T], &mut [T]) = if in_data { (&*data, &mut work[..]) } else { (&work[..], &mut *data) };
            pass(src, dst, stride, n, r)?;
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

    /// The triangle straight from its definition: every lag, mirrored edges.
    fn brute(x: &[f64], shape: &[usize], rect: &[usize]) -> Vec<f64> {
        let mut cur = x.to_vec();
        for (k, &r) in rect.iter().enumerate() {
            let n = shape[k];
            let stride: usize = shape[..k].iter().product();
            let rr = r as isize;
            let mut out = vec![0.0; cur.len()];
            for (p, o) in out.iter_mut().enumerate() {
                let (i, base) = ((p / stride) % n, p - ((p / stride) % n) * stride);
                *o = (1 - rr..rr)
                    .map(|l| (rr - l.abs()) as f64 / (r * r) as f64 * cur[base + reflect(i as isize + l, n as isize) * stride])
                    .sum();
            }
            cur = out;
        }
        cur
    }

    #[test]
    fn matches_the_triangle_on_every_axis_and_any_rect() {
        let shape = [7, 5, 4];
        let x: Vec<f64> = (0..140).map(|k| ((k * 7919) % 101) as f64 / 7.0 - 6.0).collect();
        for rect in [vec![3], vec![1, 4], vec![2, 1, 3], vec![9, 12, 1], vec![1, 1, 6]] {
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-13, "rect {rect:?}: {a} vs {b}");
            }
        }
    }

    #[test]
    fn a_long_line_does_not_drift() {
        // a big offset under small wiggles, along a line much longer than
        // the box: the running sums must not lose the wiggles
        let n = 200_000;
        let x: Vec<f64> = (0..n).map(|k| 1e6 + ((k * 7919) % 1009) as f64 * 1e-3).collect();
        let mut d = x.clone();
        smooth(&mut d, &[n], &[37], 1).unwrap();
        let want = brute(&x[n - 400..], &[400], &[37]);
        for (a, b) in d[n - 300..n - 100].iter().zip(&want[100..300]) {
            assert!((a - b).abs() < 1e-9, "{a} vs {b}");
        }
        // across the seam where one task's run ends and the next begins
        let seam = rows_per_task(37);
        let want = brute(&x[seam - 200..seam + 200], &[400], &[37]);
        for (a, b) in d[seam - 100..seam + 100].iter().zip(&want[100..300]) {
            assert!((a - b).abs() < 1e-9, "{a} vs {b}");
        }
    }

    #[test]
    fn many_columns_split_across_tasks() {
        // more columns than one task carries, and a box wide enough to
        // narrow the tasks further
        for (shape, rect) in [([600, 9], [1, 4]), ([70, 3], [1, 9000])] {
            let x: Vec<f64> = (0..shape[0] * shape[1]).map(|k| ((k * 7919) % 101) as f64 - 50.0).collect();
            assert!(lanes(shape[0], rect[1]) < shape[0]);
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-11, "{shape:?} {rect:?}: {a} vs {b}");
            }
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
