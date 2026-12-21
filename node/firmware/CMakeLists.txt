cmake_minimum_required(VERSION 3.22)

#
# This file is generated only once,
# and is not re-generated if converter is called multiple times.
#
# User is free to modify the file as much as necessary
#

# Setup compiler settings
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)


# Define the build type
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE "Debug")
endif()

# Set the project name
set(CMAKE_PROJECT_NAME firmware)

# Enable compile command to ease indexing with e.g. clangd
set(CMAKE_EXPORT_COMPILE_COMMANDS TRUE)

# Core project settings
project(${CMAKE_PROJECT_NAME})
message("Build type: " ${CMAKE_BUILD_TYPE})

# Enable CMake support for ASM and C languages
enable_language(C ASM)

# Create an executable object type
# add_executable(${CMAKE_PROJECT_NAME})
add_library(${CMAKE_PROJECT_NAME} OBJECT)

# Add STM32CubeMX generated sources
add_subdirectory(cmake/stm32cubemx)

# Link directories setup
target_link_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined library search paths
)

# Add sources to executable
target_sources(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user sources here
)

# Add include paths
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined include paths
)

# Add project symbols (macros)
target_compile_definitions(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined symbols
)

# Remove wrong libob.a library dependency when using cpp files
list(REMOVE_ITEM CMAKE_C_IMPLICIT_LINK_LIBRARIES ob)

# Add linked libraries
target_link_libraries(${CMAKE_PROJECT_NAME}
    stm32cubemx
)

# Add user defined libraries
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined include paths
    ${CMAKE_CURRENT_SOURCE_DIR}/apps
)

# ---------------------------------------------------------------------------
# Biblioteka radia RFM95
# ---------------------------------------------------------------------------
set(RFM95_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../lib/rfm95/Radio)
file(GLOB RFM95_SRC ${RFM95_DIR}/*.c ${RFM95_DIR}/sx1276/*.c)

add_library(rfm95 OBJECT ${RFM95_SRC})
target_include_directories(rfm95 PUBLIC ${RFM95_DIR} ${RFM95_DIR}/sx1276)
target_link_libraries(rfm95 PUBLIC stm32cubemx)

# ---------------------------------------------------------------------------
# Sterowniki HAL: AES, HASH, RNG (dodane tutaj, bo cmake/stm32cubemx/ jest generowany).
# Po regeneracji w CubeMX trzeba ponownie włączyć HAL_CRYP/HASH/RNG_MODULE_ENABLED
# w Core/Inc/stm32u5xx_hal_conf.h oraz USE_COM_LOG i USE_BSP_COM_FEATURE
# w stm32u5xx_nucleo_conf.h.
# ---------------------------------------------------------------------------
set(HAL_SRC ${CMAKE_CURRENT_SOURCE_DIR}/Drivers/STM32U5xx_HAL_Driver/Src)
target_sources(STM32_Drivers PRIVATE
    ${HAL_SRC}/stm32u5xx_hal_cryp.c
    ${HAL_SRC}/stm32u5xx_hal_cryp_ex.c
    ${HAL_SRC}/stm32u5xx_hal_hash.c
    ${HAL_SRC}/stm32u5xx_hal_hash_ex.c
    ${HAL_SRC}/stm32u5xx_hal_rng.c
    ${HAL_SRC}/stm32u5xx_hal_rng_ex.c
)

# ---------------------------------------------------------------------------
# Moduły Roller Guard (modules/) i wspólne nagłówki (common/)
# ---------------------------------------------------------------------------
set(RG_COMMON_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../common)
add_library(rg_core OBJECT
    modules/console.c
    modules/rg_crypto.c
    modules/rg_proto.c
    modules/rg_selftest.c
)
target_include_directories(rg_core PUBLIC modules ${RG_COMMON_DIR})
target_link_libraries(rg_core PUBLIC stm32cubemx)
target_compile_options(rg_core PRIVATE -Wall -Wextra)

# ---------------------------------------------------------------------------
# add_app(<nazwa> [moduły...]): program <nazwa>.elf z apps/<nazwa>.c i podanych modułów
# ---------------------------------------------------------------------------
function(add_app name)
    add_executable(${name} apps/${name}.c ${ARGN})
    target_include_directories(${name} PRIVATE apps modules ${RG_COMMON_DIR})
    target_link_libraries(${name} PRIVATE
        ${CMAKE_PROJECT_NAME}          # main.c, startup, przerwania (OBJECT)
        STM32_Drivers                  # HAL (OBJECT)
        stm32cubemx                    # include + #define
        ${TOOLCHAIN_LINK_LIBRARIES}    # biblioteki z ustawień kompilatora
    )
    target_link_options(${name} PRIVATE -Wl,-Map=${name}.map)
endfunction()

add_app(lab_blink)
add_app(lab_radio_tx)
target_link_libraries(lab_radio_tx PRIVATE rfm95)
add_app(lab_hello)
target_link_libraries(lab_hello PRIVATE rfm95)
target_compile_options(lab_hello PRIVATE -Wall -Wextra)
add_app(lab_meas modules/console.c modules/sensor.c)
target_link_libraries(lab_meas PRIVATE rfm95)
target_compile_options(lab_meas PRIVATE -Wall -Wextra)
# -DJAM_CHANNEL=k: stały kanał zakłócacza w lab_meas
if(DEFINED JAM_CHANNEL)
    target_compile_definitions(lab_meas PRIVATE JAM_CHANNEL=${JAM_CHANNEL})
endif()
add_app(lab_selftest)
target_link_libraries(lab_selftest PRIVATE rg_core)

# ---------------------------------------------------------------------------
# roller_node: czujnik. Adres i klucze z secrets/nodes/node_<RG_NODE>.h (tools/provision_node.py).
#   cmake --preset Debug -DRG_NODE=0001
# ---------------------------------------------------------------------------
set(RG_NODE "0001" CACHE STRING "Adres węzła (4 znaki hex), dla którego budujemy roller_node")
set(RG_NODE_CONFIG_FILE ${CMAKE_CURRENT_SOURCE_DIR}/../../secrets/nodes/node_${RG_NODE}.h)
if(EXISTS ${RG_NODE_CONFIG_FILE})
    add_library(rg_node OBJECT
        modules/rg_radio.c
        modules/sensor.c
        modules/ui.c
    )
    target_include_directories(rg_node PUBLIC modules ${RG_COMMON_DIR})
    target_link_libraries(rg_node PUBLIC stm32cubemx rfm95)
    target_compile_options(rg_node PRIVATE -Wall -Wextra)

    add_app(roller_node)
    target_link_libraries(roller_node PRIVATE rg_core rg_node rfm95)
    target_compile_definitions(roller_node PRIVATE RG_NODE_CONFIG="${RG_NODE_CONFIG_FILE}")
    target_compile_options(roller_node PRIVATE -Wall -Wextra)
else()
    message(WARNING "Brak ${RG_NODE_CONFIG_FILE}: roller_node nie będzie budowany. "
                    "Uruchom: uv run tools/provision_node.py --addr ${RG_NODE}")
endif()
