# The stored surveys of the survey suite

Made 2026-12-02 10:03 MST by `tests/bridge/data/make_sf3d_survey.py`, run once here (macOS arm64, Python 3.14, numpy 2.5.5) with `--package` naming Ahmed M. Ahmed's `sem3d_bridge`, the version of 2026-12-02: tarball `sem3d_bridge_2026-12-02.tgz`, sha256 `79ebd2238aa667ce989b5f729b646c971143a830109c0eddd19ebed0aff0d6c8`, its RSF command sha256 `22434a76838fe5fb4b9f9dc045a4e8a6a9efd06ca4180d05bba8e8386d83cef6`. The package ran as a separate process, in a scratch folder, with `DATAPATH`, `PYTHONPATH`, `RSFROOT`, `RSFSRC`, `SPECFEM_BIN`, `SEM3_TEMPLATES` and `GB_DATAPATH` removed from its environment, on inputs the maker wrote with `gabbro.io.rsf`, and with its own templates.

One folder per case of `CASES` in the maker: `marine` (bathy, an origin of 5000 m and -300 m, a 20 m Stacey margin), `staircase` (no bathy, `floor='mid'`), `marine_cpml` (a C-PML of 3 elements on two MPI slices), `land` (a flat ground, a force along 1, 2, 2) and `topo` (a land model under topography, an explosion, a C-PML of 3 elements). Each holds what the package wrote that may be stored:

- `STATIONS`, `FORCESOLUTION` or `CMTSOLUTION`, `stf.txt`, `seafloor.dat`, `top.dat` and `pmltop.dat` as written;
- `interfaces.dat` without its comment lines;
- `tomography_model.xyz` as written, or under a C-PML only its four header lines (`tomography_model.head`), to keep the fixture small;
- `Par_file.keys` and `Mesh_Par_file.keys`: the key and value of each key the package sets, comments dropped, and the material and region rows. The package's `Par_file` and `Mesh_Par_file` are SPECFEM3D's own text with edits, and are not stored;
- `expected.json`: the numbers of the package's `deck.json` the suite compares (its title, which is the command's name, is not kept).

`tests/bridge/test_specfem3d_survey.py` builds the same inputs, writes each survey with the bridge from the stand-in templates of `tests/bridge/data/sf3d_survey_templates/`, and compares file by file: every number read back as a double within $10^{-9}$ m and $10^{-11}$ of itself, `stf.txt` to $10^{-8}$ of its peak, vp, vs and rho in the tomography file to 0.05 (the bridge writes one decimal), the network code taken as the one deliberate difference of `STATIONS`. With `GB_SEM3D_PARITY` naming the package's folder the suite runs the package again and compares the same way.
