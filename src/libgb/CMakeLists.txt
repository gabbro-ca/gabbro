## the c99 core.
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