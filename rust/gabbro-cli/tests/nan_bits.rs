// a NaN's bits through the gb binary (ADR 0083, amended for issue #707):
// a tool that only moves samples keeps each NaN as it came, and a tool
// that computes them writes every NaN as the one pattern, whatever the
// cpu made of it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const GB: &str = env!("CARGO_BIN_EXE_gb");
const SEP: &[u8] = b"\x0c\x0c\x04";

/// NaNs of both signs, quiet and signaling, with and without a payload
/// (x86-64 makes 0xFFC00000 and arm64 0x7FC00000, so each is the other's
/// stranger), among ordinary samples, an infinity and a zero.
const F32: [u32; 8] = [
    0x7FC0_0001,
    0xFFC0_0000,
    0x7F80_0001,
    0xFF81_2345,
    0x7FC0_0000,
    0x3F80_0000,
    0x7F80_0000,
    0xC040_0000,
];
const F64: [u64; 8] = [
    0x7FF8_0000_0000_0001,
    0xFFF8_0000_0000_0000,
    0x7FF0_0000_0000_0001,
    0xFFF0_0000_0001_2345,
    0x7FF8_0000_0000_0000,
    0x3FF0_0000_0000_0000,
    0x7FF0_0000_0000_0000,
    0xC008_0000_0000_0000,
];

fn workdir(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR"))
        .join("nan_bits")
        .join(name);
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    d
}

fn gb(dir: &Path, args: &[&str]) {
    let o = Command::new(GB)
        .args(args)
        .current_dir(dir)
        .env("HOME", dir.join("home"))
        .env("XDG_CACHE_HOME", dir.join("cache"))
        .env("LOCALAPPDATA", dir.join("appdata"))
        .output()
        .unwrap();
    assert!(
        o.status.success(),
        "gb {args:?}: {}",
        String::from_utf8_lossy(&o.stderr)
    );
}

/// A packed RSF file `name` in `dir`: the samples twice over, as two
/// traces (of 8 samples, or 4 complex ones), in `format` (each sample
/// in host order).
fn input(dir: &Path, name: &str, format: &str, bytes: &[u8]) {
    let n1 = if format.ends_with("complex") { 4 } else { 8 };
    let mut v =
        format!("n1={n1}\nn2=2\nd1=0.004\ndata_format=\"{format}\"\nin=\"stdin\"\n").into_bytes();
    v.extend_from_slice(SEP);
    v.extend_from_slice(bytes);
    v.extend_from_slice(bytes);
    fs::write(dir.join(name), v).unwrap();
}

/// The binary of the packed RSF output `name`, in samples of `w` bytes.
fn output(dir: &Path, name: &str) -> Vec<u8> {
    let raw = fs::read(dir.join(name)).unwrap();
    let k = raw
        .windows(3)
        .position(|w| w == SEP)
        .expect("a packed output");
    raw[k + 3..].to_vec()
}

fn floats(b: &[u8]) -> Vec<u32> {
    b.as_chunks::<4>()
        .0
        .iter()
        .map(|&c| u32::from_ne_bytes(c))
        .collect()
}

fn doubles(b: &[u8]) -> Vec<u64> {
    b.as_chunks::<8>()
        .0
        .iter()
        .map(|&c| u64::from_ne_bytes(c))
        .collect()
}

/// The commands that only move samples: every NaN out is one that came in.
fn movers() -> Vec<Vec<&'static str>> {
    vec![
        vec!["cp"],
        vec!["window", "--f=1=2", "--n=1=5"],
        vec!["reverse", "--which=1"],
        vec!["transp"],
        vec!["rotate", "--rot=1=3"],
        vec!["pad", "--beg=1=2"],
        vec!["cut", "--f=1=6"],
        vec!["put", "--label1=x"],
        vec!["segment", "--len=4", "--hop=2"],
        vec!["spray", "--axis=2", "--n=3"],
        vec!["sort", "--no-absolute"],
        vec![
            "chain",
            "--",
            "window",
            "--n=1=6",
            ":",
            "reverse",
            "--which=1",
        ],
    ]
}

/// The commands that compute: every NaN out is the one pattern.
fn computers() -> Vec<Vec<&'static str>> {
    vec![
        vec!["scale", "--dscale=1"],
        vec!["scale", "--axis=2"],
        vec!["sort"],
        vec!["clip", "--clip=2"],
        vec![
            "chain",
            "--",
            "window",
            "--n=1=6",
            ":",
            "scale",
            "--dscale=1",
        ],
    ]
}

fn run(dir: &Path, cmd: &[&str], inp: &str) {
    let mut args: Vec<&str> = vec![cmd[0]];
    args.extend([inp, "-o", "o.rsf"]);
    args.extend(&cmd[1..]);
    gb(dir, &args);
}

#[test]
fn a_tool_that_moves_samples_keeps_each_nans_bits() {
    let dir = workdir("moves");
    let f: Vec<u8> = F32.iter().flat_map(|b| b.to_ne_bytes()).collect();
    let d: Vec<u8> = F64.iter().flat_map(|b| b.to_ne_bytes()).collect();
    input(&dir, "f.rsf", "native_float", &f);
    input(&dir, "d.rsf", "native_double", &d);
    for cmd in movers() {
        // each sample one that came in, and a NaN other than the one
        // pattern among them, so a mover that rewrote NaNs would fail
        run(&dir, &cmd, "f.rsf");
        let out = floats(&output(&dir, "o.rsf"));
        for &b in &out {
            assert!(F32.contains(&b) || b == 0, "{cmd:?} on float wrote {b:#x}");
        }
        let kept = |b: &u32| f32::from_bits(*b).is_nan() && *b != 0x7FC0_0000;
        assert!(out.iter().any(kept), "{cmd:?} on float kept no NaN's bits");
        run(&dir, &cmd, "d.rsf");
        let out = doubles(&output(&dir, "o.rsf"));
        for &b in &out {
            assert!(F64.contains(&b) || b == 0, "{cmd:?} on double wrote {b:#x}");
        }
        let kept = |b: &u64| f64::from_bits(*b).is_nan() && *b != 0x7FF8_0000_0000_0000;
        assert!(out.iter().any(kept), "{cmd:?} on double kept no NaN's bits");
    }
    // a copy to a store, a stream or xdr RSF and back
    for (via, form) in [
        ("o.zarr", None),
        ("o.arrows", None),
        ("x.rsf", Some("--rsf-form=xdr")),
    ] {
        let mut args = vec!["cp", "f.rsf", "-o", via];
        args.extend(form);
        gb(&dir, &args);
        gb(&dir, &["cp", via, "-o", "o.rsf"]);
        assert_eq!(floats(&output(&dir, "o.rsf")), [F32, F32].concat(), "{via}");
    }
    // dd to its own type moves; to another, it computes
    gb(&dir, &["dd", "f.rsf", "-o", "o.rsf", "--type=float"]);
    assert_eq!(floats(&output(&dir, "o.rsf")), [F32, F32].concat());
}

#[test]
fn a_tool_that_computes_writes_every_nan_as_the_one_pattern() {
    let dir = workdir("computes");
    let f: Vec<u8> = F32.iter().flat_map(|b| b.to_ne_bytes()).collect();
    let d: Vec<u8> = F64.iter().flat_map(|b| b.to_ne_bytes()).collect();
    input(&dir, "f.rsf", "native_float", &f);
    input(&dir, "d.rsf", "native_double", &d);
    for cmd in computers() {
        run(&dir, &cmd, "f.rsf");
        let out = floats(&output(&dir, "o.rsf"));
        assert!(
            out.iter().any(|&b| f32::from_bits(b).is_nan()),
            "{cmd:?}: no nan"
        );
        for b in out.into_iter().filter(|&b| f32::from_bits(b).is_nan()) {
            assert_eq!(b, 0x7FC0_0000, "{cmd:?} on float");
        }
        run(&dir, &cmd, "d.rsf");
        let out = doubles(&output(&dir, "o.rsf"));
        assert!(
            out.iter().any(|&b| f64::from_bits(b).is_nan()),
            "{cmd:?}: no nan"
        );
        for b in out.into_iter().filter(|&b| f64::from_bits(b).is_nan()) {
            assert_eq!(b, 0x7FF8_0000_0000_0000, "{cmd:?} on double");
        }
    }
    gb(&dir, &["dd", "f.rsf", "-o", "o.rsf", "--type=double"]);
    let out = doubles(&output(&dir, "o.rsf"));
    let nans: Vec<u64> = out
        .into_iter()
        .filter(|&b| f64::from_bits(b).is_nan())
        .collect();
    assert_eq!(nans, [0x7FF8_0000_0000_0000; 10]);
}

/// The NaNs of `out` (float bits), each the one pattern, and at least one.
fn all_one_nan32(out: &[u32], what: &str) {
    let nans: Vec<u32> = out
        .iter()
        .copied()
        .filter(|&b| f32::from_bits(b).is_nan())
        .collect();
    assert!(!nans.is_empty(), "{what}: no nan");
    assert!(nans.iter().all(|&b| b == 0x7FC0_0000), "{what}: {nans:x?}");
}

#[test]
fn a_complex_sample_keeps_its_nans_or_takes_the_one_pattern_in_both_parts() {
    let dir = workdir("complex");
    // the F32 samples as four complex ones: a NaN in either part, both
    // parts NaN, a NaN beside a number
    let c: Vec<u8> = F32.iter().flat_map(|b| b.to_ne_bytes()).collect();
    input(&dir, "c.rsf", "native_complex", &c);
    for cmd in [vec!["cp"], vec!["window", "--f=1=1"]] {
        run(&dir, &cmd, "c.rsf");
        let out = floats(&output(&dir, "o.rsf"));
        let want: Vec<u32> = if cmd[0] == "cp" {
            [F32, F32].concat()
        } else {
            // each trace less its first complex sample (two floats)
            [&F32[2..], &F32[2..]].concat()
        };
        assert_eq!(out, want, "{cmd:?}");
    }
    run(&dir, &["fft3", "--axis=1"], "c.rsf");
    all_one_nan32(&floats(&output(&dir, "o.rsf")), "fft3 of complex");
}

#[test]
fn a_side_output_writes_every_nan_as_the_one_pattern() {
    // detrend's running mean carries the NaNs' payloads into the trend
    let dir = workdir("side");
    let f: Vec<u8> = F32.iter().flat_map(|b| b.to_ne_bytes()).collect();
    input(&dir, "f.rsf", "native_float", &f);
    gb(
        &dir,
        &[
            "detrend",
            "f.rsf",
            "-o",
            "o.rsf",
            "--type=gauss",
            "--smooth=0.008",
            "--trendout=t.rsf",
        ],
    );
    all_one_nan32(&floats(&output(&dir, "t.rsf")), "detrend --trendout");
}

#[test]
fn a_nan_the_cpu_makes_is_written_as_the_one_pattern() {
    // no NaN in: inf * 0 is the cpu's own, 0xFFC00000 on x86-64 (arm64
    // makes the one pattern already, so only an x86-64 leg can catch this)
    let dir = workdir("made");
    let f: Vec<u8> = [0x7F80_0000u32, 0x3F80_0000, 0xFF80_0000, 0]
        .repeat(2)
        .iter()
        .flat_map(|b| b.to_ne_bytes())
        .collect();
    input(&dir, "f.rsf", "native_float", &f);
    run(&dir, &["scale", "--dscale=0"], "f.rsf");
    all_one_nan32(&floats(&output(&dir, "o.rsf")), "scale by 0 of inf");
    let d: Vec<u8> = [0x7FF0_0000_0000_0000u64, 0x3FF0_0000_0000_0000]
        .repeat(4)
        .iter()
        .flat_map(|b| b.to_ne_bytes())
        .collect();
    input(&dir, "d.rsf", "native_double", &d);
    run(&dir, &["scale", "--dscale=0"], "d.rsf");
    let out = doubles(&output(&dir, "o.rsf"));
    let nans: Vec<u64> = out
        .into_iter()
        .filter(|&b| f64::from_bits(b).is_nan())
        .collect();
    assert_eq!(nans, [0x7FF8_0000_0000_0000; 8]);
}
