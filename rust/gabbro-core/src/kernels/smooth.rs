// smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c (the blocked box sums follow
// the C tool's; the tasks and lanes are new).

use std::num::NonZeroUsize;

use rayon::prelude::*;

use crate::{Error, Real, Result, bail};

/// Rows of one line a task runs its sums over. A task starts its sums
/// afresh (2m samples, m the reduced box of [`Boxes`]) at the top of its
/// range, so the ranges depend only on the line's length and the box, and
/// the result is the same however the array is laid out or how many
/// threads run it. A box longer than the mirrored line's period takes the
/// whole line, which it sums anyway.
fn rows_per_task(n: usize, r: usize) -> usize {
    let b = Boxes::new(n, r);
    if b.q > 0 {
        n
    } else {
        b.m.saturating_mul(4).max(1 << 12).min(n)
    }
}

/// Columns of a strided pass one task carries, at most, with about 7m
/// rows of scratch for each.
fn lanes(stride: usize, n: usize, r: usize) -> usize {
    stride
        .min(512)
        .min(((1 << 15) / Boxes::new(n, r).m.max(1)).max(1))
}

/// A box of `r` samples on a mirrored line of `n`, which repeats every 2n:
/// `q` whole periods and a box of the `m` samples left over.
#[derive(Debug, Clone, Copy)]
struct Boxes {
    q: usize,
    m: usize,
}

impl Boxes {
    fn new(n: usize, r: usize) -> Boxes {
        let p = 2 * n;
        if r >= p {
            Boxes { q: r / p, m: r % p }
        } else {
            Boxes { q: 0, m: r }
        }
    }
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

/// The scratch of one task, reused from task to task, `w` lanes a row.
#[derive(Default)]
struct Sums {
    ext: Vec<f64>,
    suf: Vec<f64>,
    acc: Vec<f64>,
    period: Vec<f64>,
}

impl Sums {
    fn reset(&mut self, w: usize, rows: usize, m: usize) -> Result<()> {
        let oom = |_| Error::out_of_memory("out of memory for the box sums");
        for (v, len) in [
            (&mut self.ext, rows * w),
            (&mut self.suf, m * w),
            (&mut self.acc, w),
            (&mut self.period, w),
        ] {
            v.clear();
            v.try_reserve(len).map_err(oom)?;
            v.resize(len, 0.0);
        }
        Ok(())
    }
}

/// Row t of `u` (`w` lanes a row) becomes the sum of rows t..t+k, in
/// place, for every t with k rows from t on. Each block of k rows is
/// summed from its end (suffix sums) and the next block from its start
/// (prefix sums), and a box is one of each, so every sum adds only the
/// samples in its own box: nothing is ever taken back out, and a huge
/// sample or a NaN leaves no trace in a box without it. O(1) a sample
/// whatever k is. `suf` holds k rows and `acc` one.
fn boxes(u: &mut [f64], w: usize, rows: usize, k: usize, suf: &mut [f64], acc: &mut [f64]) {
    let suf = &mut suf[..k * w];
    let mut c = 0;
    while c + k <= rows {
        // the block's k rows, and the rows after it up to `rows`
        let (head, tail) = u[..rows * w].split_at_mut((c + k) * w);
        let block = &mut head[c * w..];
        // suffix sums, each row the one after it plus its own
        let (sufs, slast) = suf.split_at_mut((k - 1) * w);
        let (xs, xlast) = block.split_at((k - 1) * w);
        slast.copy_from_slice(xlast);
        let mut next: &[f64] = slast;
        for (srow, xrow) in sufs.chunks_exact_mut(w).zip(xs.chunks_exact(w)).rev() {
            for ((s, &t), &x) in srow.iter_mut().zip(next).zip(xrow) {
                *s = t + x;
            }
            next = srow;
        }
        block[..w].copy_from_slice(&suf[..w]);
        // prefix sums of the next block, as far as its rows reach
        acc.fill(0.0);
        let rest = block[w..].chunks_exact_mut(w).zip(suf[w..].chunks_exact(w));
        for ((orow, srow), xrow) in rest.zip(tail.chunks_exact(w)) {
            for ((a, &x), (o, &s)) in acc.iter_mut().zip(xrow).zip(orow.iter_mut().zip(srow)) {
                *a += x;
                *o = s + *a;
            }
        }
        c += k;
    }
}

/// Rows `i0..i1` of `w` side-by-side lines of length `n`, smoothed by a
/// triangle of half-width `r`: two boxes of length r, one after the other.
///
/// `B[j] = sum_{a=0}^{r-1} x[mirror(j+a-(r-1))]` and
/// `out[i] = sum_{c=0}^{r-1} B[i+c] / r^2`, which is the triangle
/// `sum_l (r-|l|)/r^2 x[mirror(i+l)]`. Each box is a blocked sum (see
/// [`boxes`]), so the cost is O(1) per sample whatever r is and an output
/// holds the rounding of its own window only. Every sample is divided by
/// r on the way into each box, so the sums stay the size of the samples.
///
/// The mirrored line repeats every 2n, so a box of r = q 2n + m samples is
/// q whole periods (sum P) and a box of m: `B = q P + B_m`, and
/// `out = (q P (r + m) + sum_{c<m} B_m[i+c]) / r^2`. Only the m-box runs,
/// so a box longer than the line costs no more than one as long as it.
///
/// `row(k)` is the `w` samples at line index k; `put(i, v)` takes output
/// row i.
#[allow(clippy::too_many_arguments)]
fn stream<'a, T: Real + 'a>(
    row: impl Fn(usize) -> &'a [T],
    w: usize,
    n: usize,
    r: usize,
    (i0, i1): (usize, usize),
    sums: &mut Sums,
    mut put: impl FnMut(usize, &[f64]),
) -> Result<()> {
    let Boxes { q, m } = Boxes::new(n, r);
    let rf = r as f64;
    let len = i1 - i0;
    let h = m.saturating_sub(1);
    sums.reset(w, len + 2 * h, m.max(1))?;
    let Sums {
        ext,
        suf,
        acc,
        period,
    } = sums;
    // q whole periods: every sample twice per period, q (r + m) / r of
    // them in each output once both boxes have divided by r
    if q > 0 {
        for k in 0..n {
            for (p, &v) in period.iter_mut().zip(row(k)) {
                let v: f64 = v.as_();
                *p += v / rf;
                *p += v / rf;
            }
        }
        let times = q as f64 * ((r + m) as f64 / rf);
        period.iter_mut().for_each(|p| *p *= times);
    }
    if m == 0 {
        // whole periods only: every output is the same
        for i in i0..i1 {
            put(i, period);
        }
        return Ok(());
    }
    let ni = n as isize;
    for (t, e) in ext.chunks_exact_mut(w).enumerate() {
        let j = (i0 + t) as isize - h as isize;
        for (e, &v) in e.iter_mut().zip(row(reflect(j, ni))) {
            *e = v.as_() / rf;
        }
    }
    boxes(ext, w, len + 2 * h, m, suf, acc);
    ext[..(len + h) * w].iter_mut().for_each(|b| *b /= rf);
    boxes(ext, w, len + h, m, suf, acc);
    for (t, e) in ext.chunks_exact_mut(w).take(len).enumerate() {
        for (e, &p) in e.iter_mut().zip(period.iter()) {
            *e += p;
        }
        put(i0 + t, e);
    }
    Ok(())
}

/// One pass of the triangle `r` along an axis of length `n` whose samples
/// are `stride` apart, `src` into `dst`.
fn pass<T: Real>(src: &[T], dst: &mut [T], stride: usize, n: usize, r: usize) -> Result<()> {
    let blk = stride * n;
    let rows = rows_per_task(n, r);
    if stride == 1 {
        // every task is a run of one line, contiguous in `dst`
        let tasks: Vec<(usize, usize, &mut [T])> = dst
            .chunks_mut(n)
            .enumerate()
            .flat_map(|(l, d)| {
                d.chunks_mut(rows)
                    .enumerate()
                    .map(move |(q, d)| (l * n, q * rows, d))
            })
            .collect();
        return tasks
            .into_par_iter()
            .try_for_each_init(Sums::default, |sums, (base, i0, d)| {
                let row = |k: usize| &src[base + k..base + k + 1];
                stream(row, 1, n, r, (i0, i0 + d.len()), sums, |i, v| {
                    d[i - i0] = T::of_f64(v[0])
                })
            });
    }
    // a strided axis: every task is a run of rows of a few columns, each
    // row its own slice of `dst`
    let w = lanes(stride, n, r);
    let mut tasks: Vec<(usize, usize, usize, Vec<&mut [T]>)> = Vec::new();
    for (bk, block) in dst.chunks_mut(blk).enumerate() {
        for (q, run) in block.chunks_mut(rows * stride).enumerate() {
            let first = tasks.len();
            for j0 in (0..stride).step_by(w) {
                tasks.push((bk * blk + j0, q * rows, run.len() / stride, Vec::new()));
            }
            for line in run.chunks_mut(stride) {
                for (t, cols) in line.chunks_mut(w).enumerate() {
                    tasks[first + t].3.push(cols);
                }
            }
        }
    }
    tasks
        .into_par_iter()
        .try_for_each_init(Sums::default, |sums, (base, i0, len, mut out)| {
            let cols = out[0].len();
            let row = |k: usize| &src[base + k * stride..base + k * stride + cols];
            stream(row, cols, n, r, (i0, i0 + len), sums, |i, v| {
                for (o, &a) in out[i - i0].iter_mut().zip(v) {
                    *o = T::of_f64(a);
                }
            })
        })
}

/// Triangle smoothing of `data`, a contiguous array with axis 1 fastest with axis lengths `shape`, in place.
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
/// applied `repeat` times. The C tool `gb smooth` sums the same boxes in
/// the same blocks, so the two agree to rounding.
///
/// `rect` may be shorter than `shape` (missing axes are 1). Refused: an
/// empty array, a length that is not the product of `shape`, or more
/// `rect` than axes.
pub fn smooth<T: Real>(
    data: &mut [T],
    shape: &[usize],
    rect: &[NonZeroUsize],
    repeat: NonZeroUsize,
) -> Result<()> {
    if rect.len() > shape.len() {
        bail!("axis {} outside the input's {}", rect.len(), shape.len());
    }
    let total = shape.iter().try_fold(1usize, |a, &n| a.checked_mul(n));
    if total != Some(data.len()) {
        bail!("{} samples do not fill the shape {shape:?}", data.len());
    }
    if data.is_empty() {
        bail!("the input holds nothing to smooth");
    }
    if rect.iter().all(|r| r.get() == 1) {
        return Ok(());
    }

    let mut work: Vec<T> = Vec::new();
    if work.try_reserve_exact(data.len()).is_err() {
        return Err(Error::out_of_memory("out of memory for the working copy"));
    }
    work.resize(data.len(), T::zero());

    // each pass reads one buffer and writes the other
    let mut in_data = true;
    for _ in 0..repeat.get() {
        let mut stride = 1;
        for (r, &n) in rect.iter().zip(shape) {
            let r = r.get();
            if r != 1 {
                let (src, dst): (&[T], &mut [T]) = if in_data {
                    (&*data, &mut work[..])
                } else {
                    (&work[..], &mut *data)
                };
                pass(src, dst, stride, n, r)?;
                in_data = !in_data;
            }
            stride *= n;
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

    /// the kernel with plain counts, every one of them at least 1
    fn smooth<T: Real>(
        data: &mut [T],
        shape: &[usize],
        rect: &[usize],
        repeat: usize,
    ) -> Result<()> {
        let rect: Vec<NonZeroUsize> = rect
            .iter()
            .map(|&r| NonZeroUsize::new(r).unwrap())
            .collect();
        super::smooth(data, shape, &rect, NonZeroUsize::new(repeat).unwrap())
    }

    #[test]
    fn spike_becomes_triangle() {
        let mut d = vec![0.0f32, 0.0, 1.0, 0.0, 0.0];
        smooth(&mut d, &[5], &[2], 1).unwrap();
        assert_eq!(d, vec![0.0, 0.25, 0.5, 0.25, 0.0]);
    }

    #[test]
    fn double_is_the_same_sum_unrounded() {
        let a: Vec<f64> = (0..6 * 5)
            .map(|k| ((k * 29) % 13) as f64 * 0.1 - 0.6)
            .collect();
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
                    .map(|l| {
                        (rr - l.abs()) as f64 / (r * r) as f64
                            * cur[base + reflect(i as isize + l, n as isize) * stride]
                    })
                    .sum();
            }
            cur = out;
        }
        cur
    }

    #[test]
    fn matches_the_triangle_on_every_axis_and_any_rect() {
        let shape = [7, 5, 4];
        let x: Vec<f64> = (0..140)
            .map(|k| ((k * 7919) % 101) as f64 / 7.0 - 6.0)
            .collect();
        for rect in [
            vec![3],
            vec![1, 4],
            vec![2, 1, 3],
            vec![9, 12, 1],
            vec![1, 1, 6],
        ] {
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
        let x: Vec<f64> = (0..n)
            .map(|k| 1e6 + ((k * 7919) % 1009) as f64 * 1e-3)
            .collect();
        let mut d = x.clone();
        smooth(&mut d, &[n], &[37], 1).unwrap();
        let want = brute(&x[n - 400..], &[400], &[37]);
        for (a, b) in d[n - 300..n - 100].iter().zip(&want[100..300]) {
            assert!((a - b).abs() < 1e-9, "{a} vs {b}");
        }
        // across the seam where one task's run ends and the next begins
        let seam = rows_per_task(n, 37);
        let want = brute(&x[seam - 200..seam + 200], &[400], &[37]);
        for (a, b) in d[seam - 100..seam + 100].iter().zip(&want[100..300]) {
            assert!((a - b).abs() < 1e-9, "{a} vs {b}");
        }
    }

    #[test]
    fn many_columns_split_across_tasks() {
        // more columns than one task carries, and a box wide enough to
        // narrow the tasks further
        for (shape, rect) in [([600, 9], [1, 4]), ([70, 400], [1, 700])] {
            let x: Vec<f64> = (0..shape[0] * shape[1])
                .map(|k| ((k * 7919) % 101) as f64 - 50.0)
                .collect();
            assert!(lanes(shape[0], shape[1], rect[1]) < shape[0]);
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-11, "{shape:?} {rect:?}: {a} vs {b}");
            }
        }
    }

    #[test]
    fn a_bad_sample_stays_inside_its_triangle() {
        // a NaN or an infinity reaches the 2r-1 samples around it, as the
        // direct sum has it, and no further
        for (bad, at, want) in [
            (f64::NAN, 10, f64::NAN),
            (f64::INFINITY, 10, f64::INFINITY),
            (f64::NEG_INFINITY, 500, f64::NEG_INFINITY),
        ] {
            for (shape, rect) in [(vec![1000], vec![3]), (vec![4, 1000], vec![1, 3])] {
                let lanes = if shape.len() == 1 { 1 } else { shape[0] };
                let mut x = vec![1.0f64; shape.iter().product()];
                x[at * lanes] = bad;
                let want_all = brute(&x, &shape, &rect);
                let mut d = x.clone();
                smooth(&mut d, &shape, &rect, 1).unwrap();
                for (k, (a, b)) in d.iter().zip(&want_all).enumerate() {
                    let same = (a.is_nan() && b.is_nan()) || a == b || (a - b).abs() < 1e-12;
                    assert!(same, "{bad} {shape:?} sample {k}: {a} vs {b}");
                }
                assert_eq!(
                    d.iter().filter(|v| !v.is_finite()).count(),
                    5,
                    "{bad} {shape:?}"
                );
                assert!(d[at * lanes].is_nan() == want.is_nan());
            }
        }
        // +inf and -inf in one triangle make a NaN, as the sum does
        let mut x = vec![0.0f64; 20];
        (x[5], x[6]) = (f64::INFINITY, f64::NEG_INFINITY);
        smooth(&mut x, &[20], &[2], 1).unwrap();
        assert!(x[5].is_nan() && x[4] == f64::INFINITY && x[7] == f64::NEG_INFINITY);
    }

    #[test]
    fn small_samples_stay_whole_beside_a_huge_one() {
        // one sample of 1e30 among samples of 1e-5, in f32 as the reference
        // suite has it: past the reach of the large one, an output is the
        // sum of its own window, so none of the large one's rounding is left
        let n = 3000;
        let x: Vec<f32> = (0..n)
            .map(|k| {
                if k == 1000 {
                    1e30
                } else {
                    (((k * 7919) % 101) as f32 - 50.0) * 2e-7
                }
            })
            .collect();
        let x64: Vec<f64> = x.iter().map(|&v| v as f64).collect();
        for r in [10, 300] {
            let mut d = x.clone();
            smooth(&mut d, &[n], &[r], 1).unwrap();
            let want = brute(&x64, &[n], &[r]);
            for k in (0..n).filter(|&k| k.abs_diff(1000) >= r) {
                let (a, b) = (d[k] as f64, want[k]);
                assert!(
                    (a - b).abs() <= 1e-6 * b.abs() + 1e-12,
                    "r {r} sample {k}: {a} vs {b}"
                );
            }
        }
    }

    #[test]
    fn a_box_longer_than_the_line_is_whole_periods_and_the_rest() {
        // r = q 2n + m with m = 0 and m > 0, on axis 1 and a strided axis
        for (shape, rect) in [
            (vec![7], vec![30]),
            (vec![7], vec![28]),
            (vec![3, 5], vec![1, 9000]),
            (vec![4, 6], vec![13, 25]),
        ] {
            let x: Vec<f64> = (0..shape.iter().product())
                .map(|k| ((k * 7919) % 101) as f64 - 50.0)
                .collect();
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-11, "{shape:?} {rect:?}: {a} vs {b}");
            }
        }
    }

    #[test]
    fn huge_samples_do_not_overflow_the_sums() {
        let mut x = vec![1e306f64; 100];
        smooth(&mut x, &[100], &[50], 1).unwrap();
        assert!(
            x.iter().all(|&v| (v / 1e306 - 1.0).abs() < 1e-12),
            "{}",
            x[0]
        );
        let mut y = vec![2.0f32; 3];
        smooth(&mut y, &[3], &[1 << 33], 1).unwrap();
        assert!(y.iter().all(|&v| (v - 2.0).abs() < 1e-5), "{y:?}");
    }

    #[test]
    fn mirror_and_refusals() {
        assert_eq!(reflect(-1, 3), 0);
        assert_eq!(reflect(3, 3), 2);
        assert_eq!(reflect(-7, 3), 0);
        let mut d = vec![1.0f32; 4];
        assert!(smooth(&mut d, &[4], &[2, 2], 1).is_err());
        assert!(smooth(&mut d, &[5], &[2], 1).is_err());
        assert!(smooth::<f32>(&mut [], &[0], &[2], 1).is_err());
    }
}
