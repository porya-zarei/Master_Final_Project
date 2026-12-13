cmake_minimum_required(VERSION 3.20)
project(ccr_v4_t1 C ASM)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

find_package(Python3 COMPONENTS Interpreter REQUIRED)

set(V4_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../..")
set(V3_EMB  "${V4_ROOT}/../v3/embedded")
set(V4_ICD  "${V4_ROOT}/icd")
set(TP_DIR  "${CMAKE_CURRENT_SOURCE_DIR}/third_party")

set(CMSIS_CORE_INC "${TP_DIR}/cmsis_core/Include")
set(CMSIS_DEV_DIR  "${TP_DIR}/cmsis-device-h5")
set(HAL_DIR        "${TP_DIR}/stm32h5xx-hal-driver")

set(MCU_FLAGS
    -mcpu=cortex-m33
    -mthumb
    -mfpu=fpv5-sp-d16
    -mfloat-abi=hard
    -O2
    -ffunction-sections
    -fdata-sections
    -fsingle-precision-constant
)

set(STRICT_C_FLAGS
    ${MCU_FLAGS}
    -Wall
    -Wextra
    -Werror
    -Wdouble-promotion
    -Wfloat-conversion
)

set(HAL_C_FLAGS
    ${MCU_FLAGS}
    -Wall
    -Wextra
    -Wno-unused-parameter
)

set(COMMON_DEFS
    STM32H563xx
    USE_HAL_DRIVER
    CCR_USE_V4_WEIGHTS_HEADER
    CCR_V4_PROF_NOW=t1_dwt_now
)

set(HAL_SRCS
    ${CMSIS_DEV_DIR}/Source/Templates/system_stm32h5xx.c
    ${HAL_DIR}/Src/stm32h5xx_hal.c
    ${HAL_DIR}/Src/stm32h5xx_hal_cortex.c
    ${HAL_DIR}/Src/stm32h5xx_hal_dma.c
    ${HAL_DIR}/Src/stm32h5xx_hal_dma_ex.c
    ${HAL_DIR}/Src/stm32h5xx_hal_exti.c
    ${HAL_DIR}/Src/stm32h5xx_hal_flash.c
    ${HAL_DIR}/Src/stm32h5xx_hal_flash_ex.c
    ${HAL_DIR}/Src/stm32h5xx_hal_gpio.c
    ${HAL_DIR}/Src/stm32h5xx_hal_icache.c
    ${HAL_DIR}/Src/stm32h5xx_hal_iwdg.c
    ${HAL_DIR}/Src/stm32h5xx_hal_pwr.c
    ${HAL_DIR}/Src/stm32h5xx_hal_pwr_ex.c
    ${HAL_DIR}/Src/stm32h5xx_hal_rcc.c
    ${HAL_DIR}/Src/stm32h5xx_hal_rcc_ex.c
    ${HAL_DIR}/Src/stm32h5xx_hal_tim.c
    ${HAL_DIR}/Src/stm32h5xx_hal_tim_ex.c
    ${HAL_DIR}/Src/stm32h5xx_hal_uart.c
    ${HAL_DIR}/Src/stm32h5xx_hal_uart_ex.c
)

set(APP_SRCS
    Core/Src/startup_stm32h563xx_v4.s
    Core/Src/stm32h5xx_it.c
    Core/Src/main.c
    ${V3_EMB}/ccr_math.c
    ${V4_ICD}/ccr_controller_v4.c
    ${V4_ICD}/ccr_cobs.c
    ${V4_ICD}/ccr_crc_v4.c
)

add_library(stm32h5_hal STATIC ${HAL_SRCS})
target_compile_definitions(stm32h5_hal PRIVATE STM32H563xx USE_HAL_DRIVER)
target_compile_options(stm32h5_hal PRIVATE ${HAL_C_FLAGS})
# Workaround GCC 12.3.1 -O2 jump-threading ICE in HAL_DMAEx_List_InsertNode_Head
set_source_files_properties(${HAL_DIR}/Src/stm32h5xx_hal_dma_ex.c PROPERTIES COMPILE_OPTIONS "-Os")
target_include_directories(stm32h5_hal PUBLIC
    Core/Inc
    ${CMSIS_CORE_INC}
    ${CMSIS_DEV_DIR}/Include
    ${HAL_DIR}/Inc
)

add_executable(ccr_v4_t1.elf ${APP_SRCS})
target_compile_definitions(ccr_v4_t1.elf PRIVATE ${COMMON_DEFS})
target_compile_options(ccr_v4_t1.elf PRIVATE
    $<$<COMPILE_LANGUAGE:C>:${STRICT_C_FLAGS}>
    $<$<COMPILE_LANGUAGE:ASM>:${MCU_FLAGS} -x assembler-with-cpp>
)
target_include_directories(ccr_v4_t1.elf PRIVATE
    Core/Inc
    ${CMSIS_CORE_INC}
    ${CMSIS_DEV_DIR}/Include
    ${HAL_DIR}/Inc
    ${V3_EMB}
    ${V4_ICD}
)
target_link_libraries(ccr_v4_t1.elf PRIVATE stm32h5_hal m)
target_link_options(ccr_v4_t1.elf PRIVATE
    ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/STM32H563ZITX_FLASH.ld
    --specs=nano.specs
    --specs=nosys.specs
    -Wl,--gc-sections
    -Wl,-Map=${CMAKE_BINARY_DIR}/ccr_v4_t1.map
)
set_target_properties(ccr_v4_t1.elf PROPERTIES LINK_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/STM32H563ZITX_FLASH.ld)

add_custom_command(TARGET ccr_v4_t1.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:ccr_v4_t1.elf> ${CMAKE_BINARY_DIR}/ccr_v4_t1.bin
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE:ccr_v4_t1.elf> ${CMAKE_BINARY_DIR}/ccr_v4_t1.hex
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/scripts/check_elf_gates.py
        --elf $<TARGET_FILE:ccr_v4_t1.elf>
        --bin ${CMAKE_BINARY_DIR}/ccr_v4_t1.bin
        --nm ${CMAKE_NM}
        --objdump ${CMAKE_OBJDUMP}
        --size ${CMAKE_SIZE}
        --out ${CMAKE_BINARY_DIR}/elf_gates_report.json
    COMMENT "Generating bin/hex and running zero-soft-double + zero-heap ELF gates"
    VERBATIM
)
