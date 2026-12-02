# the cube api against the gb tools: the same file through gb and through
# gabbro_rs gives the same axes, keys and samples.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

import gabbro_rs as gr
from gabbro_rs import Axis, Cube

GB = os.environ.get("GB_RUST", str(Path(__file__).resolve().parents[2] / "target" / "release" / "gb"))
pytestmark = pytest.mark.skipif(not Path(GB).is_file(), reason=f"no gb binary at {GB} (cargo build --release)")

AXES = (Axis(500, 0.004, 0.1, "Time", "s"), Axis(40, 25.0, 100.0, "Offset", "m"), Axis(3, 1.0, 1.0, "Shot", None))


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setenv("GB_DATAPATH", str(tmp_path / "dp"))
    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(1)
    c = Cube(rng.standard_normal((3, 40, 500)).astype("f4"), AXES, {"survey": "test"}, ["# made by the test"])
    c.write("in.rsf")
    return tmp_path


def gb(*args):
    subprocess.run([GB, *args], check=True, capture_output=True)


def same(cube, path):
    """`cube` holds what gb wrote to `path`: axes, free keys, samples."""
    ref = gr.open(path)
    assert cube.axes == ref.axes
    assert cube.keys == ref.keys
    want = np.asarray(ref.data)
    got = cube.data.astype(want.dtype) if cube.dtype == np.complex128 else cube.data
    assert got.dtype == want.dtype
    np.testing.assert_array_equal(got, want)


def test_open_reads_what_was_written(work):
    c = gr.open("in.rsf")
    assert c.axes == AXES and c.keys == {"survey": "test"}
    assert c.history[0] == "# made by the test"
    assert isinstance(c.data, np.memmap) and not c.data.flags.writeable
    # the binary went where a gb tool would put it
    assert any(p.name == "in.rsf@" for p in (work / "dp").rglob("*"))


def test_fft1_matches_gb(work):
    gb("fft1", "in.rsf", "ref.rsf")
    spec = gr.fft1(gr.open("in.rsf"))
    same(spec, "ref.rsf")
    assert spec.axes[0].label == "Frequency" and spec.axes[0].unit == "Hz"
    assert spec.keys["fft1_n"] == "500"


def test_fft1_opt_matches_gb(work):
    gb("fft1", "--n1", "510", "--opt", "in.rsf", "ref.rsf")
    same(gr.fft1("in.rsf", n1=510, opt=True), "ref.rsf")


def test_ifft1_restores_the_time_axis(work):
    c = gr.open("in.rsf")
    back = gr.ifft1(gr.fft1(c))
    assert back.axes == c.axes
    assert back.keys == c.keys  # the fft1_ keys are gone again
    np.testing.assert_allclose(back.data, c.data, atol=1e-5)
    gb("fft1", "in.rsf", "spec.rsf")
    gb("fft1", "--inv", "spec.rsf", "ref.rsf")
    same(gr.ifft1(gr.open("spec.rsf")), "ref.rsf")


def test_bandpass_reads_d1_from_the_axes(work):
    gb("bandpass", "--flo", "5", "--fhi", "60", "in.rsf", "ref.rsf")
    same(gr.bandpass("in.rsf", flo=5, fhi=60), "ref.rsf")


def test_window_by_coordinate_matches_gb(work):
    gb("window", "--min1", "0.5", "--max1", "1.2", "--f2", "4", "--j2", "3", "--n3", "1", "in.rsf", "ref.rsf")
    w = gr.window("in.rsf", min1=0.5, max1=1.2, f2=4, j2=3, n3=1)
    same(w, "ref.rsf")
    assert w.axes[0].o == pytest.approx(0.5) and w.axes[1].d == 75.0


def test_transp_and_smooth_match_gb(work):
    gb("transp", "--plane", "13", "in.rsf", "ref.rsf")
    same(gr.transp("in.rsf", plane=13), "ref.rsf")
    gb("smooth", "--rect1", "5", "--rect2", "2", "in.rsf", "ref.rsf")
    same(gr.smooth("in.rsf", rect1=5, rect2=2), "ref.rsf")


def test_a_chain_matches_a_pipeline(work):
    gb("bandpass", "--flo", "5", "--fhi", "60", "in.rsf", "a.rsf")
    gb("window", "--n1", "256", "a.rsf", "b.rsf")
    gb("fft1", "b.rsf", "ref.rsf")
    same(gr.fft1(gr.window(gr.bandpass("in.rsf", flo=5, fhi=60), n1=256)), "ref.rsf")


def test_written_cube_is_read_by_gb(work):
    spec = gr.fft1(gr.window("in.rsf", n2=10))
    spec.write("spec.rsf")
    gb("fft1", "--inv", "spec.rsf", "back.rsf")  # gb reads the header python wrote
    back = gr.open("back.rsf")
    assert back.axes == gr.window("in.rsf", n2=10).axes
    assert any(h.startswith("# fft1 ") and "(python)" in h for h in gr.open("spec.rsf").history)


def test_history_records_each_call(work):
    out = gr.fft1(gr.bandpass("in.rsf", flo=5, fhi=60), opt=True)
    assert out.history[:1] == ["# made by the test"]
    assert out.history[-2].startswith("# bandpass ") and "flo:5" in out.history[-2]
    assert out.history[-1].startswith("# fft1 ") and "opt:y" in out.history[-1]


def test_plain_arrays_stay_plain(work):
    a = np.asarray(gr.open("in.rsf").data)
    assert isinstance(gr.fft1(a), np.ndarray)
    assert isinstance(gr.window(a, n1=10), np.ndarray)
    np.testing.assert_array_equal(gr.bandpass(a, 0.004, flo=5, fhi=60), gr.bandpass("in.rsf", flo=5, fhi=60).data)
    with pytest.raises(TypeError, match="needs d1"):
        gr.bandpass(a, flo=5, fhi=60)
    with pytest.raises(TypeError, match="comes from the cube"):
        gr.bandpass("in.rsf", 0.002, flo=5, fhi=60)


def test_axes_must_match_the_data():
    with pytest.raises(ValueError, match="axes count"):
        Cube(np.zeros((3, 4)), (Axis(3), Axis(4)))
    c = Cube.from_array(np.zeros((3, 4)))
    assert c.axes == (Axis(4), Axis(3))
    with pytest.raises(ValueError, match="positive sampling interval"):
        gr.fft1(Cube(np.zeros((3, 4), "f4"), (Axis(4, 0.0), Axis(3))))


def test_gabbro_io_rsf_files_are_cubes(work):
    rsf = pytest.importorskip("gabbro.io.rsf")
    f = rsf.open("in.rsf")
    gb("fft1", "in.rsf", "ref.rsf")
    same(gr.fft1(f), "ref.rsf")
