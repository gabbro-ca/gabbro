## unit tests link against the library's private sources as well as its
##
## Written by Aaron Girard, Center for Wave Phenomena,
## Colorado School of Mines, August 2026.
## Updated September 2026.
##
## Copyright 2026 The gabbro authors
##
## Licensed under the Apache License, Version 2.0 (the "License");
## you may not use this file except in compliance with the License.
## You may obtain a copy of the License at
##
##     http://www.apache.org/licenses/LICENSE-2.0
##
## Unless required by applicable law or agreed to in writing, software
## distributed under the License is distributed on an "AS IS" BASIS,
## WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
## See the License for the specific language governing permissions and
## limitations under the License.
##
## SPDX-License-Identifier: Apache-2.0
## SPDX-FileCopyrightText: 2026 The gabbro authors
## Provenance: original work.

## unit tests link against the library's private sources as well as its
## public header, so they can reach the dict, the formatter, and the
## header tokenizer directly.

set(GB_SCRATCH ${CMAKE_CURRENT_BINARY_DIR}/scratch)
file(MAKE_DIRECTORY ${GB_SCRATCH})

function(gb_add_test name)
    add_executable(${name} ${name}.c)
    target_link_libraries(${name} PRIVATE ${GB_LIB} gb_flags)
    target_include_directories(${name} PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}
        ${CMAKE_CURRENT_SOURCE_DIR}/..
        ${CMAKE_SOURCE_DIR}/third_party)
    add_test(NAME ${name} COMMAND ${name} ${ARGN})
endfunction()

gb_add_test(test_dict)
gb_add_test(test_fmt)
gb_add_test(test_hdr)
gb_add_test(test_file ${GB_SCRATCH})
gb_add_test(test_pocketfft)

## the corpus is real user data: never committed, never in ci. point
## GB_CORPUS_DIR at a directory of .rsf files to exercise it. the test
## reports itself as skipped when the directory is absent.
set(GB_CORPUS_DIR "" CACHE PATH "directory of real .rsf files to round-trip")

add_executable(corpus_roundtrip corpus_roundtrip.c)
target_link_libraries(corpus_roundtrip PRIVATE ${GB_LIB} gb_flags)

if(GB_CORPUS_DIR)
    file(MAKE_DIRECTORY ${GB_SCRATCH}/corpus)
    add_test(NAME corpus_roundtrip
             COMMAND corpus_roundtrip ${GB_CORPUS_DIR} ${GB_SCRATCH}/corpus)
    set_tests_properties(corpus_roundtrip PROPERTIES SKIP_RETURN_CODE 77)
endif()