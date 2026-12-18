## build entry point for the c core.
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

## build entry point for the c core.
##
## the project name, the library name, and the c symbol prefix are read
## out of meta/project.toml rather than written here, so that gate 9b
## (PLAN.md sect. 2.4) stays honest and a rebrand touches one file.
##
## see PLAN.md sect. 7.1 (layout) and sect. 7.2 (build).

cmake_minimum_required(VERSION 3.24)

function(gb_read_meta key out)
    file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/meta/project.toml" _lines
         REGEX "^[ \t]*${key}[ \t]*=")
    list(GET _lines 0 _line)
    string(REGEX REPLACE "^[^\"]*\"([^\"]*)\".*$" "\\1" _val "${_line}")
    set(${out} "${_val}" PARENT_SCOPE)
endfunction()

gb_read_meta(name       GB_NAME)
gb_read_meta(c_library  GB_C_LIBRARY)
gb_read_meta(cli_prefix GB_CLI_PREFIX)

## cmake target names cannot carry the lib prefix that the artefact
## gets on disk, so the target is the library name with `lib` stripped.
string(REGEX REPLACE "^lib" "" GB_LIB "${GB_C_LIBRARY}")

## the version is GB_VERSION in src/libgb/include/gb/version.h; this
## literal and pyproject.toml's are held equal to it by
## scripts/check_version.py in the policy gates, since neither cmake
## nor setuptools reads a C header on its own. cmake takes numbers
## only, so between releases this is the next release's, without the
## .dev0 that GB_VERSION carries.
project(${GB_NAME} VERSION 0.2.0 LANGUAGES C)

## the modulefile is named and headed by the whole GB_VERSION, .dev0
## included, as the Makefile's install names it; read from the header so
## the two installs lay down the same tree.
file(STRINGS src/libgb/include/gb/version.h gb_version_line
     REGEX "^#define GB_VERSION +\"")
string(REGEX REPLACE "^#define GB_VERSION +\"([^\"]*)\".*" "\\1"
       GB_FULL_VERSION "${gb_version_line}")

## a single-config generator given no build type compiles with no -O
## flag at all; take the type ci names, which is the Makefile's -O2 -g.
get_property(GB_MULTI_CONFIG GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
if(NOT GB_MULTI_CONFIG AND NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "the build type" FORCE)
    message(STATUS "no build type given: building RelWithDebInfo (-DCMAKE_BUILD_TYPE= overrides)")
endif()

set(CMAKE_C_STANDARD          99)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS        OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

## -Werror only when asked for: a compiler newer than the ones ci holds
## the code to may warn where they do not, and a packager's build
## (conda-forge's, a distribution's) should not stop on that. ci builds
## with -DGB_WERROR=ON on every leg (issue #472).
option(GB_BUILD_TESTS    "build the c test suite"                    ON)
option(GB_WERROR         "treat warnings as errors (ci turns it on)" OFF)
option(GB_SANITIZE       "build with asan and ubsan"                 OFF)
option(GB_INSTALL_PYTHON "install the python package for gb to find" ON)

add_library(gb_flags INTERFACE)
target_compile_options(gb_flags INTERFACE
    -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wstrict-prototypes)
if(GB_WERROR)
    target_compile_options(gb_flags INTERFACE -Werror)
endif()

## 64-bit file offsets everywhere, and the posix declarations that
## fseeko, strtof, setenv, and realpath live behind under a strict
## -std=c99. _XOPEN_SOURCE=700 implies posix 2008 and adds the xsi
## declarations: some glibc versions keep realpath behind the latter,
## and which ones a given runner has is not worth betting the build on.
target_compile_definitions(gb_flags INTERFACE _FILE_OFFSET_BITS=64)
## openmp when the compiler has it (the streaming tools run their
## traces in parallel, the same bytes at any thread count); the same
## code builds single-threaded without it.
##
## apple's clang carries no openmp runtime; homebrew's libomp serves
## when it is installed (brew install libomp), and OpenMP_ROOT is the
## hint FindOpenMP needs to see it. the configure looks where the
## Makefile does: where `brew --prefix libomp` says when brew is on
## PATH, then in /opt/homebrew/opt/libomp and /usr/local/opt/libomp,
## and takes the first that holds omp.h, since brew names the place
## whether or not anything is there. a root the caller names
## (-DOpenMP_ROOT=<dir>, or in the environment) is left alone, and
## -DCMAKE_DISABLE_FIND_PACKAGE_OpenMP=ON turns openmp off anywhere.
## the configure says in one line whether openmp is on.
if(CMAKE_C_COMPILER_ID STREQUAL "AppleClang" AND NOT CMAKE_DISABLE_FIND_PACKAGE_OpenMP
   AND NOT DEFINED OpenMP_ROOT AND NOT DEFINED ENV{OpenMP_ROOT})
    set(GB_LIBOMP_LOOK "")
    find_program(GB_BREW brew)
    if(GB_BREW)
        execute_process(COMMAND ${GB_BREW} --prefix libomp
                        OUTPUT_VARIABLE GB_LIBOMP_BREW
                        OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
        list(APPEND GB_LIBOMP_LOOK "${GB_LIBOMP_BREW}")
    endif()
    list(APPEND GB_LIBOMP_LOOK /opt/homebrew/opt/libomp /usr/local/opt/libomp)
    foreach(GB_LIBOMP IN LISTS GB_LIBOMP_LOOK)
        if(GB_LIBOMP AND EXISTS "${GB_LIBOMP}/include/omp.h")
            set(OpenMP_ROOT "${GB_LIBOMP}")
            break()
        endif()
    endforeach()
endif()
find_package(OpenMP COMPONENTS C)
if(OpenMP_C_FOUND)
    target_link_libraries(gb_flags INTERFACE OpenMP::OpenMP_C)
    if(CMAKE_C_COMPILER_ID STREQUAL "AppleClang" AND DEFINED OpenMP_ROOT)
        message(STATUS "openmp: on (${OpenMP_C_FLAGS}, libomp at ${OpenMP_ROOT})")
    else()
        message(STATUS "openmp: on (${OpenMP_C_FLAGS})")
    endif()
elseif(CMAKE_DISABLE_FIND_PACKAGE_OpenMP)
    message(STATUS "openmp: off (CMAKE_DISABLE_FIND_PACKAGE_OpenMP)")
elseif(CMAKE_C_COMPILER_ID STREQUAL "AppleClang")
    message(STATUS "openmp: off, the tools run on one thread (no libomp was found: brew install libomp, then configure again)")
else()
    message(STATUS "openmp: off, the tools run on one thread")
endif()
if(APPLE)
    target_compile_definitions(gb_flags INTERFACE _DARWIN_C_SOURCE)
else()
    target_compile_definitions(gb_flags INTERFACE _XOPEN_SOURCE=700)
endif()

if(GB_SANITIZE)
    target_compile_options(gb_flags INTERFACE
        -fsanitize=address,undefined -fno-omit-frame-pointer -g)
    target_link_options(gb_flags INTERFACE -fsanitize=address,undefined)
endif()

add_subdirectory(src/libgb)

if(GB_BUILD_TESTS)
    enable_testing()
    add_subdirectory(src/libgb/tests)
endif()

add_subdirectory(src/cli)
add_subdirectory(benchmarks)

## the rest of the install: the python package where the launcher
## probes for it, the completion file, and a modulefile that adds bin
## to PATH and nothing else. mirrors the Makefile's install target,
## which places no shared libgb: this one installs it too while
## GB_SHARED is on, the default (issue 299). GB_INSTALL_PYTHON=OFF
## leaves the python package out, for a packager that ships it as a
## package of its own (pip, conda): gb then runs a python3 that
## imports that one (issue #472).
if(GB_INSTALL_PYTHON)
    install(DIRECTORY python/${GB_NAME} DESTINATION lib/${GB_NAME}/python
            PATTERN __pycache__ EXCLUDE)
endif()
install(FILES completions/${GB_CLI_PREFIX}.bash
        DESTINATION share/bash-completion/completions
        RENAME ${GB_CLI_PREFIX})
## the prefix goes in when the install runs, not when cmake configures:
## `cmake --install build --prefix X` names X only then, and a prefix
## written at configure time put /usr/local/bin on PATH for an install
## under X (issue 300). DESTDIR stays out of the line, as in make's.
set(PREFIX  @PREFIX@)
set(VERSION ${GB_FULL_VERSION})
set(NAME    ${GB_NAME})
configure_file(meta/modulefile.in ${CMAKE_BINARY_DIR}/modulefile.in @ONLY)
install(CODE "file(READ \"${CMAKE_BINARY_DIR}/modulefile.in\" gb_mod)
    string(REPLACE @PREFIX@ \"\${CMAKE_INSTALL_PREFIX}\" gb_mod \"\${gb_mod}\")
    file(WRITE \"${CMAKE_BINARY_DIR}/modulefile\" \"\${gb_mod}\")")
install(FILES ${CMAKE_BINARY_DIR}/modulefile
        DESTINATION share/modulefiles/${GB_NAME}
        RENAME ${GB_FULL_VERSION})

## the licence texts travel with the binaries: NOTICE says pocketfft's
## BSD text must be reproduced in a binary redistribution, so every
## install lays down LICENSE, NOTICE and each vendored tree's licence
## and notice under share/doc/<name>/ (the two specfem ports carry a
## NOTICE, issue #472). the Makefile's install target does the same; a
## change here belongs there too.
install(FILES LICENSE NOTICE DESTINATION share/doc/${GB_NAME})
install(DIRECTORY third_party/ DESTINATION share/doc/${GB_NAME}/third_party
        FILES_MATCHING PATTERN "LICENSE*" PATTERN "NOTICE*")
