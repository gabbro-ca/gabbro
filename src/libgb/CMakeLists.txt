## the c99 core.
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

## the c99 core. no external dependencies by design: the whole reason
## this project exists is that a dependency graph, not a format, forced
## a licence. see docs/design/dependency-policy.md. the one piece of
## outside code, the fft, is vendored source (third_party/pocketfft,
## bsd-3), not a library to install.

## the static library is what the tools, the tests, and the benchmark
## link, internal symbols and all; the shared one below is what a
## program outside the tree links, and it exports the public api only.
add_library(${GB_LIB} STATIC
    dict.c
    error.c
    file.c
    fmt.c
    hdr.c)

add_library(${GB_LIB}::${GB_LIB} ALIAS ${GB_LIB})

target_include_directories(${GB_LIB}
    PUBLIC  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
            $<INSTALL_INTERFACE:include>
    PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})

target_link_libraries(${GB_LIB} PRIVATE gb_flags)

## the vendored fft, kept byte for byte (its MANIFEST.toml carries the
## hashes; scripts/check_third_party.py holds them), compiled with the
## project's flags minus -Wconversion, the one warning upstream does
## not clear, and archived into the library. the Makefile does the
## same; a change here belongs there too.
set(GB_FFT_SRC ${CMAKE_SOURCE_DIR}/third_party/pocketfft/pocketfft.c)
target_sources(${GB_LIB} PRIVATE ${GB_FFT_SRC})
set_source_files_properties(${GB_FFT_SRC} PROPERTIES
    COMPILE_OPTIONS -Wno-conversion)
target_include_directories(${GB_LIB} PRIVATE ${CMAKE_SOURCE_DIR}/third_party)

set_target_properties(${GB_LIB} PROPERTIES POSITION_INDEPENDENT_CODE ON)

## the fft's ten entry points carry the c prefix inside libgb, renamed
## by the preprocessor wherever pocketfft.h is read, so the vendored
## files stay byte for byte and a program that links libgb beside a
## pocketfft of its own meets no clash (docs/versioning.md sect. 2.3).
## the Makefile carries the same list.
set(GB_FFT_NAMES make_cfft_plan destroy_cfft_plan cfft_backward cfft_forward
                 cfft_length make_rfft_plan destroy_rfft_plan rfft_backward
                 rfft_forward rfft_length)
foreach(s IN LISTS GB_FFT_NAMES)
    target_compile_definitions(gb_flags INTERFACE ${s}=gb_fft_${s})
endforeach()

find_library(GB_LIBM m)
if(GB_LIBM)
    target_link_libraries(${GB_LIB} PRIVATE ${GB_LIBM})
endif()

install(DIRECTORY include/ DESTINATION include)

## the shared library: the same sources, its soname carrying the major
## (docs/versioning.md sect. 1), and its exports exactly the names of
## libgb.sym, the public api of include/gb/ that scripts/check_abi.py
## holds the headers and both libraries to. the list is written out
## for the linker at configure time, as a version script for gnu ld
## and lld and as an exported-symbols list for apple's ld.
option(GB_SHARED "also build the shared library" ON)
if(GB_SHARED)
    get_target_property(GB_LIB_SOURCES ${GB_LIB} SOURCES)
    add_library(${GB_LIB}_shared SHARED ${GB_LIB_SOURCES})
    target_include_directories(${GB_LIB}_shared
        PUBLIC  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                $<INSTALL_INTERFACE:include>
        PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}
                ${CMAKE_SOURCE_DIR}/third_party)
    target_link_libraries(${GB_LIB}_shared PRIVATE gb_flags)
    if(GB_LIBM)
        target_link_libraries(${GB_LIB}_shared PRIVATE ${GB_LIBM})
    endif()
    set_target_properties(${GB_LIB}_shared PROPERTIES
        OUTPUT_NAME ${GB_LIB}
        VERSION     ${PROJECT_VERSION}
        SOVERSION   ${PROJECT_VERSION_MAJOR})

    set(GB_SYM_LIST ${CMAKE_CURRENT_SOURCE_DIR}/libgb.sym)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${GB_SYM_LIST})
    file(STRINGS ${GB_SYM_LIST} GB_SYMS REGEX "^[A-Za-z_]")
    if(APPLE)
        list(TRANSFORM GB_SYMS PREPEND "_")
        list(JOIN GB_SYMS "\n" GB_SYM_TEXT)
        set(GB_SYM_FILE ${CMAKE_CURRENT_BINARY_DIR}/libgb.exported)
        file(WRITE ${GB_SYM_FILE} "${GB_SYM_TEXT}\n")
        target_link_options(${GB_LIB}_shared PRIVATE
            LINKER:-exported_symbols_list,${GB_SYM_FILE})
    else()
        list(JOIN GB_SYMS ";\n    " GB_SYM_TEXT)
        set(GB_SYM_FILE ${CMAKE_CURRENT_BINARY_DIR}/libgb.map)
        file(WRITE ${GB_SYM_FILE}
             "{\n  global:\n    ${GB_SYM_TEXT};\n  local:\n    *;\n};\n")
        target_link_options(${GB_LIB}_shared PRIVATE
            LINKER:--version-script=${GB_SYM_FILE})
    endif()
    set_property(TARGET ${GB_LIB}_shared APPEND PROPERTY LINK_DEPENDS ${GB_SYM_FILE})

    install(TARGETS ${GB_LIB}_shared EXPORT ${GB_LIB}-targets)
endif()

## the archive is installed when asked (GB_INSTALL_STATIC=ON), or when
## it is the only library built (GB_SHARED=OFF): a program outside the
## tree links the shared library otherwise, and a packager such as
## conda-forge ships no static one (issue #472). the build makes the
## archive either way; the tools, the tests and the benchmark link it.
option(GB_INSTALL_STATIC "install the static library as well" OFF)
if(GB_INSTALL_STATIC OR NOT GB_SHARED)
    install(TARGETS ${GB_LIB} EXPORT ${GB_LIB}-targets)
endif()
