CC      := gcc
CSTD    := -std=c99
WFLAGS  := -Wall -Wextra -Werror
OPT     := -O2 -fstack-usage
SAN     := -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer
LIBS    := -lm

SRCS    := ccr_math.c ccr_controller.c
OBJS    := $(SRCS:.c=.o)

.PHONY: all test test_san metrics clean

all: test_golden ccr_sil_server

%.o: %.c ccr_icd.h ccr_math.h ccr_controller.h ccr_weights_seed90001.h
	$(CC) $(CSTD) $(OPT) $(WFLAGS) -c $< -o $@

test_golden: test_golden.c $(OBJS)
	$(CC) $(CSTD) $(OPT) $(WFLAGS) $^ -o $@ $(LIBS)

ccr_sil_server: ccr_sil_server.c $(OBJS)
	$(CC) $(CSTD) $(OPT) $(WFLAGS) $^ -o $@ $(LIBS)

test_golden_san: test_golden.c $(SRCS)
	$(CC) $(CSTD) $(SAN) $(WFLAGS) $^ -o $@ $(LIBS)

test: test_golden
	./test_golden

test_san: test_golden_san
	./test_golden_san --san

metrics: $(OBJS) test_golden
	size $(OBJS) test_golden
	cat *.su

clean:
	rm -f $(OBJS) test_golden test_golden_san ccr_sil_server *.su
