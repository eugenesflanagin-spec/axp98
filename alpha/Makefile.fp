# Floating point part of the Alpha engine. Works alone (make -C alpha -f Makefile.fp check-fp) or included.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
FP_OUT    ?= ../build/alpha-fp
FP_CFLAGS ?= -std=c11 -O2 -g -Wall -Wextra
FP_MPFR   ?= $(shell printf '\043include <mpfr.h>\nint main(void){return !mpfr_get_version();}\n' | $(CC) -x c - -o /dev/null -lmpfr -lgmp 2>/dev/null && echo yes)
FP_TESTDEF = $(if $(filter yes,$(FP_MPFR)),-DHAVE_MPFR)
FP_TESTLIB = $(if $(filter yes,$(FP_MPFR)),-lmpfr -lgmp) -lm

$(FP_OUT)/test_fp: src/fp.c tests/test_fp.c include/axp.h
	@mkdir -p $(FP_OUT)
	$(CC) $(FP_CFLAGS) -Iinclude -c src/fp.c -o $(FP_OUT)/fp.o
	$(CC) $(FP_CFLAGS) -frounding-math $(FP_TESTDEF) -Iinclude -c tests/test_fp.c -o $(FP_OUT)/test_fp.o
	$(CC) $(FP_CFLAGS) $(FP_OUT)/fp.o $(FP_OUT)/test_fp.o $(FP_TESTLIB) -o $@

.PHONY: check-fp
check-fp: $(FP_OUT)/test_fp
	$(FP_OUT)/test_fp
