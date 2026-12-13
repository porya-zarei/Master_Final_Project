CC ?= gcc
V3_EMB = ../../v3/embedded

CFLAGS_BASE = -std=c99 -Wall -Wextra -Werror -I. -I$(V3_EMB)
CFLAGS_OPT  = $(CFLAGS_BASE) -O2
CFLAGS_SAN  = $(CFLAGS_BASE) -O1 -g -fsanitize=address,undefined

CORE_SRCS = $(V3_EMB)/ccr_math.c $(V3_EMB)/ccr_controller.c ccr_cobs.c ccr_crc_v4.c

.PHONY: all test test_san clean

all: ccr_v4_sil_server test_icd_v4

ccr_v4_sil_server: $(CORE_SRCS) ccr_v4_sil_server.c ccr_icd_v4.h
	$(CC) $(CFLAGS_OPT) $(CORE_SRCS) ccr_v4_sil_server.c -lm -o ccr_v4_sil_server

test_icd_v4: ccr_cobs.c ccr_crc_v4.c test_icd_v4.c ccr_icd_v4.h
	$(CC) $(CFLAGS_OPT) ccr_cobs.c ccr_crc_v4.c test_icd_v4.c -o test_icd_v4

test_icd_v4_san: ccr_cobs.c ccr_crc_v4.c test_icd_v4.c ccr_icd_v4.h
	$(CC) $(CFLAGS_SAN) ccr_cobs.c ccr_crc_v4.c test_icd_v4.c -o test_icd_v4_san

test: all
	./test_icd_v4

test_san: test_icd_v4_san
	./test_icd_v4_san

clean:
	rm -f ccr_v4_sil_server test_icd_v4 test_icd_v4_san
