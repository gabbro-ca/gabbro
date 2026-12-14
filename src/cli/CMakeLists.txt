## the multicall launcher and the tools it dispatches to.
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

## the multicall launcher and the tools it dispatches to. the tool
## list is generated from the tool.toml files (scripts/codegen.py),
## the same source that feeds the Makefile and the registry in
## tools.c, so the copies cannot drift.

include(${CMAKE_CURRENT_SOURCE_DIR}/tools.cmake)

set(GB_TOOL_SRC "")
foreach(t IN LISTS GB_TOOL_NAMES)
    list(APPEND GB_TOOL_SRC ${CMAKE_SOURCE_DIR}/tools/${t}/main.c)
endforeach()

add_library(gb_cli STATIC gbcli.c gbexpr.c gbreal.c gbutil.c tools.c ${GB_TOOL_SRC})

## the cli reaches libgb's private headers for the parameter store and
## the number formatter, which are shared with the library rather than
## reimplemented.
target_include_directories(gb_cli PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/src/libgb
    ${CMAKE_SOURCE_DIR}/third_party)

target_compile_definitions(gb_cli PUBLIC
    GB_NAME="${GB_NAME}"
    GB_CLI_PREFIX="${GB_CLI_PREFIX}")
target_link_libraries(gb_cli PUBLIC  ${GB_LIB})
target_link_libraries(gb_cli PRIVATE gb_flags)

## the library target already answers to the bare prefix, so the
## executable target carries a distinct name and is renamed on output.
add_executable(gb_launcher main.c)
set_target_properties(gb_launcher PROPERTIES OUTPUT_NAME ${GB_CLI_PREFIX})
target_link_libraries(gb_launcher PRIVATE gb_cli gb_flags)

## each tool's build hash (#240, ADR 0076, docs/design/per-tool-hash.md),
## made by the program the Makefile runs too: the tool's folder, the
## shared code, the cmake files and the configuration below, into a
## table only the launcher links. it runs on every build and rewrites
## tool_hashes.c only when its text changes, and then removes the
## table's object and gb (-d), so the launcher's own step, a make of
## its own, compiles and links them again whatever the times say: a
## make that compares whole seconds (macOS's 3.81) can take an object
## made in the second its source was rewritten to be current. -Werror
## is left out, as the Makefile leaves it out: it fails a build or
## changes nothing.
add_executable(gb_toolhash ${CMAKE_SOURCE_DIR}/src/toolhash/toolhash.c)
target_link_libraries(gb_toolhash PRIVATE gb_flags)
target_compile_definitions(gb_toolhash PRIVATE GB_NAME="${GB_NAME}")

execute_process(COMMAND ${CMAKE_C_COMPILER} --version
                OUTPUT_VARIABLE _gb_cc_version ERROR_VARIABLE _gb_cc_version
                OUTPUT_STRIP_TRAILING_WHITESPACE)
execute_process(COMMAND ${CMAKE_C_COMPILER} -dumpmachine
                OUTPUT_VARIABLE _gb_cc_machine ERROR_QUIET
                OUTPUT_STRIP_TRAILING_WHITESPACE)
string(REPLACE "\n" " " _gb_cc_version "${_gb_cc_version}")
set(_gb_cfg "build cmake
config $<CONFIG>
cc ${CMAKE_C_COMPILER} ${CMAKE_C_COMPILER_ID} ${CMAKE_C_COMPILER_VERSION}
cc_version ${_gb_cc_version}
cc_machine ${_gb_cc_machine}
cflags ${CMAKE_C_FLAGS}
cflags_debug ${CMAKE_C_FLAGS_DEBUG}
cflags_release ${CMAKE_C_FLAGS_RELEASE}
cflags_relwithdebinfo ${CMAKE_C_FLAGS_RELWITHDEBINFO}
cflags_minsizerel ${CMAKE_C_FLAGS_MINSIZEREL}
ldflags ${CMAKE_EXE_LINKER_FLAGS}
openmp ${OpenMP_C_FLAGS}
sanitize ${GB_SANITIZE}
osx ${CMAKE_OSX_ARCHITECTURES} ${CMAKE_OSX_DEPLOYMENT_TARGET} ${CMAKE_OSX_SYSROOT}
")
file(GENERATE OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/toolhash-$<CONFIG>.cfg
     CONTENT "${_gb_cfg}")

## a cross build cannot run the gb_toolhash it compiles for the target,
## and cmake would then look for the bare name on PATH (#472). there a
## copy compiled for the build machine runs instead, with the compiler
## GB_BUILD_CC names: CC_FOR_BUILD of the environment, as conda-forge's
## cross builds set it, else cc. the program reads files and writes
## text, so its table is the one the target's own copy writes. with an
## emulator (CMAKE_CROSSCOMPILING_EMULATOR) cmake runs the target's
## copy through it, and a native build runs the target as before.
set(GB_TOOLHASH_RUN gb_toolhash)
set(_gb_toolhash_dep "")
if(CMAKE_CROSSCOMPILING AND NOT CMAKE_CROSSCOMPILING_EMULATOR)
    if(NOT "$ENV{CC_FOR_BUILD}" STREQUAL "")
        set(_gb_build_cc "$ENV{CC_FOR_BUILD}")
    else()
        set(_gb_build_cc cc)
    endif()
    set(GB_BUILD_CC "${_gb_build_cc}" CACHE STRING
        "the build machine's c compiler, for gb_toolhash in a cross build")
    if(CMAKE_HOST_APPLE)
        set(_gb_build_def -D_DARWIN_C_SOURCE)
    else()
        set(_gb_build_def -D_XOPEN_SOURCE=700)
    endif()
    set(GB_TOOLHASH_RUN ${CMAKE_CURRENT_BINARY_DIR}/build-machine/gb_toolhash)
    add_custom_command(OUTPUT ${GB_TOOLHASH_RUN}
        COMMAND ${CMAKE_COMMAND} -E make_directory ${CMAKE_CURRENT_BINARY_DIR}/build-machine
        COMMAND ${GB_BUILD_CC} -std=c99 -O2 -D_FILE_OFFSET_BITS=64 ${_gb_build_def}
                "-DGB_NAME=\"${GB_NAME}\"" -o ${GB_TOOLHASH_RUN}
                ${CMAKE_SOURCE_DIR}/src/toolhash/toolhash.c
        DEPENDS ${CMAKE_SOURCE_DIR}/src/toolhash/toolhash.c
        VERBATIM)
    set(_gb_toolhash_dep DEPENDS ${GB_TOOLHASH_RUN})
    message(STATUS "cross build: gb_toolhash is compiled for the build machine with ${GB_BUILD_CC} (-DGB_BUILD_CC= names another)")
endif()

set(_gb_toolhash_args "")
foreach(t IN LISTS GB_TOOL_NAMES)
    list(APPEND _gb_toolhash_args -t ${t})
endforeach()
add_custom_target(gb_tool_hashes
    COMMAND ${GB_TOOLHASH_RUN} -r ${CMAKE_SOURCE_DIR}
            -c ${CMAKE_CURRENT_BINARY_DIR}/toolhash-$<CONFIG>.cfg
            -o ${CMAKE_CURRENT_BINARY_DIR}/tool_hashes.c
            -s src/libgb -s src/cli -s third_party/pocketfft
            -s meta/project.toml -s CMakeLists.txt
            -d ${CMAKE_CURRENT_BINARY_DIR}/CMakeFiles/gb_launcher.dir/tool_hashes.c.o
            -d ${CMAKE_CURRENT_BINARY_DIR}/${GB_CLI_PREFIX}
            ${_gb_toolhash_args}
    ${_gb_toolhash_dep}
    BYPRODUCTS ${CMAKE_CURRENT_BINARY_DIR}/tool_hashes.c
    VERBATIM)
target_sources(gb_launcher PRIVATE ${CMAKE_CURRENT_BINARY_DIR}/tool_hashes.c)
add_dependencies(gb_launcher gb_tool_hashes)

## on macOS the linker writes each object's modification time into the
## debug map of a -g link, so an object compiled again from unchanged
## source gave a gb with other bytes, and every tool task of every flow
## ran again (#240). ZERO_AR_DATE=1 in the linker's environment writes
## zero there instead. the Makefile does the same; a change here
## belongs there too.
if(APPLE)
    set_target_properties(gb_launcher PROPERTIES C_LINKER_LAUNCHER
        "${CMAKE_COMMAND};-E;env;ZERO_AR_DATE=1")
endif()

## argv[0] dispatch: one binary, one symlink per tool, and the link of
## a tool since removed taken away (links.cmake).
add_custom_command(TARGET gb_launcher POST_BUILD
    COMMAND ${CMAKE_COMMAND}
            -D GB_LINK_DIR=$<TARGET_FILE_DIR:gb_launcher>
            -D GB_CLI_PREFIX=${GB_CLI_PREFIX}
            "-DGB_LINK_NAMES=${GB_TOOL_NAMES}"
            -P ${CMAKE_CURRENT_SOURCE_DIR}/links.cmake
    VERBATIM)

install(TARGETS gb_launcher RUNTIME DESTINATION bin)

## the same links at install time, each recorded in the manifest. the
## Makefile's install target does the same by hand; a change here
## belongs there too. the prefix is escaped so it is read when the
## install runs, not when cmake configures: `cmake --install build
## --prefix X` overrides it then, and an unescaped one put the links
## under the configure-time prefix while bin/ under X held gb alone
## (the 2026-09-26 review, d01).
install(CODE "set(GB_LINK_DIR \"\$ENV{DESTDIR}\${CMAKE_INSTALL_PREFIX}/bin\")
    set(GB_CLI_PREFIX    ${GB_CLI_PREFIX})
    set(GB_LINK_NAMES    \"${GB_TOOL_NAMES}\")
    set(GB_LINK_MANIFEST \"\${CMAKE_INSTALL_PREFIX}/bin\")")
install(SCRIPT ${CMAKE_CURRENT_SOURCE_DIR}/links.cmake)

if(GB_BUILD_TESTS)
    add_executable(test_cli tests/test_cli.c)
    target_link_libraries(test_cli PRIVATE gb_cli gb_flags)
    target_include_directories(test_cli PRIVATE
        ${CMAKE_SOURCE_DIR}/src/libgb/tests)
    add_test(NAME test_cli COMMAND test_cli)

    ## end to end over the built binaries, including argv[0] dispatch.
    add_test(NAME tools_smoke
             COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/tests/tools_smoke.sh
                     $<TARGET_FILE_DIR:gb_launcher>
                     ${GB_CLI_PREFIX}
                     ${CMAKE_BINARY_DIR}/scratch-tools
                     ${GB_NAME})

    ## this build installed into a temporary prefix with `cmake
    ## --install --prefix`: the modulefile names that prefix (issue
    ## 300), a stale link goes, and the manifest names every file and
    ## link placed (issue 267). needs a python 3; skipped without one.
    find_package(Python3 COMPONENTS Interpreter QUIET)
    if(Python3_Interpreter_FOUND)
        add_test(NAME install_prefix
                 COMMAND ${Python3_EXECUTABLE} -B
                         ${CMAKE_SOURCE_DIR}/tests/install/test_install.py
                         --cmake ${CMAKE_BINARY_DIR} --cmake-bin ${CMAKE_COMMAND}
                         --no-make)
    endif()
endif()
