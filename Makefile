## SPDX-License-Identifier: Apache-2.0
## SPDX-FileCopyrightText: 2026 The gabbro authors

## dependency-free build of the c core. needs a c99 compiler and make,
## and nothing else: no cmake, no ninja, no python, no libraries.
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
##     make asan                   rebuild with asan + ubsan, then test
##     make corpus CORPUS=<dir>    round-trip a directory of .rsf files
##     make clean
##
## -Werror is off here on purpose: this path exists to work on an
## unknown compiler. the cmake build turns it on by default, and ci
## treats warnings as errors there. pass WERROR=1 to match.

CC      ?= cc
BUILD   ?= build-make
CORPUS  ?=
WERROR  ?=

WARN     = -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wstrict-prototypes
OPT     ?= -O2 -g
CSTD     = -std=c99

ifeq ($(WERROR),1)
WARN += -Werror
endif

## 64-bit file offsets everywhere, plus the posix declarations that
## fseeko, strtof, and setenv sit behind under a strict -std=c99.
CPPFLAGS += -Isrc/libgb/include -Isrc/libgb -D_FILE_OFFSET_BITS=64
ifeq ($(shell uname -s),Darwin)
CPPFLAGS += -D_DARWIN_C_SOURCE
else
CPPFLAGS += -D_POSIX_C_SOURCE=200809L
endif

CFLAGS  += $(CSTD) $(OPT) $(WARN)
LDLIBS  += -lm

SANFLAGS = -fsanitize=address,undefined -fno-omit-frame-pointer

LIB_SRC = src/libgb/dict.c  \
          src/libgb/error.c \
          src/libgb/file.c  \
          src/libgb/fmt.c   \
          src/libgb/hdr.c

LIB_OBJ = $(LIB_SRC:%.c=$(BUILD)/%.o)
LIB     = $(BUILD)/libgb.a

TEST_SRC = src/libgb/tests/test_dict.c \
           src/libgb/tests/test_fmt.c  \
           src/libgb/tests/test_hdr.c  \
           src/libgb/tests/test_file.c
TEST_BIN = $(TEST_SRC:src/libgb/tests/%.c=$(BUILD)/%)

CORPUS_BIN = $(BUILD)/corpus_roundtrip
SCRATCH    = $(BUILD)/scratch

.PHONY: all test asan corpus clean

all: $(LIB) $(TEST_BIN) $(CORPUS_BIN)

$(LIB): $(LIB_OBJ)
	@mkdir -p $(dir $@)
	$(AR) rcs $@ $(LIB_OBJ)

$(BUILD)/%.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

$(BUILD)/%: src/libgb/tests/%.c $(LIB)
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) -Isrc/libgb/tests $(CFLAGS) $< $(LIB) $(LDLIBS) -o $@

test: all
	@mkdir -p $(SCRATCH)
	@rc=0; for t in $(TEST_BIN); do \
	    echo "== $$t"; \
	    DATAPATH= $$t $(SCRATCH) || rc=1; \
	done; \
	if [ $$rc -eq 0 ]; then echo "all tests passed"; else echo "FAILURES"; fi; \
	exit $$rc

asan:
	@$(MAKE) --no-print-directory test \
	    BUILD=$(BUILD)-asan OPT="-O1 -g" \
	    CFLAGS="$(CSTD) -O1 -g $(WARN) $(SANFLAGS)" \
	    LDLIBS="$(LDLIBS) $(SANFLAGS)"

## the corpus is real user data and is never committed. point CORPUS at
## a directory of .rsf files. see PLAN.md sect. 5.5.
corpus: $(CORPUS_BIN)
	@if [ -z "$(CORPUS)" ]; then \
	    echo "usage: make corpus CORPUS=<dir-of-rsf-files>" >&2; exit 2; \
	fi
	@mkdir -p $(SCRATCH)/corpus
	@DATAPATH= $(CORPUS_BIN) $(CORPUS) $(SCRATCH)/corpus

clean:
	rm -rf $(BUILD) $(BUILD)-asan
