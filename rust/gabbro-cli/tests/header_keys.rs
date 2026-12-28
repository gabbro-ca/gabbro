// free header keys through the gb binary, held to the rule that a header
// goes through a tool as it came.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

const GB: &str = env!("CARGO_BIN_EXE_gb");
const SEP: &[u8] = b"\x0c\x0c\x04";

/// The free keys of the test header, each as a header carries it: numbers
/// in the writer's spelling and in others, words, a zero-padded ID, a
/// decimal epoch, and two quoted values.
const KEYS: [&str; 22] = [
    "z=42",
    "t0=1362117600.123456789",
    "date=2013.10",
    "ver=1.10",
    "rev=1234e56",
    "sta=NAN",
    "x=2.0",
    "y=1e5",
    "q=inf",
    "w=nan",
    "big=1e20",
    "long=12345678901234567891",
    "id=007",
    "p=+5",
    "m=-0.0",
    "flag=y",
    "name=\"AB 01\"",
    "num=\"42\"",
    "key1=0.50",
    "key2=1.0",
    "key3=7",
    "key4=8",
];

/// A fresh, empty directory for one test, inside the target directory.
fn workdir(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR"))
        .join("header-keys")
        .join(name);
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    d
}

/// gb in `dir`, with a home and cache directories of its own there.
fn gb(dir: &Path, args: &[&str]) -> Output {
    Command::new(GB)
        .args(args)
        .current_dir(dir)
        .env("HOME", dir.join("home"))
        .env("XDG_CACHE_HOME", dir.join("cache"))
        .env("LOCALAPPDATA", dir.join("appdata"))
        .output()
        .unwrap()
}

/// gb run to success.
fn ok(dir: &Path, args: &[&str]) {
    let o = gb(dir, args);
    assert!(
        o.status.success(),
        "gb {args:?} failed: {}",
        String::from_utf8_lossy(&o.stderr)
    );
}

/// `h.rsf` in `dir`: four float samples under the test header, packed.
fn input(dir: &Path) {
    let mut v = format!(
        "n1=4\nd1=0.004\no1=0\n{}\nesize=4\ndata_format=\"native_float\"\nin=\"stdin\"\n",
        KEYS.join("\n")
    )
    .into_bytes();
    v.extend_from_slice(SEP);
    v.extend_from_slice(&[0u8; 16]);
    fs::write(dir.join("h.rsf"), v).unwrap();
}

/// The header text of an RSF file, line by line.
fn header(path: &Path) -> Vec<String> {
    let raw = fs::read(path).unwrap();
    let at = raw
        .windows(SEP.len())
        .position(|w| w == SEP)
        .unwrap_or(raw.len());
    String::from_utf8(raw[..at].to_vec())
        .unwrap()
        .lines()
        .map(str::to_string)
        .collect()
}

/// The free keys' lines of an RSF file a tool wrote: what comes after the
/// history lines and before the axes' keys.
fn free_keys(path: &Path) -> Vec<String> {
    header(path)
        .into_iter()
        .filter(|l| !l.starts_with('#'))
        .take_while(|l| !l.starts_with("n1="))
        .collect()
}

#[test]
fn a_header_goes_through_two_passes_as_it_came() {
    let dir = workdir("two-passes");
    input(&dir);
    ok(&dir, &["cp", "h.rsf", "p1.rsf"]);
    ok(&dir, &["cp", "p1.rsf", "p2.rsf"]);
    assert_eq!(free_keys(&dir.join("p1.rsf")), KEYS);
    assert_eq!(free_keys(&dir.join("p2.rsf")), KEYS);
}

#[test]
fn a_header_goes_to_a_store_and_back_with_every_character() {
    let dir = workdir("store");
    input(&dir);
    ok(&dir, &["cp", "h.rsf", "s.zarr"]);
    let json = fs::read_to_string(dir.join("s.zarr").join("zarr.json")).unwrap();
    // a number in the writer's own spelling is a JSON number, an int or a
    // float as it was, and any other value is a string of its characters
    for held in [
        "\"z\":42,",
        "\"x\":2.0,",
        "\"m\":-0.0,",
        "\"key2\":1.0,",
        "\"key3\":7,",
        "\"t0\":\"1362117600.123456789\"",
        "\"date\":\"2013.10\"",
        "\"sta\":\"NAN\"",
        "\"y\":\"1e5\"",
        "\"q\":\"inf\"",
        "\"w\":\"nan\"",
        "\"long\":\"12345678901234567891\"",
        "\"id\":\"007\"",
        "\"key1\":\"0.50\"",
        "\"num\":\"42\"",
    ] {
        let flat: String = json.chars().filter(|c| !c.is_whitespace()).collect();
        assert!(flat.contains(held), "{held} in {json}");
    }
    ok(&dir, &["cp", "s.zarr", "back.rsf"]);
    // the store does not record that a value was bare: what is no number
    // in the writer's spelling comes back in quotes, every character kept
    let want: Vec<String> = KEYS
        .iter()
        .map(|kv| {
            let (k, v) = kv.split_once('=').unwrap();
            let number = ["z", "x", "m", "key2", "key3", "key4"].contains(&k);
            if number || v.starts_with('"') {
                kv.to_string()
            } else {
                format!("{k}=\"{v}\"")
            }
        })
        .collect();
    assert_eq!(free_keys(&dir.join("back.rsf")), want);
    // and a second trip changes nothing more
    ok(&dir, &["cp", "back.rsf", "s2.zarr"]);
    ok(&dir, &["cp", "s2.zarr", "back2.rsf"]);
    assert_eq!(free_keys(&dir.join("back2.rsf")), want);
}

#[test]
fn put_writes_one_token_in_the_header_and_in_the_history_line() {
    let dir = workdir("put");
    input(&dir);
    let given = [
        "--ka=007",
        "--kb=+5",
        "--kc=0.50",
        "--kd=2.0",
        "--ke=1e20",
        "--kf=-0.0",
        "--kg=1e999",
        "--kh=7",
    ];
    ok(
        &dir,
        &[&["put"][..], &given[..], &["h.rsf", "u.rsf"][..]].concat(),
    );
    let lines = header(&dir.join("u.rsf"));
    let stamp = lines
        .iter()
        .rfind(|l| l.starts_with("# put "))
        .expect("a put line");
    let stamped: Vec<&str> = stamp.split(' ').skip(3).take(given.len()).collect();
    assert_eq!(
        stamped,
        [
            "ka:007",
            "kb:5",
            "kc:0.5",
            "kd:2.0",
            "ke:100000000000000000000.0",
            "kf:-0.0",
            "kg:1e999",
            "kh:7"
        ]
    );
    let held = [
        "ka=007",
        "kb=5",
        "kc=0.5",
        "kd=2.0",
        "ke=100000000000000000000.0",
        "kf=-0.0",
        "kg=\"1e999\"",
        "kh=7",
    ];
    for line in held {
        assert!(lines.iter().any(|l| l == line), "{line} in {lines:?}");
    }
    // and a pass through a tool keeps them so
    ok(&dir, &["cp", "u.rsf", "v.rsf"]);
    let after = header(&dir.join("v.rsf"));
    for line in held {
        assert!(after.iter().any(|l| l == line), "{line} in {after:?}");
    }
}

#[test]
fn put_converts_a_float_a_double_holds_and_keeps_one_it_does_not() {
    let dir = workdir("put-digits");
    input(&dir);
    // the value typed, the header's token and the history line's
    let cases = [
        // the double holds the number, whatever its form: converted
        ("0.50", "0.5", "0.5"),
        ("1e-3", "0.001", "0.001"),
        ("5.", "5.0", "5.0"),
        (".5", "0.5", "0.5"),
        ("1E5", "100000.0", "100000.0"),
        ("1e20", "100000000000000000000.0", "100000000000000000000.0"),
        ("0.1", "0.1", "0.1"),
        ("2013.10", "2013.1", "2013.1"),
        // it does not hold every digit typed: kept as typed
        (
            "1362117600.123456789",
            "1362117600.123456789",
            "1362117600.123456789",
        ),
        (
            "0.10000000000000001",
            "0.10000000000000001",
            "0.10000000000000001",
        ),
        (
            "123456789012345678.5",
            "123456789012345678.5",
            "123456789012345678.5",
        ),
        // too small for a double, whose token would spell 0: kept, in
        // the exponent form typed
        ("1e-999", "1e-999", "1e-999"),
        // the rest as before
        ("007", "007", "007"),
        ("+5", "5", "5"),
        (
            "12345678901234567891",
            "12345678901234567891",
            "12345678901234567891",
        ),
        ("1e999", "\"1e999\"", "1e999"),
        ("0x10", "\"0x10\"", "0x10"),
        ("NAN", "nan", "nan"),
        ("inf", "inf", "inf"),
    ];
    let given: Vec<String> = cases
        .iter()
        .enumerate()
        .map(|(i, (v, ..))| format!("--k{i}={v}"))
        .collect();
    let given: Vec<&str> = given.iter().map(String::as_str).collect();
    ok(
        &dir,
        &[&["put"][..], &given[..], &["h.rsf", "u.rsf"][..]].concat(),
    );
    let lines = header(&dir.join("u.rsf"));
    let stamp = lines
        .iter()
        .rfind(|l| l.starts_with("# put "))
        .expect("a put line");
    let stamped: Vec<&str> = stamp.split(' ').skip(3).take(cases.len()).collect();
    let want: Vec<String> = cases
        .iter()
        .enumerate()
        .map(|(i, (.., s))| format!("k{i}:{s}"))
        .collect();
    assert_eq!(stamped, want);
    let held: Vec<String> = cases
        .iter()
        .enumerate()
        .map(|(i, (_, h, _))| format!("k{i}={h}"))
        .collect();
    let keys = |path: &str| -> Vec<String> {
        free_keys(&dir.join(path))
            .into_iter()
            .filter(|l| l.starts_with('k') && !l.starts_with("key"))
            .collect()
    };
    assert_eq!(keys("u.rsf"), held);
    // and a pass through a tool keeps every one of them so
    ok(&dir, &["cp", "u.rsf", "v.rsf"]);
    assert_eq!(keys("v.rsf"), held);
}

#[test]
fn put_keeps_a_value_after_a_blank_as_text_and_a_kept_value_is_a_string_in_a_store() {
    let dir = workdir("put-kept");
    input(&dir);
    // after a blank a value kept as typed is text in quotes with its
    // blank, as an integer past int64 is, and one that is converted is
    // the number
    let given = [
        "--ka= 1362117600.123456789",
        "--kb= 12345678901234567891",
        "--kc= 0.50",
    ];
    ok(
        &dir,
        &[&["put"][..], &given[..], &["h.rsf", "u.rsf"][..]].concat(),
    );
    let lines = header(&dir.join("u.rsf"));
    let stamp = lines
        .iter()
        .rfind(|l| l.starts_with("# put "))
        .expect("a put line");
    assert!(
        stamp.ends_with(" ka: 1362117600.123456789 kb: 12345678901234567891 kc:0.5 < h.rsf"),
        "{stamp}"
    );
    let held = [
        "ka=\" 1362117600.123456789\"",
        "kb=\" 12345678901234567891\"",
        "kc=0.5",
    ];
    for line in held {
        assert!(lines.iter().any(|l| l == line), "{line} in {lines:?}");
    }
    ok(&dir, &["cp", "u.rsf", "v.rsf"]);
    let after = header(&dir.join("v.rsf"));
    for line in held {
        assert!(after.iter().any(|l| l == line), "{line} in {after:?}");
    }
    // straight to a store a kept value is a string, as any bare token
    // is, a converted one a number, and the history line says the same
    ok(
        &dir,
        &[
            "put",
            "--t0=1362117600.123456789",
            "--tiny=1e-999",
            "--c=0.50",
            "h.rsf",
            "s.zarr",
        ],
    );
    let json: String = fs::read_to_string(dir.join("s.zarr").join("zarr.json"))
        .unwrap()
        .chars()
        .filter(|c| !c.is_whitespace())
        .collect();
    for held in [
        "\"t0\":\"1362117600.123456789\"",
        "\"tiny\":\"1e-999\"",
        "\"c\":0.5",
        "t0:1362117600.123456789tiny:1e-999c:0.5<h.rsf\"",
    ] {
        assert!(json.contains(held), "{held} in {json}");
    }
}

#[test]
fn put_help_says_which_numbers_are_kept_as_typed() {
    let dir = workdir("put-help");
    let o = gb(&dir, &["put", "--help"]);
    let said = String::from_utf8_lossy(&o.stdout);
    let said = said.split_whitespace().collect::<Vec<_>>().join(" ");
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    for clause in [
        "is kept as typed",
        "would not spell every digit typed",
        "--t0=1362117600.123456789",
    ] {
        assert!(said.contains(clause), "{clause:?} in {said}");
    }
}

#[test]
fn rows_takes_a_name_as_the_header_spells_it() {
    let dir = workdir("rows");
    input(&dir);
    for (name, out) in [("0.50", "a.rsf"), ("1.0", "b.rsf"), ("7", "c.rsf")] {
        ok(&dir, &["window", &format!("--rows={name}"), "h.rsf", out]);
        assert!(
            header(&dir.join(out))
                .iter()
                .any(|l| *l == format!("key1={name}")),
            "--rows={name}"
        );
    }
    for name in ["0.5", "1"] {
        let o = gb(
            &dir,
            &["window", &format!("--rows={name}"), "h.rsf", "no.rsf"],
        );
        assert!(!o.status.success(), "--rows={name} names no row");
        let said = String::from_utf8_lossy(&o.stderr);
        assert!(
            said.contains(&format!(
                "--rows names \"{name}\" but no key1=..key4= holds it"
            )),
            "{said}"
        );
    }
}
