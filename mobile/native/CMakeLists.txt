cmake_minimum_required(VERSION 3.20)
project(bb10_volte_mobile LANGUAGES CXX)

set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/arm/o.le-v7-g")
set(BB10_MOBILE_VERSION "0.2.7.0" CACHE STRING "Mobile release version")
set(BB10_PUBLIC_KEY_ID "unconfigured" CACHE STRING "Product signing key identifier")
option(BB10_ALLOW_INCOMPLETE_BUNDLE "Compile UI only; runtime remains disabled" OFF)
set(BB10_ENTRY_SHA256 "")
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/assets/runtime/entry.py")
    file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/assets/runtime/entry.py" BB10_ENTRY_SHA256)
elseif(NOT BB10_ALLOW_INCOMPLETE_BUNDLE)
    message(FATAL_ERROR "Missing verified runtime bundle. Run tools/build_mobile.py; UI-only compile requires BB10_ALLOW_INCOMPLETE_BUNDLE=ON.")
endif()
configure_file(src/bundle_identity.h.in "${CMAKE_CURRENT_BINARY_DIR}/generated/bundle_identity.h" @ONLY)

include(BB10Qt4)
if(NOT EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/build/pairing_payload.h")
    if(NOT BB10_ALLOW_INCOMPLETE_BUNDLE)
        message(FATAL_ERROR "Missing compiled pairing helper. Run tools/build_mobile.py.")
    endif()
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/generated/pairing_payload.h" "#pragma once\nstatic const char BB10_PAIRING_PAYLOAD_B64[] = \"\";\n")
endif()
qt4_wrap_cpp(MOC_SOURCES src/mobilecontroller.h src/supportcontroller.h src/pairingcontroller.h src/i18n.h)
add_executable(bb10volte src/main.cpp src/mobilecontroller.cpp src/supportcontroller.cpp src/pairingcontroller.cpp src/i18n.cpp ${MOC_SOURCES})
target_include_directories(bb10volte PRIVATE src "${CMAKE_CURRENT_SOURCE_DIR}/build" "${CMAKE_CURRENT_BINARY_DIR}/generated")
target_link_libraries(bb10volte PRIVATE
    bbcascades bbdata bbsystem bbcascadespickers
    QtDeclarative QtScript QtSvg QtSql sqlite3 z QtXmlPatterns
    QtGui QtNetwork socket QtCore crypto)
