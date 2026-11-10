# PyVista for Gabbro: A 2026 Assessment and Incorporation Plan

Updated 2026-10-20 19:35 MDT

## TL;DR
- **PyVista (MIT-licensed, NumFOCUS-affiliated, latest stable 0.49.0 released Sep 8, 2026, built on VTK 9.5) is the right 3D viewer to target for gabbro**, but it must stay an *optional extra* (never a core dependency) because gabbro's core is a hard numpy-only constraint and PyVista pulls in VTK.
- **The RSF→VTK mapping is clean and near zero-reordering**: an RSF hypercube (axis 1 fastest) maps onto `pyvista.ImageData` (VTK x-fastest, Fortran-flattened) with `dimensions=(n1,n2,n3)`, `spacing=(d1,d2,d3)`, `origin=(o1,o2,o3)`; the on-disk RSF binary is *already* in VTK's expected order, so the C-order ravel of gabbro's `(…,n2,n1)` numpy view feeds VTK directly (one copy, no transpose).
- **Recommended design: ship a pyvista-free deterministic `.vti`/`.vtkhdf` writer as a provenance-tracked gabbro flow task (the durable bridge), plus a thin optional `gabbro.viz.to_imagedata()` adapter for interactive PyVista use.** No GPL contamination risk exists: the exporter is written from gabbro's own RSF specification (`docs/specs/rsf-v1.md`) and the VTK file format, not from any Madagascar program, so it is legally clean (see §9).

## Key Findings
1. **PyVista is healthy and well-governed.** MIT-licensed and community-owned; per the project README it is "NumFOCUS Affiliated. CoDimensional PBC, founded by PyVista maintainers, is the project's commercial steward." Active maintainer team (banesullivan, tkoyama010, user27182, MatthewFlamm, larsoner, akaszynski). Roughly quarterly minor releases: 0.47.1 published 23 Feb 2026 (Zenodo), 0.48.0 ("Built to Extend") released 2 May 2026, and 0.49.0 uploaded to PyPI on 8 Sep 2026 (classified "Development Status :: 5 - Production/Stable"). Python 3.10+; 3.13 added in 0.45, a Python 3.14 classifier present from 0.47.1 onward. NumPy 2.0 supported since 0.44.
2. **VTK is the engine.** PyVista subclasses VTK types directly; current VTK stable is 9.5.2 (16 Sept 2025; 9.5.0 was 24 June 2025), BSD-3-Clause. PyVista supports VTK 9.4/9.5. Both VTK (BSD) and PyVista (MIT) are permissive, with no copyleft risk for gabbro.
3. **`ImageData` is the correct container** (renamed from `UniformGrid`; `UniformGrid` is deprecated). It stores no explicit point coordinates (most memory-efficient), computed from `origin`, `spacing`, `dimensions`, and (since 0.45) a 3×3 `direction_matrix` and an integer `offset`. Point-data grids use `dimensions == n`; cell-data grids use `dimensions == n+1`.
4. **Fortran-order is mandatory and is the #1 pitfall.** VTK expects arrays flattened `ravel(order='F')`. Gabbro's advantage: because RSF stores axis 1 fastest on disk, that raw buffer *is* the Fortran flattening for `(n1,n2,n3)`, identical to the default C-order ravel of gabbro's `(n3,n2,n1)` numpy view, so no transpose is needed.
5. **PyVista copies numpy input into VTK.** `pyvista.convert_array` deep-copies numpy arrays into VTK; only *reading back* gives a shared view. So an `ImageData` does not share memory with a source numpy array or memmap; budget for one extra copy.
6. **No native RSF reader exists anywhere** (PyVista, VTK, or meshio), confirmed. VTK ships `vtkSegYReader` (IOSegY module) but PyVista does not expose it (PR #2496 left it unimplemented for lack of test data). We know of no Madagascar program that writes VTK, and consulted none (see §9).
7. **Headless works out of the box on modern stacks.** As of VTK 9.5, off-screen rendering works with the stock PyPI `vtk` wheel via EGL (GPU) or Mesa `llvmpipe` (CPU), with no Xvfb or DISPLAY needed. The old `vtk-osmesa` wheel disappeared after VTK 9.4. `pv.start_xvfb()` remains as legacy.
8. **The ecosystem has proven adapter patterns to copy**: `pyvista-xarray` (a registered `.pyvista` DataArray accessor) and `discretize`'s `to_vtk()`/`write_vtk()` `InterfaceVTK` mixin. PyVista 0.48.0 added first-class plugin registries (readers, writers, themes, dataset accessors, notebook backends) wired through standard Python entry points.

## Details

### 1. Current state of PyVista (as of September 2026)
PyVista describes itself as "the foundational Python library for 3D visualization and mesh analysis," playing the role for 3D data that pandas plays for tables and xarray for labeled arrays. License is **MIT**; the project is **NumFOCUS Affiliated** and community-owned, with **CoDimensional PBC** (founded by PyVista maintainers) as the commercial steward. Required dependencies are `vtk`, `numpy`, and `matplotlib` (colormaps + `ChartMPL`).

- **Latest releases**: 0.47.1 published 23 Feb 2026 (Zenodo). 0.48.0 ("Built to Extend"), released 2 May 2026 by banesullivan, is "a community release focused on extensibility. Third-party packages can now plug directly into PyVista without monkey-patching or forks. New registries cover readers, writers, themes, plotter components, dataset accessors, interactor styles, and notebook backends, all wired through standard Python entry points." 0.49.0 was uploaded to PyPI on 8 Sep 2026 (tag v0.49.0, commit 400779f). Release cadence is roughly quarterly with frequent patch releases. Development wheels are published per-commit with PEP 440 local version segments (`0.48.dev0+g<sha>`), and a PEP 503 simple repo is hosted at dev.pyvista.org/wheels/.
- **Python support**: 3.10+. Python 3.13 added in 0.45 (which also dropped 3.8); a Python 3.14 classifier is present from 0.47.1 and confirmed on the 0.49.0 PyPI page.
- **VTK**: PyVista directly inherits VTK types. Current VTK stable is 9.5.2 (16 Sept 2025; 9.5.0 was 24 June 2025), BSD-3-Clause; PyVista tracks VTK 9.4/9.5. (An older repo comment claiming "pyvista requires vtk < 9.4" is stale; 0.45 explicitly added VTK 9.4.2 support and current install docs reference VTK 9.5.)
- **NumPy 2**: supported since 0.44 (v0.44.0 was titled "NumPy 2.0 Support and Upcoming VTK 9.4 Preparation").
- **Free-threaded (no-GIL) Python**: I found thread-safety work (e.g. making `extract_cells`/`extract_points` thread-safe) and a 3.14 classifier, but **no explicit claim of free-threaded/no-GIL wheel support**; VTK itself is the gating factor. *Flag as uncertain.*
- **Backends**: interactive Jupyter via the **trame** backend; static images; HTML export via `export_html`; PNG/`static` notebook reprs added in 0.48. Extras include `pyvista[all]`, `pyvista[jupyter]`, and (0.48) `pyvista[io]` which bundles the `pyvista-zstd` writer.

### 2. Core data model for regular grids
`pyvista.ImageData` (extends `vtkImageData`) is the natural match for an RSF hypercube, and this is not a coincidence: an RSF file describes a regularly sampled hypercube, with a count, an origin and a spacing per axis (`docs/specs/rsf-v1.md`), which is exactly the uniform-grid abstraction VTK's `vtkImageData` implements. `ImageData` is the most memory-efficient grid because point coordinates are implicit (computed from `origin` + `spacing` + `dimensions`); since 0.45 it also carries a 3×3 `direction_matrix` and an integer `offset`.

- **Point vs cell data**: to attach values on grid *points*, set `grid.dimensions = values.shape`; to attach on *cells*, set `grid.dimensions = np.array(values.shape) + 1`. RSF samples are point-like, so use `dimensions == n` per axis and `point_data`.
- **Fortran ordering (critical)**: PyVista/VTK require `values.flatten(order='F')`. The docs and tutorials repeat this ("Be sure to flatten the data for ImageData objects using Fortran ordering"). Issue #5047 documents how easily arrays get "scrambled" when this is mishandled.
- **`pv.wrap()`**: wraps a 3D numpy array (as a volume), a `vtk.DataSet`, a `trimesh`, or a `meshio.Mesh`. Since 0.47, wrapping a Trimesh wraps arrays without copies; but wrapping a raw numpy volume still creates a VTK object.
- **`RectilinearGrid`** (non-uniform per-axis sampling, three 1-D coordinate arrays) and **`StructuredGrid`** (arbitrary curvilinear points) are the fallbacks when RSF sampling is irregular (rare, since RSF is regularly sampled by definition) or when a rotation/direction is applied.
- **Memory/copy semantics**: `pyvista.convert_array` "deep copies" numpy input into VTK. So constructing an `ImageData` from a numpy array copies once; the array you *read back* from `point_data` is a shared view into VTK memory. **Zero-copy from a numpy view or memmap is not available** through the standard path; plan for ~1× extra RAM for the VTK copy.
- **dtype/endianness**: VTK handles float32, float64, and integer types. RSF `native_float` is float32 in machine byte order → pass straight through (keep float32 to save memory). RSF `xdr_*` forms are big-endian (XDR); **byteswap to native before handing to VTK**. VTK has no complex dtype; split complex data into separate real arrays (see §3).

### 3. Mapping an RSF hypercube to ImageData
**Axis assignment.** RSF axis 1 varies fastest (`docs/specs/rsf-v1.md`, which gives no default label or unit; gabbro's SEG-Y reader writes `label1="Time"`, `unit1="s"` for time data, `docs/specs/segy-v1.md`); gabbro's `f.array` is numpy order = slowest-axis-first, i.e. shape `(…, n3, n2, n1)`. VTK `ImageData` is x-fastest. So the natural, transpose-free mapping is:

| RSF | VTK ImageData |
|---|---|
| axis 1 (n1, o1, d1, e.g. Time) | x |
| axis 2 (n2, o2, d2, e.g. Distance) | y |
| axis 3 (n3, o3, d3) | z |

Set `dimensions=(n1,n2,n3)`, `spacing=(d1,d2,d3)`, `origin=(o1,o2,o3)`.

(Corrected 2026-10-20 19:35 MDT: the axis-assignment sentence gave RSF's default axis-1 label and unit as `label1=Time`, `unit1=s`, with no source. gabbro's own specification gives no default, so the sentence now cites it and the SEG-Y reader's labels instead. See `PROVENANCE.md`.)

**The flattening shortcut.** VTK wants a Fortran-order (i1 fastest) flat buffer over `(n1,n2,n3)`. The on-disk RSF binary already stores i1 fastest, so it is *already* in that order. Equivalently, gabbro's C-contiguous `(n3,n2,n1)` numpy view raveled in default C order yields the identical buffer. Net result: `grid.point_data['amp'] = np.ascontiguousarray(f.array).ravel()`: no transpose, one copy.

**Vertical (time/depth) axis.** VTK is z-up; seismic wants time/depth increasing downward. Because `ImageData.spacing` "must be positive," you cannot use negative spacing. Two clean options: (a) keep time on VTK-x and orient the camera; or (b) if you prefer time on z, use the 0.45+ `direction_matrix = diag(1,1,-1)` to flip the vertical axis, or invert the camera. Label axes with `show_bounds`/`show_grid` using `xtitle`/`ytitle`/`ztitle` built from RSF `label#`+`unit#`.

**4D/5D data.** VTK `ImageData` is inherently ≤3D in geometry. Handle a 4th axis (e.g. prestack offset, or time-lapse) as either (a) multiple named `point_data` arrays on one 3D grid, (b) a `MultiBlock`/time series for animation (`open_gif`/`open_movie` + `write_frame`), or (c) an outer python loop producing one grid per slice.

**Complex data (FFT outputs).** No complex VTK dtype. Store `real`, `imag`, `magnitude`, `phase` as four separate float `point_data` arrays and let the user pick the active scalar. The frequency axis becomes an ordinary axis with its own `o/d/label/unit` (e.g. Hz).

**Integer data.** Passes through natively (VTK has int types); useful for facies/label cubes with categorical colormaps.

### 4. Volume rendering and slicing idioms for seismic
All of these are current, verified API:
- **Orthogonal & axis slices**: `mesh.slice_orthogonal(x=…, y=…, z=…)`, `mesh.slice_along_axis(n=7, axis='y')`, `mesh.slice(normal=[1,1,0])`. These are the bread-and-butter of seismic cube inspection.
- **Volume rendering**: `plotter.add_volume(grid, cmap=…, opacity='sigmoid')` with opacity transfer functions (`'linear'`, `'sigmoid'`, `'geom'`, or a custom array via `pyvista.opacity_transfer_function`). GPU helps but is not required (llvmpipe works).
- **Isosurfaces/threshold/clip**: `mesh.contour()`, `mesh.threshold(value)`, `mesh.clip_box(...)`.
- **Interactive widgets**: `add_mesh_slice`, `add_mesh_slice_orthogonal`, `add_volume_clip_plane` (interactive only, not for headless batch).
- **2.5-D gathers**: a 2D shot gather is an `ImageData` with `dimensions=(n1,n2,1)`; `warp_by_scalar()` produces a wiggle-like relief display; or display as a flat image plane with `cpos='xy'`.
- **Colormaps**: `'seismic'`, `'RdBu'`, `'gray'`/`'bone'` are built in via matplotlib; `cmocean` and `colorcet` integrate cleanly; the GemGIS seismic tutorial imports a dedicated seismic colormap. Always set a symmetric `clim=(-c, +c)` for zero-centered amplitude data.

### 5. Headless and reproducible use
- **Modern default**: VTK 9.5+ renders off-screen with the stock PyPI `vtk` wheel: EGL when a GPU/`libegl1` is present (NVIDIA container runtime), else Mesa `llvmpipe` software rendering. Set `pv.OFF_SCREEN = True` or `off_screen=True`. Ideal for SLURM/HPC nodes without a display.
- **Legacy**: `pv.start_xvfb()` and the old `vtk-osmesa` wheel; the OSMesa wheel is gone since VTK 9.4; on CPU-only boxes you may still need the system `libosmesa6`/`libegl1` package. There is documented friction here (issues #7212, #8672), so pin your container's system libs explicitly.
- **Outputs**: `plotter.screenshot('out.png')` for PNG; `grid.save('cube.vti')` for VTK XML ImageData; legacy `.vtk`; and the newer `.vtkhdf`. A native `.pv` zstd format is available via `pyvista-zstd` (`pyvista[io]`).
- **Determinism caveat**: screenshots are **not** bit-for-bit reproducible across GPU/driver/Mesa versions: PyVista's own regression suite compares images with a tolerance, not exact hashes. For a content-addressed flow engine, **hash the deterministic `.vti` output, not the PNG**; treat PNGs as non-cached derived artifacts, or pin software (`llvmpipe`/OSMesa) rendering and accept a tolerance.
- **Jupyter**: trame backend for interactive; `export_html` for shareable static-ish HTML.

### 6. I/O and interoperability
- **No RSF reader** in PyVista, VTK, or meshio, confirmed. A gabbro-side bridge is required either way.
- **SEG-Y**: `vtkSegYReader` exists (VTK IOSegY) but is **not exposed by PyVista** (PR #2496 explicitly left it out for lack of test data). Given gabbro already reads RSF and can convert to/from SEG-Y via Madagascar-compatible tooling, routing through `vtkSegYReader` is *not* worth it; go RSF→`ImageData` directly.
- **Geoscience bridges to study**: `discretize` (SimPEG) exposes `mesh.to_vtk(models)` / `mesh.write_vtk(...)` via an `InterfaceVTK` mixin that returns `RectilinearGrid`/`StructuredGrid`/`UnstructuredGrid`, the closest analog to what gabbro needs. `pyvista-xarray` registers a `.pyvista` accessor on `xarray.DataArray` and even provides an xarray backend engine for VTK files. GemPy, subsurface, segysak, PVGeo, omfvista, and the GemGIS "Displaying Seismic Data in PyVista" tutorial all demonstrate seismic/subsurface → PyVista patterns.
- **Madagascar/RSF converters**: we know of none and consulted none (see §9). The exporter is written from the RSF spec, so there is no GPL converter to copy.

### 7. Design patterns for an optional plotting adapter
The consensus pattern across the ecosystem (and PyVista's own guidance) for a numpy-only core is:
- **Keep pyvista optional** via an extra: `pip install gabbro[viz]`. GemPy's issue #343 is the cautionary tale: importing pyvista unconditionally broke `import gempy` for users without it. **Lazy-import pyvista inside the adapter function**, not at module top level.
- **Two complementary bridges**:
  1. **A deterministic `.vti`/`.vtkhdf` writer as a gabbro tool/flow task.** This keeps pyvista (and even VTK) out of the core: the VTK XML ImageData format is openly documented and can be written directly, or via the `vtk` wheel in the viz extra. It is provenance-trackable, content-addressable, and ParaView-openable: the *durable, reproducible* bridge that fits gabbro's flow engine.
  2. **A thin `gabbro.viz.to_imagedata(rsf_file) -> pv.ImageData` adapter** for interactive exploration, carrying RSF header keys (`label`, `unit`, `history`) as `field_data` (as a JSON string, since VTK field data can't hold arbitrary python objects) plus per-axis titles.
- **Submodule vs separate package**: `gabbro.viz` (guarded optional import) is simpler for users and keeps versioning in lockstep; a separate `gabbro-viz` package (like `pyvista-xarray`) fully isolates the pyvista/VTK dependency and lets it version independently. **Recommendation: start with a `gabbro.viz` submodule guarded by the `[viz]` extra; promote to a separate `gabbro-viz` package only if the viz surface grows.** PyVista 0.48's entry-point accessor registry would let a `gabbro-viz` register a `.gabbro` accessor, but that inverts the dependency (viz depends on pyvista), which is exactly what you want to keep *out* of core.

### 8. Alternatives weighed
- **matplotlib**: keep for 2D (single gathers, `imshow`-style panels). Not a 3D cube tool. Complementary, not competitive.
- **napari**: excellent multi-dimensional *image* viewer (Qt + vispy), great for 4D/5D browsing with sliders, but GUI-centric and less suited to headless batch/publication 3D scenes. A strong *secondary* option for interactive n-D inspection.
- **vedo**: also VTK-based, lighter API; smaller ecosystem and less geoscience adoption than PyVista.
- **Mayavi**: still maintained but slowly (4.8.3, May 2025); older TVTK/Qt stack, weaker headless story, no parallel formats. Legacy.
- **plotly / k3d**: browser/WebGL volume rendering, nice for notebooks, but weaker for large cubes, slicing filters, and HPC batch export.
- **yt, holoviews/datashader**: specialized (astrophysics volumetrics; large-data 2D shading), not a fit for seismic cubes.
- **VTK directly**: maximum control, but verbose; PyVista is the pythonic layer over exactly this and interoperates freely (PyVista objects *are* VTK objects).

**Verdict**: PyVista is the best choice for 3D seismic cube viewing in gabbro: VTK-grade rendering, the `ImageData` model that matches an RSF hypercube almost 1:1, first-class slicing/volume/threshold filters, robust headless/off-screen for HPC, permissive MIT license, and a healthy, well-governed project with a proven downstream-adapter pattern.

### 9. Madagascar / m8r specifics
- **Connecting m8r to PyVista/VTK**: we know of no published example doing so. The generic escape hatch is RSF→SEG-Y, then a third-party package.
- **RSF to VTK converters**: we know of no Madagascar program that writes VTK, and none was consulted. The design does not rest on the claim: an exporter written from `docs/specs/rsf-v1.md` and the VTK file format is original whether or not such a program exists. (Corrected 2026-10-20 11:06 MDT: this line, from the web-research summary this document began as, said the absence was confirmed through Madagascar's source repository, its programs guide and mailing lists, and named a file in the source tree. No source repository was opened; the summary overstated its sources. See `PROVENANCE.md`.)
- **Licensing (clean-room)**: Madagascar is **GPL v2** ("Madagascar is distributed on SourceForge under a GPL v2 license," Fomel et al., *Journal of Open Research Software*). Whatever programs Madagascar ships, the exporter copies none of them. A gabbro RSF→`ImageData`/`.vti` exporter written from `docs/specs/rsf-v1.md`, gabbro's own statement of the format (its sources are in `PROVENANCE.md`), reuses the format as an *interface*, not GPL *code*, and is legally clean under Apache-2.0. VTK (BSD) and PyVista (MIT) impose no copyleft.
- (Corrected 2026-10-20 13:25 MDT: this section also described the internals of Madagascar's python interface, gave the titles of two threads on its mailing list and what they recommend, and quoted Madagascar's own description of the RSF format, and §2 quoted the format's self-description. The web-research summary took these from Madagascar's documentation and community pages, which `CLEANROOM.md` sect. 1 keeps out of a design document. They are removed, and nothing in the design rested on them. See `PROVENANCE.md`.)

## Recommendations (concrete, staged)

**Stage 0: architecture decision (do first).** Keep the core strictly numpy-only. Add exactly two bridges, both outside the core import path. Do **not** add pyvista or VTK to core install requirements.

**Stage 1, the durable bridge: `gb rsf2vti` tool + flow task.** Implement RSF→`.vti` (and optionally `.vtkhdf`) as a gabbro tool, checked against `tool.toml`, and expose it as a flow task. Deterministic output, provenance sidecar (`.prov.json`, schema `gabbro.prov/1`), content-addressed cache keyed on the `.vti` bytes. Write the VTK XML directly (or via the BSD `vtk` wheel behind the `[viz]` extra) so the core never imports VTK. This is the reproducible, ParaView-openable artifact that fits the flow engine.

**Stage 2, the interactive adapter: `gabbro.viz.to_imagedata()`.** Add an optional submodule guarded by `pip install gabbro[viz]`, with a lazy `import pyvista`. Return `pv.ImageData` with RSF header keys in `field_data` and axis titles derived from `label#`/`unit#`. Provide two or three convenience helpers (orthogonal slices, volume, headless screenshot).

**Stage 3: grow only if demanded.** If the viz surface expands beyond a handful of functions, or you want independent release cadence, split into a standalone `gabbro-viz` package that registers a PyVista 0.48+ entry-point accessor (`.gabbro`). This inverts the dependency (viz→pyvista), exactly the direction that keeps core clean.

**Benchmarks / thresholds that change the plan:**
- If users demand *live interactive widgets* inside a running gabbro process (not just batch PNGs) → invest in the `to_imagedata()` + trame path over the file-writer path.
- If large 4D/5D volumes blow the memory budget (recall: `ImageData` copies once, no zero-copy) → prefer the direct `.vti` streaming writer over building an in-memory `pv.ImageData`, and window data first with gabbro's `window` tool.
- If PyVista/VTK versions drift (quarterly cadence) → pin exact versions in the `[viz]` extra and re-verify `direction_matrix`/`offset` (0.45+) and the plugin registry (0.48+).

### Snippet A: RSF hypercube → `pv.ImageData` (correct ordering, spacing, origin)
```python
# gabbro/viz/_pyvista.py: imported only via the [viz] extra
import json
import numpy as np

def to_imagedata(f, name="amp"):
    """Convert a gabbro RsfFile to a pyvista.ImageData (one copy, no transpose)."""
    import pyvista as pv                     # lazy import: keeps core numpy-only

    arr = f.array                            # numpy order, slowest-first: (..., n2, n1)
    ndim = arr.ndim
    n  = list(arr.shape[::-1])               # (n1, n2, n3): RSF axis1 -> VTK x
    d  = [float(f.d[i]) for i in range(ndim)]
    o  = [float(f.o[i]) for i in range(ndim)]
    # pad to 3D for VTK
    dims    = (n + [1, 1])[:3]
    spacing = (d + [1.0, 1.0])[:3]
    origin  = (o + [0.0, 0.0])[:3]

    grid = pv.ImageData()
    grid.dimensions = dims                   # POINT data -> dimensions == n per axis
    grid.spacing    = tuple(spacing)         # (d1, d2, d3); must be positive
    grid.origin     = tuple(origin)          # (o1, o2, o3)

    # The on-disk RSF binary is axis1-fastest == Fortran order over (n1,n2,n3),
    # identical to the C-order ravel of the (n3,n2,n1) numpy view. One copy into VTK.
    grid.point_data[name] = np.ascontiguousarray(arr).ravel()

    # Carry RSF header provenance as field data (VTK can't hold python objects -> JSON)
    hdr = {"labels": list(f.labels), "units": list(f.units)}
    grid.field_data["gabbro_header"] = np.frombuffer(
        json.dumps(hdr).encode("utf-8"), dtype=np.uint8)
    return grid
```

### Snippet B: 3D orthogonal-slice view with time increasing downward
```python
import numpy as np, pyvista as pv

grid = to_imagedata(f)                        # time on VTK-x by construction
c = float(np.percentile(np.abs(grid.point_data['amp']), 99))  # symmetric clim

# Flip the vertical (3rd) axis so time/depth increases downward (pv >= 0.45).
grid.direction_matrix = np.diag([1.0, 1.0, -1.0])

p = pv.Plotter()
p.add_mesh(grid.slice_orthogonal(), cmap='seismic', clim=(-c, c),
           scalar_bar_args={'title': 'amplitude'})
p.show_bounds(xtitle='Time (s)', ytitle='Inline (km)', ztitle='Crossline (km)')
p.camera_position = 'iso'
p.show()
```

### Snippet C: headless screenshot as a provenance-tracked flow task
```python
def render_slices(inp_rsf, out_png):
    import pyvista as pv
    pv.OFF_SCREEN = True                      # VTK 9.5+: EGL or llvmpipe, no X needed
    from gabbro.io import rsf
    grid = to_imagedata(rsf.RsfFile(inp_rsf))
    p = pv.Plotter(off_screen=True, window_size=(1024, 768))
    p.add_mesh(grid.slice_orthogonal(), cmap='seismic', clim=(-1, 1))
    p.screenshot(out_png)                     # PNG is a derived, NON-cached artifact
    p.close()

# In flow.py: hash the deterministic .vti for caching; PNG is just a view artifact.
f.add(Task(inputs=['cube.rsf'], outputs=['cube.vti'],
           action=lambda i, o: to_imagedata(rsf.RsfFile(i)).save(o)))     # cacheable
f.add(Task(inputs=['cube.rsf'], outputs=['cube.png'], action=render_slices))  # view
```

## Caveats
- **Version fluidity**: PyVista releases quarterly (0.47.1 Feb 2026, 0.48.0 May 2026, 0.49.0 Sep 8 2026); the 0.48/0.49 line and VTK 9.5 are current, but pin exact versions in gabbro's `[viz]` extra and re-verify `direction_matrix`/`offset` (0.45+) and the plugin registry (0.48+) against the installed version.
- **Free-threaded Python**: no confirmed no-GIL wheel support found; treat as unsupported/uncertain until VTK ships it.
- **Copy, not zero-copy**: `ImageData` from numpy always copies once; there is no supported zero-copy/memmap path into VTK. Size your HPC memory budget accordingly for large 4D/5D volumes.
- **Screenshot determinism**: PNG output varies across GPU/driver/Mesa; do not use it as a cache key. `.vti` is the reproducible artifact.
- **Direction/vertical flip**: `ImageData.spacing` must be positive, so use `direction_matrix` (or camera orientation) for a time-down display; verify orientation visually per dataset.
- **XDR/endianness**: byteswap `xdr_*` RSF data to native before handing to VTK; VTK assumes native-endian arrays.
- **Interactive widgets** (`add_mesh_slice`, `add_volume_clip_plane`) require a live rendering context and are not usable in headless batch tasks.
- **Snippet field names** (`f.d`, `f.o`, `f.labels`, `f.units`) are illustrative; align them to gabbro's actual `RsfFile` attribute names when writing the real adapter.
