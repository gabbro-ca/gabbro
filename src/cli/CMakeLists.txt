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
