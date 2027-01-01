// noise: random noise added to the data or put in its place, from a seeded
// splitmix64 generator and Marsaglia's polar method.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/noise/main.c (its generator and draws, step
// for step, so one seed gives the C tool's numbers).

use crate::{Real, Result, bail};

/// The distribution of the noise.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Kind {
    /// normal, of a variance (`--var`)
    #[default]
    Normal,
    /// uniform, of a half-width (`--range`)
    Uniform,
}

impl Kind {
    /// The names, as the C tool's type= has them.
    pub const NAMES: [&str; 2] = ["normal", "uniform"];
}

impl std::str::FromStr for Kind {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Kind> {
        Ok(match s {
            "normal" => Kind::Normal,
            "uniform" => Kind::Uniform,
            _ => bail!("no --type named '{s}'"),
        })
    }
}

/// What noise to draw, and whether it replaces the data.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Noise {
    pub kind: Kind,
    /// the seed, which is the generator's 64 bits of state as they start
    pub seed: i64,
    /// variance of the normal noise
    pub var: f64,
    /// half-width of the uniform noise
    pub range: f64,
    pub mean: f64,
    /// replace the data instead of adding to it
    pub rep: bool,
}

impl Noise {
    /// Refuses a negative variance.
    pub fn validate(&self) -> Result<()> {
        if self.var < 0.0 {
            bail!("--var must not be negative");
        }
        Ok(())
    }
}

/// splitmix64: one 64-bit state, one mix per draw.
fn next64(s: &mut u64) -> u64 {
    *s = s.wrapping_add(0x9e37_79b9_7f4a_7c15);
    let mut z = *s;
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    z ^ (z >> 31)
}

/// Uniform in [0, 1), from the top 53 bits.
fn next_unit(s: &mut u64) -> f64 {
    (next64(s) >> 11) as f64 * (1.0 / 9007199254740992.0)
}

/// The generator's state: the 64-bit state and the spare normal the
/// polar method makes beside each one it returns.
#[derive(Debug, Clone)]
pub struct Draws {
    noise: Noise,
    sdev: f64,
    s: u64,
    spare: Option<f64>,
}

impl Draws {
    pub fn new(noise: Noise) -> Self {
        Draws {
            noise,
            sdev: noise.var.sqrt(),
            s: noise.seed as u64,
            spare: None,
        }
    }

    fn next_normal(&mut self) -> f64 {
        if let Some(v) = self.spare.take() {
            return v;
        }
        let (mut u, mut v, mut m);
        loop {
            u = 2.0 * next_unit(&mut self.s) - 1.0;
            v = 2.0 * next_unit(&mut self.s) - 1.0;
            m = u * u + v * v;
            if !(m >= 1.0 || m == 0.0) {
                break;
            }
        }
        m = (-2.0 * m.ln() / m).sqrt();
        self.spare = Some(v * m);
        u * m
    }

    /// The next draw, in double.
    pub fn draw(&mut self) -> f64 {
        let k = &self.noise;
        let (mean, range) = (k.mean, k.range);
        mean + match k.kind {
            Kind::Normal => self.sdev * self.next_normal(),
            Kind::Uniform => range * (2.0 * next_unit(&mut self.s) - 1.0),
        }
    }

    /// The next `v.len()` draws added to the samples (or put in their
    /// place), in double, a float sample widened and narrowed once.
    pub fn apply<T: Real>(&mut self, v: &mut [T]) {
        for x in v.iter_mut() {
            let n = self.draw();
            *x = T::of_f64(if self.noise.rep { n } else { x.as_() + n });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn noise(kind: Kind, seed: i64) -> Noise {
        Noise {
            kind,
            seed,
            var: 1.0,
            range: 1.0,
            mean: 0.0,
            rep: true,
        }
    }

    #[test]
    fn splitmix64_from_zero() {
        // the first outputs of splitmix64 seeded with 0, as published
        let mut s = 0u64;
        assert_eq!(next64(&mut s), 0xe220_a839_7b1d_cdaf);
        assert_eq!(next64(&mut s), 0x6e78_9e6a_a1b9_65f4);
    }

    #[test]
    fn one_seed_one_sequence_and_float_takes_it_narrowed() {
        let mut a = [0.0f64; 9];
        let mut b = [0.0f32; 9];
        Draws::new(noise(Kind::Normal, 5)).apply(&mut a);
        Draws::new(noise(Kind::Normal, 5)).apply(&mut b);
        assert!(a.iter().zip(&b).all(|(x, y)| *x as f32 == *y));
        let mut c = [0.0f64; 9];
        Draws::new(noise(Kind::Normal, 6)).apply(&mut c);
        assert_ne!(a, c);
    }

    #[test]
    fn uniform_stays_in_its_range_and_adding_adds() {
        let mut d = Draws::new(Noise {
            range: 0.5,
            ..noise(Kind::Uniform, -3)
        });
        assert!((0..1000).all(|_| d.draw().abs() <= 0.5));
        let mut v = [10.0f64; 4];
        let mut r = [0.0f64; 4];
        Draws::new(Noise {
            rep: false,
            ..noise(Kind::Uniform, 1)
        })
        .apply(&mut v);
        Draws::new(noise(Kind::Uniform, 1)).apply(&mut r);
        assert!(v.iter().zip(&r).all(|(x, y)| *x == 10.0 + y));
        assert!(
            Noise {
                var: -1.0,
                ..noise(Kind::Normal, 0)
            }
            .validate()
            .is_err()
        );
    }
}
