## SPDX-License-Identifier: Apache-2.0
## SPDX-FileCopyrightText: 2026 The gabbro authors

## the c99 core. no external dependencies by design: the whole reason
## this project exists is that a dependency graph, not a format, forced
## a licence. see docs/design/dependency-policy.md.

add_library(${GB_LIB}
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

set_target_properties(${GB_LIB} PROPERTIES
    POSITION_INDEPENDENT_CODE ON
    VERSION   ${PROJECT_VERSION}
    SOVERSION ${PROJECT_VERSION_MAJOR})

find_library(GB_LIBM m)
if(GB_LIBM)
    target_link_libraries(${GB_LIB} PRIVATE ${GB_LIBM})
endif()

install(TARGETS   ${GB_LIB} EXPORT ${GB_LIB}-targets)
install(DIRECTORY include/ DESTINATION include)