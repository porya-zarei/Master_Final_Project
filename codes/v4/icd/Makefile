CC ?= gcc
V3_EMB = ../../v3/embedded

CFLAGS_BASE = -std=c99 -Wall -Wextra -Werror -I. -I$(V3_EMB) -I../targets/rpi5
CFLAGS_OPT  = $(CFLAGS_BASE) -O2
CFLAGS_SAN  = $(CFLAGS_BASE) -O1 -g -fsanitize=address,undefined

CORE_SRCS = $(V3_EMB)/ccr_math.c $(V3_EMB)/ccr_controller.c ccr_cobs.c ccr_crc_v4.c

.PHONY: all test test_san clean

all: ccr_v4_sil_server test_icd_v4

ccr_v4_sil_server: $(CORE_SRCS) ccr_v4_sil_server.c ccr_icd_v4.h
	$(CC) $(CFLAGS_OPT) $(CORE_SRCS) ccr_v4_sil_server.c -lm -o ccr_v4_sil_server

test_icd_v4: $(V3_EMB)/ccr_math.c $(V3_EMB)/ccr_controller.c ccr_controller_v4.c ccr_controller_v4_f64.c ccr_cobs.c ccr_crc_v4.c test_icd_v4.c ccr_icd_v4.h ccr_controller_v4.h ccr_controller_v4_f64.h ../targets/rpi5/ccr_weights_f64.h
	$(CC) $(CFLAGS_OPT) $(V3_EMB)/ccr_math.c $(V3_EMB)/ccr_controller.c ccr_controller_v4.c ccr_controller_v4_f64.c ccr_cobs.c ccr_crc_v4.c test_icd_v4.c -lm -o test_icd_v4

test_icd_v4_san: $(V3_EMB)/ccr_math.c $(V3_EMB)/ccr_controller.c ccr_controller_v4.c ccr_controller_v4_f64.c ccr_cobs.c ccr_crc_v4.c test_icd_v4.c ccr_icd_v4.h ccr_controller_v4.h ccr_controller_v4_f64.h ../targets/rpi5/ccr_weights_f64.h
	$(CC) $(CFLAGS_SAN) $(V3_EMB)/ccr_math.c $(V3_EMB)/ccr_controller.c ccr_controller_v4.c ccr_controller_v4_f64.c ccr_cobs.c ccr_crc_v4.c test_icd_v4.c -lm -o test_icd_v4_san

test: all
	./test_icd_v4

test_san: test_icd_v4_san
	./test_icd_v4_san

clean:
	rm -f ccr_v4_sil_server test_icd_v4 test_icd_v4_san
