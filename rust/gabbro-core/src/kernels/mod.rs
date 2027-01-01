// the numerical kernels, one module per tool.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

pub mod window;

pub mod agc;
pub mod attr;
pub mod bandpass;
pub mod beamsteer;
pub mod clip;
pub mod convolve;
pub mod correlate;
pub mod cut;
pub mod dd;
pub mod deburst;
pub mod deco;
pub mod detrend;
pub mod dip;
pub mod disfil;
pub mod dispersion;
pub mod dix;
pub mod envelope;
pub mod eventmask;
pub mod fft;
pub mod fft1;
pub mod fft3;
pub mod filter;
pub mod firstmotion;
pub mod gain;
pub mod histogram;
pub mod r#in;
pub mod mask;
pub mod matchfilter;
pub mod math;
pub mod mutter;
pub mod nmo;
pub mod noise;
pub mod pad;
pub mod plane;
pub mod psd;
pub mod put;
pub mod pwd;
pub mod pwsmooth;
pub mod quantile;
pub mod resamp;
pub mod reverse;
pub mod rotate;
pub mod scale;
pub mod segment;
pub mod slant;
pub mod smooth;
pub mod sort;
pub mod spike;
pub mod spray;
pub(crate) mod squares;
pub mod stack;
pub mod stretch;
pub mod taper;
pub mod threshold;
pub mod timeshift;
pub mod transp;
pub mod velan;
pub mod wavelet;
pub mod winselect;
pub mod zerocross;
