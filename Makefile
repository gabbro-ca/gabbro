## dependency-free build of the c core.
##
## Written by Aaron Girard, Center for Wave Phenomena,
## Colorado School of Mines, August 2026.
## Updated December 2026.
##
## Copyright 2026 The gabbro authors
##
## SPDX-License-Identifier: Apache-2.0
## SPDX-FileCopyrightText: 2026 The gabbro authors
## Provenance: original work.

## dependency-free build of the c core. needs a c99 compiler and make,
## and nothing else: no cmake, no ninja, no python, no libraries. that
## includes `make test`: python3, when present, enables the json checks
## in tools_smoke, and its absence skips them out loud.
##
## this is the transportable path. CMakeLists.txt is the one that
## produces installable and exported targets, and that scikit-build-core
## will drive for python wheels later. both build the same sources with
## the same flags; neither is generated from the other, so a change to
## the source list belongs in both.
##
## usage:
##     make                        build the library and the tests
##     make test                   build and run the tests
##     make check                  the whole gate: test, then reference,
##                                 wrappers, device, examples, properties,
##                                 crosscheck, golden, plot, segy, the
##                                 closed review scripts, every
##                                 flow suite (scenarios through flowbench),
##                                 the tutorials, and the flow examples
##                                 (exampleflows)
##     make asan                   rebuild with asan + ubsan, then test
##     make corpus CORPUS=<dir>    round-trip a directory of .rsf files
##     make checklink              no fftw, gsl, or readline in the link map
##     make checkvendor            third_party/ matches its manifests
##     make checkpython            the scripts under a python older than
##                                 3.11 stop with one sentence
##     make linkrepro              on macOS, a rebuild with no change
##                                 gives the same gb
##     make benchfft               time the vendored fft
##     make install PREFIX=<dir>   gb, the gb* links, the python package,
##                                 the completion file, a modulefile,
##                                 the libgb headers and archive, and
##                                 the licence texts (the same tree
##                                 cmake --install lays down)
##     make uninstall PREFIX=<dir> what make install placed there, and
##                                 nothing else
##     make checkinstall           install into a scratch prefix over a
##                                 stale link, then uninstall it
##     make clean
##
## -Werror is off here on purpose: this path exists to work on an
## unknown compiler. the cmake build leaves it off too (GB_WERROR), and
## ci turns it on in both (WERROR=1, -DGB_WERROR=ON). pass WERROR=1 to
## match.

CC           ?= cc
PYTHON       ?= python3
BUILD        ?= build-make
CORPUS       ?=
THIRD_READER ?=
WERROR       ?=
PREFIX       ?= /usr/local
DESTDIR      ?=
TMP_HOURS    ?= 24

WARN     = -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wstrict-prototypes
OPT     ?= -O2 -g
CSTD     = -std=c99

ifeq ($(WERROR),1)
WARN += -Werror
endif

## 64-bit file offsets everywhere, plus the posix declarations that
## fseeko, strtof, setenv, and realpath sit behind under a strict
## -std=c99. _XOPEN_SOURCE=700 implies posix 2008 and adds the xsi
## declarations: some glibc versions keep realpath behind the latter,
## and which ones a given runner has is not worth betting the build on.
CPPFLAGS += -Isrc/libgb/include -Isrc/libgb -Ithird_party -D_FILE_OFFSET_BITS=64

## emit a .d beside every .o so that editing a header rebuilds what
## includes it. without this a struct can change shape in one
## translation unit and not another, and the link succeeds and the
## program crashes, which is exactly what happened once.
CPPFLAGS += -MMD -MP
ifeq ($(shell uname -s),Darwin)
CPPFLAGS += -D_DARWIN_C_SOURCE
else
CPPFLAGS += -D_XOPEN_SOURCE=700
endif

## the project's flags first, then whatever the caller passes, so
## `make CFLAGS=-O0` adds to the standard and the warnings instead
## of replacing them (the 2026-10-10 review, T7). every recipe
## compiles with ALL_CFLAGS; CFLAGS alone is the caller's word.
ALL_CFLAGS = $(CSTD) $(OPT) $(WARN) $(CFLAGS)
LDLIBS    += -lm

## on macOS the linker writes each object's modification time into the
## debug map of a -g link, so an object compiled again from unchanged
## source gave a gb with other bytes, and every tool task of every flow
## ran again (#240). ZERO_AR_DATE=1 in the linker's environment writes
## zero there instead. elsewhere the variable is empty.
ifeq ($(shell uname -s),Darwin)
LINK_ENV ?= env ZERO_AR_DATE=1
endif

## openmp when the compiler has it (gcc; clang with libomp): the
## streaming tools (bandpass, detrend, scale, fft1, winselect, psd)
## run their traces in parallel, the same bytes at any thread count.
## without it the same code runs on one thread. OPENMP=n turns it off.
##
## apple's clang refuses -fopenmp, and compiles the same pragmas under
## -Xpreprocessor -fopenmp against homebrew's libomp (brew install
## libomp). so on a mac, when the plain flag fails, the probe looks for
## libomp where `brew --prefix libomp` says when brew is on PATH, then
## in /opt/homebrew/opt/libomp and /usr/local/opt/libomp, brew or not
## (LIBOMP=<dir> names the one place to look, LIBOMP= none), and takes
## the first a program compiles and links against, since brew names
## the place whether or not anything is installed there. its headers
## are read as system headers: omp.h does not pass -Wpedantic in c99.
## a mac without libomp builds on one thread, as before.
##
## the build says in one line, once, whether openmp is on. a build tree
## is one or the other, and a change of flags compiles nothing again:
## make clean before changing (after brew install libomp too). a tree
## built with libomp needs it at run time.
OMP_CFLAGS := -fopenmp
OMP_LDLIBS := -fopenmp
OMP_SAYS   := off (OPENMP=$(OPENMP))
ifneq ($(filter undefined,$(origin OPENMP))$(filter y,$(OPENMP)),)
OMP_ASKED := $(filter y,$(OPENMP))
OMP_HAVE  := $(shell $(CC) -fopenmp -x c -c /dev/null -o /dev/null 2>/dev/null && echo y)
OMP_SAYS  := on ($(CC) -fopenmp)
ifneq ($(OMP_HAVE),y)
OMP_SAYS := off, the tools run on one thread ($(CC) has no -fopenmp)
ifeq ($(shell uname -s),Darwin)
ifeq ($(origin LIBOMP),undefined)
OMP_BREW := $(shell command -v brew >/dev/null 2>&1 && brew --prefix libomp 2>/dev/null)
OMP_LOOK := $(OMP_BREW) $(filter-out $(OMP_BREW),/opt/homebrew/opt/libomp /usr/local/opt/libomp)
else
OMP_LOOK := $(LIBOMP)
endif
OMP_DIR  := $(shell for d in $(OMP_LOOK); do \
    [ -f "$$d/include/omp.h" ] || continue; \
    t=$$(mktemp -d 2>/dev/null) || break; \
    printf '\043include <omp.h>\nint main(void) { return omp_get_max_threads() > 0 ? 0 : 1; }\n' \
    | $(CC) -Xpreprocessor -fopenmp -isystem "$$d/include" -x c - \
          -L"$$d/lib" -lomp -o "$$t/a.out" 2>/dev/null; \
    rc=$$?; rm -rf "$$t"; \
    if [ $$rc -eq 0 ]; then echo "$$d"; break; fi; \
done)
OMP_SEEN := $(firstword $(wildcard $(OMP_LOOK:%=%/include/omp.h)))
OMP_SAYS := off, the tools run on one thread ($(CC) has no -fopenmp and found no libomp: brew install libomp, then make clean and make)
ifneq ($(OMP_SEEN),)
OMP_SAYS := off, the tools run on one thread ($(CC) has no -fopenmp and does not link the libomp at $(OMP_SEEN:%/include/omp.h=%))
endif
ifneq ($(OMP_DIR),)
OMP_HAVE   := y
OMP_CFLAGS := -Xpreprocessor -fopenmp -isystem $(OMP_DIR)/include
OMP_LDLIBS := -L$(OMP_DIR)/lib -lomp
OMP_SAYS   := on (libomp at $(OMP_DIR))
endif
endif
endif
ifneq ($(OMP_ASKED),y)
OPENMP := $(OMP_HAVE)
else ifneq ($(OMP_HAVE),y)
OMP_SAYS := on (OPENMP=y, though the probe found no way to compile it)
endif
endif
ifeq ($(OPENMP),y)
ALL_CFLAGS += $(OMP_CFLAGS)
LDLIBS     += $(OMP_LDLIBS)
endif
$(info openmp: $(OMP_SAYS))

## the project name and the cli prefix are derived constants, read from
## the one file that states them, never written into a source file.
## see PLAN.md sect. 2.4.
META        = meta/project.toml
PROJ_NAME  := $(shell sed -n 's/^name[ 	]*=[ 	]*"\([^"]*\)".*/\1/p'       $(META))
CLI_PREFIX := $(shell sed -n 's/^cli_prefix[ 	]*=[ 	]*"\([^"]*\)".*/\1/p' $(META))
NAME_DEFS   = -DGB_NAME='"$(PROJ_NAME)"' -DGB_CLI_PREFIX='"$(CLI_PREFIX)"'

SANFLAGS = -fsanitize=address,undefined -fno-omit-frame-pointer
COVFLAGS = --coverage -fprofile-update=atomic
COVBUILD = $(BUILD)-cov
COVDIR   = $(COVBUILD)/cov

## the asan build hands its flags down as CFLAGS, which ALL_CFLAGS
## adds to the standard, the warnings, and openmp, so the parallel
## loops are sanitized as they run, on more than one thread.

## the install layout. the launcher probes $(PREFIX)/lib/$(PROJ_NAME)/python
## from $(PREFIX)/bin on its own (src/cli/main.c), so an installed tree
## needs PATH and nothing else; the modulefile says exactly that.
VERSION := $(shell sed -n 's/^.define GB_VERSION  *"\([^"]*\)".*/\1/p' src/libgb/include/gb/version.h)
BINDIR   = $(DESTDIR)$(PREFIX)/bin
PYDIR    = $(DESTDIR)$(PREFIX)/lib/$(PROJ_NAME)/python
COMPDIR  = $(DESTDIR)$(PREFIX)/share/bash-completion/completions
MODDIR   = $(DESTDIR)$(PREFIX)/share/modulefiles/$(PROJ_NAME)
INCDIR   = $(DESTDIR)$(PREFIX)/include/gb
LIBDIR   = $(DESTDIR)$(PREFIX)/lib
DOCDIR   = $(DESTDIR)$(PREFIX)/share/doc/$(PROJ_NAME)

LIB_SRC = src/libgb/dict.c  \
          src/libgb/error.c \
          src/libgb/file.c  \
          src/libgb/fmt.c   \
          src/libgb/hdr.c

LIB_OBJ = $(LIB_SRC:%.c=$(BUILD)/%.o)
LIB     = $(BUILD)/libgb.a

## the vendored fft (third_party/pocketfft, bsd-3, kept byte for byte:
## its MANIFEST.toml carries the hashes and scripts/check_third_party.py
## holds them). it is compiled with the project's flags minus
## -Wconversion, the one warning upstream does not clear, and archived
## into libgb, so a tool links the fft as it links everything else.
FFT_SRC = third_party/pocketfft/pocketfft.c
FFT_OBJ = $(FFT_SRC:%.c=$(BUILD)/%.o)

## the fft's ten entry points carry the c prefix inside libgb, renamed
## by the preprocessor wherever pocketfft.h is read, so the vendored
## files stay byte for byte and a program that links libgb beside a
## pocketfft of its own meets no clash (docs/versioning.md sect. 2.3;
## scripts/check_abi.py fails an unprefixed symbol in the archive).
## src/libgb/CMakeLists.txt carries the same list.
FFT_NAMES = make_cfft_plan destroy_cfft_plan cfft_backward cfft_forward \
            cfft_length make_rfft_plan destroy_rfft_plan rfft_backward \
            rfft_forward rfft_length
CPPFLAGS += $(foreach s,$(FFT_NAMES),-D$(s)=gb_fft_$(s))

TEST_SRC = src/libgb/tests/test_dict.c \
           src/libgb/tests/test_fmt.c  \
           src/libgb/tests/test_hdr.c  \
           src/libgb/tests/test_file.c \
           src/libgb/tests/test_pocketfft.c
TEST_BIN = $(TEST_SRC:src/libgb/tests/%.c=$(BUILD)/%)

## the cli test links everything the launcher does except its main().
CLI_TEST_BIN = $(BUILD)/test_cli
CLI_TEST_OBJ = $(filter-out $(BUILD)/src/cli/main.o,$(CLI_OBJ))
SMOKE        = src/cli/tests/tools_smoke.sh

CORPUS_BIN = $(BUILD)/corpus_roundtrip
SCRATCH    = $(BUILD)/scratch

## the fft benchmark, PLAN sect. 10: built with everything, run on
## request (`make benchfft`), its numbers kept in
## docs/design/fft-benchmark.md.
BENCH_BIN  = $(BUILD)/fft_bench

## the multicall binary plus one symlink per tool. the tool list is
## generated from the tool.toml files into src/cli/tools.mk; adding a
## tool means a tool.toml and `scripts/codegen.py`, nothing else.
include src/cli/tools.mk

CLI_SRC = src/cli/gbcli.c  \
          src/cli/gbexpr.c \
          src/cli/gbreal.c \
          src/cli/gbutil.c \
          src/cli/main.c   \
          src/cli/tools.c  \
          $(TOOL_NAMES:%=tools/%/main.c)

CLI_OBJ  = $(CLI_SRC:%.c=$(BUILD)/%.o)
CLI_BIN  = $(BUILD)/$(CLI_PREFIX)

## each tool's build hash (#240, ADR 0076, docs/design/per-tool-hash.md):
## toolhash digests the tool's folder, the shared code, the Makefile and
## the configuration below into a table the launcher links, and
## --describe reports it. it runs on every build and rewrites
## tool_hashes.c only when its text changes, so a build with no change
## compiles nothing again. the cmake build runs the same program. the
## table's object lies beside the cli's own: a program that links the
## core's cli objects with tools of its own (docs/guide/writing-a-tool.md)
## takes the table with main.o, which names it; its own tools are not
## in it, so they report no build hash and are keyed by their binary.
TOOLHASH     = $(BUILD)/toolhash
TOOLHASH_CFG = $(BUILD)/toolhash.cfg
TOOLHASH_C   = $(BUILD)/tool_hashes.c
TOOLHASH_OBJ = $(BUILD)/src/cli/tool_hashes.o
TOOLHASH_SRC = src/libgb src/cli third_party/pocketfft meta/project.toml Makefile
toolhash_q   = '$(subst ','\'',$(1))'
CLI_LINK = $(TOOL_NAMES:%=$(BUILD)/$(CLI_PREFIX)%)

## a link in directory $(1) that points at the launcher and names no
## tool of the list $(2) is stale (a tool removed or renamed since it
## was made): take it away. a link that points anywhere else is
## another tree's and is left alone. `make uninstall` passes an empty
## list, so every link of the launcher goes.
PRUNE_LINKS = for l in $(1)/$(CLI_PREFIX)?*; do \
    [ -L "$$l" ] && [ "$$(readlink "$$l")" = "$(CLI_PREFIX)" ] || continue; \
    n=$${l\#\#*/$(CLI_PREFIX)}; \
    case " $(2) " in *" $$n "*) ;; *) rm -f "$$l" && echo "removed $$l";; esac; \
done

.PHONY: FORCE all test check sweeptmp asan coverage ompcheck corpus tools install uninstall checkinstall crosscheck properties segy bridge interchange plot golden realtool reference fixtures reviews wrappers functions device examples exampleflows checkdocs checkcite checkseam checkdefaults manual headers checkheaders checklink checkvendor linkrepro benchfft scenarios adversarial flowcli flowpipe flowres flowslurm flowremote flowmap flowrecover flowrepro flowtoolhash flowbench tutorials site checksite clean checkwidth checkpython

all: $(LIB) $(TEST_BIN) $(CLI_TEST_BIN) $(CORPUS_BIN) $(BENCH_BIN) tools

tools: $(CLI_BIN) $(CLI_LINK)
	@$(call PRUNE_LINKS,$(BUILD),$(TOOL_NAMES))

$(CLI_TEST_BIN): src/cli/tests/test_cli.c $(CLI_TEST_OBJ) $(LIB)
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) -Isrc/cli -Isrc/libgb/tests $(NAME_DEFS) \
	    $(ALL_CFLAGS) $< $(CLI_TEST_OBJ) $(LIB) $(LDLIBS) -o $@

$(CLI_OBJ): CPPFLAGS += -Isrc/cli $(NAME_DEFS)

## the table is compiled in the link's own recipe, never by a rule of
## its own: make 3.81 (macOS's) compares whole seconds, and took a
## table object compiled in the second the table was rewritten to be
## current, so gb was linked with new code and the old hashes. so
## every link takes the table as it is now.
$(CLI_BIN): $(CLI_OBJ) $(TOOLHASH_C) $(LIB)
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) -Isrc/cli $(ALL_CFLAGS) -c $(TOOLHASH_C) -o $(TOOLHASH_OBJ)
	$(LINK_ENV) $(CC) $(CLI_OBJ) $(TOOLHASH_OBJ) $(LIB) $(LDLIBS) -o $@

$(TOOLHASH): src/toolhash/toolhash.c
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(NAME_DEFS) $(ALL_CFLAGS) $< -o $@

## the configuration a tool is built under: the compiler, its version
## and target, and every flag, written afresh on every build and
## hashed whole into every tool. -Werror is left out: it fails a build
## or changes nothing, so `make WERROR=1` and `make` give one identity.
$(TOOLHASH_C): $(TOOLHASH) FORCE
	@printf '%s\n' $(call toolhash_q,build make) \
	    $(call toolhash_q,cc $(CC)) \
	    $(call toolhash_q,cc_version $(shell $(CC) --version 2>&1)) \
	    $(call toolhash_q,cc_machine $(shell $(CC) -dumpmachine 2>&1)) \
	    $(call toolhash_q,cppflags $(CPPFLAGS) -Isrc/cli $(NAME_DEFS)) \
	    $(call toolhash_q,cflags $(filter-out -Werror -Werror=%,$(ALL_CFLAGS))) \
	    $(call toolhash_q,ldflags $(LDFLAGS)) \
	    $(call toolhash_q,ldlibs $(LDLIBS)) \
	    $(call toolhash_q,macosx_deployment_target $(MACOSX_DEPLOYMENT_TARGET)) \
	    $(call toolhash_q,sdkroot $(SDKROOT)) > $(TOOLHASH_CFG)
	@$(TOOLHASH) -r . -c $(TOOLHASH_CFG) -o $@ \
	    $(TOOLHASH_SRC:%=-s %) $(TOOL_NAMES:%=-t %)


FORCE:

## argv[0] dispatch: each name is the same binary under another name.
$(CLI_LINK): $(CLI_BIN)
	@ln -sf $(CLI_PREFIX) $@

$(LIB): $(LIB_OBJ) $(FFT_OBJ)
	@mkdir -p $(dir $@)
	$(AR) rcs $@ $(LIB_OBJ) $(FFT_OBJ)

$(FFT_OBJ): ALL_CFLAGS += -Wno-conversion

$(BENCH_BIN): benchmarks/fft_bench.c $(LIB)
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(ALL_CFLAGS) $< $(LIB) $(LDLIBS) -o $@

$(BUILD)/%.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(ALL_CFLAGS) -c $< -o $@

$(BUILD)/%: src/libgb/tests/%.c $(LIB)
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) -Isrc/libgb/tests $(ALL_CFLAGS) $< $(LIB) $(LDLIBS) -o $@

test: all
	@mkdir -p $(SCRATCH)
	@rc=0; for t in $(TEST_BIN) $(CLI_TEST_BIN); do \
	    echo "== $$t"; \
	    GB_DATAPATH= $$t $(SCRATCH) || rc=1; \
	done; \
	echo "== $(SMOKE)"; \
	sh $(SMOKE) $(BUILD) $(CLI_PREFIX) $(SCRATCH)/tools $(PROJ_NAME) || rc=1; \
	if [ $$rc -eq 0 ]; then echo "all tests passed"; else echo "FAILURES"; fi; \
	exit $$rc

## before each python suite, the folders older runs left under the
## temp root (a failed run's, or one stopped by a signal) once
## nothing in them has changed for TMP_HOURS (#389).
SUITES = reference fixtures wrappers functions device examples properties crosscheck \
         golden plot segy bridge interchange reviews scenarios realtool adversarial \
         flowcli flowpipe flowres flowslurm flowremote flowmap flowrecover flowrepro \
         flowbench tutorials exampleflows
$(SUITES): sweeptmp

sweeptmp:
	@$(PYTHON) -B scripts/sweep_tmp.py --hours $(TMP_HOURS)

## the gate the release is judged by, in one word: the C tests, then
## every python suite ci runs, the flow suites last. each target is
## its own line below, so a single suite can be rerun alone. the
## suites needing numpy (reference, golden, segy, plot, properties)
## say so and skip out loud when it is absent.
check: test reference fixtures wrappers functions device examples properties crosscheck \
       golden plot segy bridge interchange reviews scenarios realtool adversarial flowcli flowpipe \
       flowres flowslurm flowremote flowmap flowrecover flowrepro flowtoolhash flowbench \
       tutorials exampleflows checkcite checkseam checkdefaults checkinstall checkwidth \
       checkpython linkrepro
	@echo "check: every suite passed"

asan:
	@$(MAKE) --no-print-directory ompcheck test \
	    BUILD=$(BUILD)-asan OPT="-O1 -g" \
	    CFLAGS="$(SANFLAGS)" \
	    LDLIBS="$(LDLIBS) $(SANFLAGS)"

## the line coverage of the C core and the python, report-only (the
## maintainer's ruling of 2026-11-09): every suite of check, on a
## build compiled with --coverage, every python process measured by
## coverage.py's startup hook, which COVERAGE_PROCESS_START arms (the
## tools the launcher execs included). needs coverage.py: pip install
## coverage. the table goes to standard out; $(COVDIR) keeps the
## files ci sends to Codecov. the build is $(COVBUILD), apart from the
## normal one; ci, on a fresh checkout, names build-make itself
## (COVBUILD=build-make), since three review scripts read that
## directory whatever build they are given. the guide's own compile
## lines (docs/guide/axis-ordering.md) link the instrumented library
## with a plain cc, so a cc first on PATH adds --coverage to every
## compile of the run, theirs included.
coverage:
	@rm -rf $(COVDIR) && mkdir -p $(COVDIR)/bin
	@printf '#!/bin/sh\nexec %s "$$@" --coverage\n' "$$(command -v $(CC))" \
	    > $(COVDIR)/bin/cc && chmod +x $(COVDIR)/bin/cc
	@find $(COVBUILD) -name '*.gcda' -exec rm -f {} + 2>/dev/null || true
	@PATH="$(CURDIR)/$(COVDIR)/bin:$$PATH" \
	 COVERAGE_PROCESS_START=$(CURDIR)/pyproject.toml \
	 COVERAGE_FILE=$(CURDIR)/$(COVDIR)/py \
	    $(MAKE) --no-print-directory check \
	    BUILD=$(COVBUILD) OPT="-O0 -g" \
	    CFLAGS="$(COVFLAGS)" \
	    LDLIBS="$(LDLIBS) $(COVFLAGS)"
	@COVERAGE_FILE=$(COVDIR)/py $(PYTHON) -m coverage combine -q
	@COVERAGE_FILE=$(COVDIR)/py $(PYTHON) -m coverage json -q -o $(COVDIR)/python.json
	@COVERAGE_FILE=$(COVDIR)/py $(PYTHON) -m coverage xml  -q -o $(COVDIR)/python.xml
	@$(PYTHON) -B scripts/coverage_summary.py --build $(COVBUILD) \
	    --python-json $(COVDIR)/python.json --codecov $(COVDIR)/c.json \
	    --table $(COVDIR)/summary.md

## a build that has openmp compiles its objects with it. the test
## binaries are compiled and linked in one step and get -fopenmp from
## LDLIBS either way, so this probe is what sees an object's flags.
ompcheck:
ifeq ($(OPENMP),y)
	@printf '#ifndef _OPENMP\n#error "CFLAGS lost -fopenmp"\n#endif\nint gb_ompcheck;\n' \
	    | $(CC) $(ALL_CFLAGS) -x c -c - -o /dev/null
endif

## the two implementations of the format must not disagree. see ADR 0009.
## the third, outside implementation (rsf_io.py) is loaded only when
## THIRD_READER names it or its directory (make crosscheck
## THIRD_READER=<dir>);
## without it the run says so and covers the two in the tree.
crosscheck: tools
	@$(PYTHON) -B tests/io/crosscheck.py --build $(BUILD) \
	    $(if $(CORPUS),--corpus $(CORPUS)) \
	    $(if $(THIRD_READER),--rsf-io $(THIRD_READER))

## the read(write(x)) == x property, PLAN sect. 7.3. needs hypothesis,
## which is a test dependency only: pip install -e ".[test]"
properties:
	@GB_BUILD=$(BUILD) $(PYTHON) -B tests/io/test_properties.py

## the segy and su conversion rules of docs/specs/segy-v1.md and the
## chunkstore of docs/specs/chunkstore-v1.md, both directions, from
## hand-built fixtures, the miniseed reader of docs/specs/mseed-v1.md,
## the hdf5 and level 5 MAT-file readers of docs/specs/hdf5-v1.md and
## mat5-v1.md, and the converter on top of them. needs numpy; the zarr
## suite skips out loud when zarr is not installed.
segy:
	@$(PYTHON) -B tests/io/test_segy.py
	@$(PYTHON) -B tests/io/test_su.py
	@$(PYTHON) -B tests/io/test_mseed.py
	@$(PYTHON) -B tests/io/test_segd.py
	@$(PYTHON) -B tests/io/test_hdf5.py
	@$(PYTHON) -B tests/io/test_mat5.py
	@$(PYTHON) -B tests/io/test_convert.py
	@$(PYTHON) -B tests/io/test_zarr.py

## the SPECFEM3D and MTUQ bridges and the SAC format of
## docs/specs/specfem3d-bridge-v1.md and sac-v1.md, and the SPECFEM2D
## bridge of specfem2d-bridge-v1.md, against closed forms, hand-built
## fixtures and a stored run, no program installed, and the 3-D
## bridge's survey mode (sect. 11) against stored surveys. needs numpy.
## SPECFEM_BIN adds the real 3-D runs, GB_SF3D_PARITY the parity case,
## GB_SEM3D_PARITY the survey mode's parity with its package, and
## SPECFEM2D_BIN with SPECFEM2D_DATA the real 2-D runs; without them
## those legs say they are skipped.
bridge:
	@$(PYTHON) -B tests/bridge/test_bridge.py
	@$(PYTHON) -B tests/bridge/test_specfem2d.py
	@$(PYTHON) -B tests/bridge/test_specfem3d_survey.py

## the interchange conventions of docs/specs/rsf-v1.md (epoch<i>,
## coord<i>) and the rsf files DASCore wrote (tests/io/dascore), read
## without DASCore. needs numpy.
interchange:
	@$(PYTHON) -B tests/io/test_interchange.py

## the three drawings on their geometry and refusals. needs numpy;
## skips out loud when matplotlib is not installed.
plot:
	@$(PYTHON) -B tests/plot/test_plot.py

## gbin's report over the synthetic corpus against its committed
## baseline, which was checked against the reference tool (on values;
## the spelling diverges by ADR 0006 as amended) before being
## recorded. this is the parity criterion's proxy in ci; the real
## thing stays local (PLAN sect. 5.5).
golden: tools
	@$(PYTHON) -B tests/io/golden.py --build $(BUILD)

## every compute tool against an independent numpy reference, the
## tool exit criterion of PLAN sect. 5.5. needs numpy. --self-test
## first holds --only, which runs one tool's functions (issue 309).
reference: tools
	@$(PYTHON) -B tests/tools/test_reference.py --build $(BUILD) --self-test
	@$(PYTHON) -B tests/tools/test_reference.py --build $(BUILD)

## the review's independent fixtures (2026-09-26 review sect. 4.9): each
## tool against an analytic or hand-worked answer. needs numpy.
fixtures: tools
	@$(PYTHON) -B tests/tools/test_fixtures.py --build $(BUILD)

## the 2026-09-26 review's scripts whose findings are closed, each
## run unchanged and held to exit 0, so a bug they found stays found
## (the 2026-10-10 review, T11); the open ones are listed in the
## runner's header. needs numpy; skips out loud without.
reviews: tools
	@$(PYTHON) -B tests/reviews/run_closed.py --build $(BUILD)

## the generated python wrappers against the registry, stdlib only.
wrappers: tools
	@$(PYTHON) -B tests/tools/test_wrappers.py --build $(BUILD)

## a python-backed tool as a function (ADR 0046, the amendment of
## 2026-12-01): each converted tool's run() against its own command
## line, byte for byte, and its refusals as ToolError. needs numpy;
## skips out loud without.
functions: tools
	@$(PYTHON) -B tests/tools/test_functions.py --build $(BUILD)

## the device story's codegen gate: the [device] refusals fire and
## the shipped registry stays cpu-only in --describe. stdlib only.
device: tools
	@$(PYTHON) -B tests/tools/test_device.py --build $(BUILD)

## every [[example]] in every tool.toml runs and prints what it says
## it prints (PLAN sect. 7.5.2); the manuals never show a command
## that no longer works. stdlib python only.
examples: tools
	@$(PYTHON) -B scripts/test_examples.py --build $(BUILD)

## every flow under examples/ runs, holds its outputs to its own
## check.py, plans idle, and reproduces bit for bit under gb repro
## (PLAN sect. 7.5.5); the self-test first proves the gate can fail.
## the examples need numpy and matplotlib and skip out loud without.
exampleflows: tools
	@$(PYTHON) -B scripts/test_examples.py --build $(BUILD) --self-test
	@$(PYTHON) -B scripts/test_examples.py --build $(BUILD) --flows examples

## the documentation coverage gate (PLAN sect. 7.5.3): summary,
## description, usage, inputs, examples, and a doc on every param.
checkdocs:
	@$(PYTHON) -B scripts/check_docs.py

## a tool's header Algorithm: line, its tool.toml references (what the
## manual prints) and its PROVENANCE.md line cite the same sources (the
## 2026-10-15 review, N9); the self-test proves each break is caught.
checkcite:
	@$(PYTHON) -B scripts/check_citations.py --self-test
	@$(PYTHON) -B scripts/check_citations.py

## a python-backed tool is a function first, and python never starts
## python through a shim (ADR 0046, the amendment of 2026-12-01): the
## engine's table against the launcher calls, run() against each
## tool's page, nothing started as a subprocess; the self-test proves
## each break is caught. stdlib only.
checkseam:
	@$(PYTHON) -B scripts/check_seam.py --self-test
	@$(PYTHON) -B scripts/check_seam.py

## a parameter's default is written twice, in tool.toml for the manual
## and as the last argument of its getter for the tool, and the two are
## one value wherever both are literals (issue #303); checkseam holds a
## python-backed tool's run() keywords the same way. the self-test
## proves each kind of difference is caught. stdlib only.
checkdefaults:
	@$(PYTHON) -B scripts/check_defaults.py --self-test
	@$(PYTHON) -B scripts/check_defaults.py

## no line of a shell block on the reader's pages is wider than the 80
## characters a code box of the site shows (issue #273); the self-test
## proves a long line is caught and a broken one is not. stdlib only.
checkwidth:
	@$(PYTHON) -B scripts/check_code_width.py --self-test
	@$(PYTHON) -B scripts/check_code_width.py

## the manual as one searchable pdf, toc and index included, from the
## guides, the generated tool pages, and the specs (pet-peeves 21).
## needs pandoc and a latex; nothing else in the build does.
manual:
	@$(PYTHON) -B scripts/build_manual.py

## every source file carries the uniform header (scripts/gbheader.py)
## with its written and updated months true to git; `make headers`
## stamps, `make checkheaders` is the ci gate.
headers:
	@$(PYTHON) -B scripts/stamp_headers.py

checkheaders:
	@$(PYTHON) -B scripts/stamp_headers.py --check

## PLAN sect. 7.4 gate 4: nothing built here references or links fftw,
## gsl, or readline. reads every binary under $(BUILD) with nm and ldd.
checklink: all
	@$(PYTHON) -B scripts/check_link_map.py --build $(BUILD)

## the scripts read toml with tomllib, which python carries from 3.11;
## under an older python3 each stops with one sentence naming the
## version, not a traceback (#301). the run under an older python is
## made where the machine has one (macOS and Rocky 9 carry 3.9).
checkpython:
	@$(PYTHON) -B scripts/check_python_floor.py

## a rebuild with no source change gives a gb of the same bytes (#240):
## the tools built afresh in a scratch build, one object removed and
## compiled again, the build removed and made again. macOS only; it
## skips elsewhere and says why.
linkrepro:
	@$(PYTHON) -B tests/link/test_link_repro.py --make $(MAKE) \
	    --scratch $(SCRATCH)/linkrepro

## PLAN sect. 7.4 gate 5, in the form the tree enforces: every vendored
## file is byte for byte what its MANIFEST.toml says, under a permitted
## licence, and named in NOTICE.
checkvendor:
	@$(PYTHON) -B scripts/check_third_party.py

## the vendored fft timed at seismic trace lengths (PLAN sect. 10).
benchfft: $(BENCH_BIN)
	@$(BENCH_BIN)

## the flow engine driving the built tools for real, phase 1 review
## sect. 5.3. stdlib python only.
realtool: tools
	@$(PYTHON) -B tests/flow/test_real_tool.py --build $(BUILD)

## the phase 3 perturbation suite (PLAN sect. 8), serially and under
## the pool, which must make the same decisions. stdlib python only,
## no build needed.
scenarios:
	@$(PYTHON) -B tests/flow/run_scenarios.py
	@$(PYTHON) -B tests/flow/run_scenarios.py --jobs 2

## the adversarial false-negative suite, phase 3 exit criterion.
## stdlib python only, no build needed.
adversarial:
	@$(PYTHON) -B tests/flow/run_adversarial.py

## the flow verbs driven through the built launcher, ADR 0010.
## stdlib python only.
flowcli: tools
	@$(PYTHON) -B tests/flow/test_cli.py --build $(BUILD)

## the pipeline DSL at the engine level, PLAN sect. 6.3. stdlib
## python only.
flowpipe: tools
	@$(PYTHON) -B tests/flow/test_pipeline.py --build $(BUILD)

## Resources and the pool's cpu-weighted admission, PLAN sect. 6.5.
## action-backed tasks only, so no tools needed.
flowres:
	@$(PYTHON) -B tests/flow/test_resources.py

## the SLURM submitter against a stubbed sbatch, ADR 0011. no SLURM
## and no tools needed.
flowslurm:
	@$(PYTHON) -B tests/flow/test_slurm.py

## a task on another host (issue #550, ADR 0081) against a stand-in
## for ssh and the real rsync; the tool tasks need the tools.
flowremote: tools
	@$(PYTHON) -B tests/flow/test_remote.py --build $(BUILD)

## f.map, f.fetch, and the trust story, PLAN sect. 6.3 to 6.5.
flowmap: tools
	@$(PYTHON) -B tests/flow/test_map.py --build $(BUILD)

## the recovery kit through the launcher: gb orphans walks the
## GB_DATAPATH mirror, gb lineage reads the sidecars (ADR 0013).
flowrecover: tools
	@$(PYTHON) -B tests/flow/test_recovery.py --build $(BUILD)

## gb repro through the launcher: a rerun in a scratch tree of links,
## held to the sidecars, the flow directory never written (ADR 0021).
flowrepro: tools
	@$(PYTHON) -B tests/flow/test_repro.py --build $(BUILD)

## each tool keyed by its build hash, what it is built from (#240, ADR
## 0076): tools built from a scratch copy of the tree, edited tool by
## tool. stdlib python, make and the compiler.
flowtoolhash:
	@$(PYTHON) -B tests/flow/test_tool_hash.py --scratch $(SCRATCH)/toolhash

## the planning-time budgets of PLAN sect. 6.2, measured and printed;
## asserted only under --assert-budgets or GB_BENCH_ASSERT=1, so a
## loaded machine does not redden the gate. stdlib python only, no
## build needed.
flowbench:
	@$(PYTHON) -B tests/flow/bench.py

## the tutorials and the guide run as written: every block they mark,
## in order, the slurm tutorial against a stubbed scheduler, the tool
## tutorial in a throwaway copy of the tree. needs numpy, matplotlib,
## and a c compiler.
tutorials: tools
	@$(PYTHON) -B tests/docs/run_tutorials.py --build $(BUILD)

## the website (PLAN sect. 7.6): every example flow run for its
## figures, and every tutorial that marks a figure, then mkdocs over
## docs/ in strict mode, into build-site/site.
## needs the python package's docs and plot extras; nothing else in the
## build does, so the first line says so before the minute of flows and
## tutorials that comes ahead of mkdocs.
## NO_MKDOCS_2_WARNING silences a banner, not a warning.
site: tools
	@$(PYTHON) -c 'import mkdocs, material, mkdocstrings' 2>/dev/null || { \
	    echo 'make site: $(PYTHON) has no mkdocs, mkdocs-material or mkdocstrings: the site needs the docs and plot extras, $(PYTHON) -m pip install -e ".[plot,docs]"' >&2; \
	    exit 1; }
	@$(PYTHON) -B scripts/build_gallery.py --build $(BUILD)
	@$(PYTHON) -B tests/docs/run_tutorials.py --build $(BUILD) --figures build-site/figures
	@NO_MKDOCS_2_WARNING=1 $(PYTHON) -B -m mkdocs build

## the site's gates (PLAN sect. 8, phase 9, and sect. 7.5.3 gates 9 and
## 9c): every page from a tracked file, every link resolving, the tool
## index agreeing with --describe, every display formula within its
## column at a phone's width and a desktop's (headless chrome, skipped
## out loud without one), and the brand swappable. the site is
## built a second time as mike builds the version dev, and its 404 page
## held to /dev/, the directory that version is served from (#276).
checksite: site
	@$(PYTHON) -B scripts/check_site.py --self-test
	@$(PYTHON) -B scripts/check_site.py --build $(BUILD)
	@MIKE_DOCS_VERSION=dev NO_MKDOCS_2_WARNING=1 $(PYTHON) -B -m mkdocs build --quiet --site-dir build-site/version-dev
	@$(PYTHON) -B scripts/check_site.py --site build-site/version-dev --base /dev/
	@$(PYTHON) -B scripts/check_brand.py

## the corpus is real user data and is never committed. point CORPUS at
## a directory of .rsf files. see PLAN.md sect. 5.5.
corpus: $(CORPUS_BIN)
	@if [ -z "$(CORPUS)" ]; then \
	    echo "usage: make corpus CORPUS=<dir-of-rsf-files>" >&2; exit 2; \
	fi
	@mkdir -p $(SCRATCH)/corpus
	@GB_DATAPATH= $(CORPUS_BIN) $(CORPUS) $(SCRATCH)/corpus

## the tree cmake --install lays down, but for the shared libgb that
## cmake builds and installs (GB_SHARED) and this build does not, and
## the archive, which cmake installs only with GB_INSTALL_STATIC=ON
## (issues 299 and #472; tests/install/test_install.py compares the
## two): a downstream C consumer needs the headers and a library, and
## NOTICE says pocketfft's BSD text must travel with any binary
## redistribution, so both installs place them. a change here belongs
## in CMakeLists.txt too.
install: tools
	@mkdir -p $(BINDIR) $(PYDIR) $(COMPDIR) $(MODDIR) $(INCDIR) $(LIBDIR) $(DOCDIR)
	install -m 755 $(CLI_BIN) $(BINDIR)/$(CLI_PREFIX)
	@for t in $(TOOL_NAMES); do ln -sf $(CLI_PREFIX) $(BINDIR)/$(CLI_PREFIX)$$t; done
	@$(call PRUNE_LINKS,$(BINDIR),$(TOOL_NAMES))
	@rm -rf $(PYDIR)/$(PROJ_NAME)
	@cp -R python/$(PROJ_NAME) $(PYDIR)/
	@find $(PYDIR) -name __pycache__ -type d -prune -exec rm -rf {} +
	install -m 644 completions/$(CLI_PREFIX).bash $(COMPDIR)/$(CLI_PREFIX)
	install -m 644 src/libgb/include/gb/*.h $(INCDIR)/
	install -m 644 $(LIB) $(LIBDIR)/
	install -m 644 LICENSE NOTICE $(DOCDIR)/
	@for d in third_party/*/; do \
	    n=$$(basename $$d); mkdir -p $(DOCDIR)/third_party/$$n; \
	    for f in $$d/LICENSE* $$d/NOTICE*; do [ ! -f "$$f" ] || install -m 644 "$$f" $(DOCDIR)/third_party/$$n/; done; \
	done
	@sed -e 's|@PREFIX@|$(PREFIX)|g' -e 's|@VERSION@|$(VERSION)|g' \
	     -e 's|@NAME@|$(PROJ_NAME)|g' meta/modulefile.in > $(MODDIR)/$(VERSION)
	@echo "installed $(PROJ_NAME) $(VERSION) under $(PREFIX)"
	@echo "  PATH:   $(PREFIX)/bin"
	@echo "  module: module use $(PREFIX)/share/modulefiles && module load $(PROJ_NAME)"

## what install placed, named from the same lists install uses, and
## nothing else: the launcher and each link that points at it, the
## python package, the completion file, this version's modulefile,
## the headers, the archive and the licence texts. a directory goes
## only when it is one of ours and empty, so bin, lib and share stay,
## as does another version's modulefile.
uninstall:
	rm -f $(BINDIR)/$(CLI_PREFIX)
	@$(call PRUNE_LINKS,$(BINDIR),)
	rm -rf $(PYDIR)/$(PROJ_NAME)
	rm -f $(COMPDIR)/$(CLI_PREFIX) $(MODDIR)/$(VERSION) $(LIBDIR)/$(notdir $(LIB))
	rm -f $(addprefix $(INCDIR)/,$(notdir $(wildcard src/libgb/include/gb/*.h)))
	rm -f $(DOCDIR)/LICENSE $(DOCDIR)/NOTICE
	@for d in third_party/*/; do \
	    n=$$(basename $$d); \
	    for f in $$d/LICENSE* $$d/NOTICE*; do [ -f "$$f" ] && rm -f $(DOCDIR)/third_party/$$n/$$(basename $$f); done; \
	    rmdir $(DOCDIR)/third_party/$$n 2>/dev/null; \
	done; \
	for d in $(DOCDIR)/third_party $(DOCDIR) $(INCDIR) $(MODDIR) $(PYDIR) $(DESTDIR)$(PREFIX)/lib/$(PROJ_NAME); do \
	    rmdir $$d 2>/dev/null; \
	done; \
	echo "uninstalled $(PROJ_NAME) $(VERSION) from $(PREFIX)"

## make install into a scratch prefix over a stale link of the launcher
## and beside another tree's link, then make uninstall: the stale link
## goes, the other stays, and nothing of ours is left (issues 267, 310).
## make only; no cmake, nothing installed outside the scratch prefix.
checkinstall: tools
	@$(PYTHON) -B tests/install/test_install.py --build $(BUILD)

clean:
	rm -rf $(BUILD) $(BUILD)-asan $(BUILD)-cov

## the generated header dependencies. the test and tool binaries are
## compiled in one step, so their .d files sit beside the binary.
DEPS = $(LIB_OBJ:.o=.d) $(FFT_OBJ:.o=.d) $(CLI_OBJ:.o=.d) \
       $(TEST_BIN:=.d) $(CLI_TEST_BIN:=.d) $(CORPUS_BIN:=.d) $(BENCH_BIN:=.d)
-include $(DEPS)
