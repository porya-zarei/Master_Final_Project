CC ?= gcc
V3_EMB ?= ../../../v3/embedded
V4_ICD ?= ../../icd
T1_INC ?= ../stm32h563/Core/Inc

UNAME_M := $(shell uname -m)
ifeq ($(UNAME_M),aarch64)
ARCH_FLAGS := -mcpu=cortex-a76
else
ARCH_FLAGS :=
endif

CFLAGS := -std=c99 -D_GNU_SOURCE -O2 $(ARCH_FLAGS) -Wall -Wextra -Werror \
          -I. -I$(V4_ICD) -I$(V3_EMB) -I$(T1_INC)

.PHONY: all clean

all: ccr_t2_f32 ccr_t2_f64 test_t2_f64_parity

ccr_t2_f32: ccr_t2_server.c $(V4_ICD)/ccr_controller_v4.c $(V3_EMB)/ccr_math.c $(V4_ICD)/ccr_crc_v4.c \
            $(V4_ICD)/ccr_controller_v4.h $(V4_ICD)/ccr_icd_v4.h $(T1_INC)/ccr_weights_f32.h
	$(CC) $(CFLAGS) -DCCR_T2_F64=0 -DCCR_USE_V4_WEIGHTS_HEADER -DCCR_V4_PROF_NOW=t2_mono_ns \
	      ccr_t2_server.c $(V4_ICD)/ccr_controller_v4.c $(V3_EMB)/ccr_math.c $(V4_ICD)/ccr_crc_v4.c \
	      -lm -o ccr_t2_f32

ccr_t2_f64: ccr_t2_server.c $(V4_ICD)/ccr_controller_v4_f64.c $(V4_ICD)/ccr_crc_v4.c \
            $(V4_ICD)/ccr_controller_v4_f64.h $(V4_ICD)/ccr_icd_v4.h ccr_weights_f64.h
	$(CC) $(CFLAGS) -DCCR_T2_F64=1 -DCCR_V4_PROF_NOW=t2_mono_ns \
	      ccr_t2_server.c $(V4_ICD)/ccr_controller_v4_f64.c $(V4_ICD)/ccr_crc_v4.c \
	      -lm -o ccr_t2_f64

test_t2_f64_parity: test_t2_f64_parity.c $(V4_ICD)/ccr_controller_v4_f64.c \
                    $(V4_ICD)/ccr_controller_v4_f64.h ccr_weights_f64.h
	$(CC) $(CFLAGS) test_t2_f64_parity.c $(V4_ICD)/ccr_controller_v4_f64.c -lm -o test_t2_f64_parity

clean:
	rm -f ccr_t2_f32 ccr_t2_f64 test_t2_f64_parity
