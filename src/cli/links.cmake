## the tool links of one directory, made and pruned.
##
## Written by Aaron Girard, Center for Wave Phenomena,
## Colorado School of Mines, December 2026.
##
## Copyright 2026 The gabbro authors
##
## SPDX-License-Identifier: Apache-2.0
## SPDX-FileCopyrightText: 2026 The gabbro authors
## Provenance: original work.

## the tool links of one directory: a link to the launcher for each
## name of GB_LINK_NAMES, and each link to the launcher that names no
## tool of that list taken away (a tool removed or renamed since it was
## made, issue 310). a link that points anywhere else is another
## tree's and is left alone, as is every file that is not a link.
##
## run after the build as `cmake -D GB_LINK_DIR=... -D GB_CLI_PREFIX=...
## -D GB_LINK_NAMES=... -P links.cmake`, and included by the install
## with GB_LINK_MANIFEST set to the directory as the manifest names it
## (DESTDIR left out, as cmake leaves it out of its own lines), which
## records each link in install_manifest.txt, so the manifest names
## everything the install placed (issue 267).

foreach(t IN LISTS GB_LINK_NAMES)
    file(CREATE_LINK ${GB_CLI_PREFIX} "${GB_LINK_DIR}/${GB_CLI_PREFIX}${t}" SYMBOLIC)
    if(GB_LINK_MANIFEST)
        list(APPEND CMAKE_INSTALL_MANIFEST_FILES "${GB_LINK_MANIFEST}/${GB_CLI_PREFIX}${t}")
    endif()
endforeach()

string(LENGTH ${GB_CLI_PREFIX} gb_skip)
file(GLOB gb_found "${GB_LINK_DIR}/${GB_CLI_PREFIX}?*")
foreach(l IN LISTS gb_found)
    if(NOT IS_SYMLINK "${l}")
        continue()
    endif()
    file(READ_SYMLINK "${l}" gb_to)
    get_filename_component(gb_name "${l}" NAME)
    string(SUBSTRING ${gb_name} ${gb_skip} -1 gb_name)
    list(FIND GB_LINK_NAMES "${gb_name}" gb_at)
    if(gb_to STREQUAL GB_CLI_PREFIX AND gb_at EQUAL -1)
        file(REMOVE "${l}")
        message(STATUS "Removed the stale link: ${l}")
    endif()
endforeach()
