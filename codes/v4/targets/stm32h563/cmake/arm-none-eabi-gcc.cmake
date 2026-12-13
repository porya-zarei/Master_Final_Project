set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(ARM_TOOLCHAIN_BIN "C:/Users/ASUS/.platformio/packages/toolchain-gccarmnoneeabi/bin")

set(CMAKE_C_COMPILER   "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-gcc.exe")
set(CMAKE_CXX_COMPILER "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-g++.exe")
set(CMAKE_ASM_COMPILER "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-gcc.exe")
set(CMAKE_OBJCOPY      "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-objcopy.exe")
set(CMAKE_OBJDUMP      "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-objdump.exe")
set(CMAKE_SIZE         "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-size.exe")
set(CMAKE_NM           "${ARM_TOOLCHAIN_BIN}/arm-none-eabi-nm.exe")

set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
