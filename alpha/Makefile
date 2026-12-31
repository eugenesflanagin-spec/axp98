# axp98 - Alpha engine, loader and test tool
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
# Targets: all, test, clean. CC=clang builds with clang; SANITIZE=1 adds the address and undefined behaviour checks.
# Everything goes to ../build/alpha, or to the directory given as B=.

CC       ?= cc
CFLAGS   ?= -O2 -g
B        ?= ../build/alpha
ALL_FLAGS = -std=c11 -Wall -Wextra -fPIE -pthread -Iinclude $(CFLAGS)
LDFLAGS  += -pie -pthread
ifeq ($(SANITIZE),1)
SAN       = -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer
ALL_FLAGS += $(SAN)
LDFLAGS   += $(SAN)
endif

LIB   := $(addprefix $(B)/,interp.o fp.o disasm.o peload.o lowmem.o modules.o)
UNIT  := $(addprefix $(B)/,test_interp test_peload test_msvcrt)
HDRS  := $(wildcard include/*.h tools/*.h)

all: $(B)/libaxp.a $(B)/axprun

$(B)/%.o: src/%.c $(HDRS) | $(B)
	$(CC) $(ALL_FLAGS) -c $< -o $@
$(B)/%.o: tools/%.c $(HDRS) | $(B)
	$(CC) $(ALL_FLAGS) -c $< -o $@
$(B)/%.o: tests/unit/%.c $(HDRS) | $(B)
	$(CC) $(ALL_FLAGS) -Itools -c $< -o $@

$(B)/libaxp.a: $(LIB)
	rm -f $@
	$(AR) rcs $@ $(LIB)
$(B)/axprun: $(B)/axprun.o $(B)/host.o $(B)/libaxp.a
	$(CC) $(LDFLAGS) $^ $(LDLIBS) -lm -o $@
$(B)/test_%: $(B)/test_%.o $(B)/host.o $(B)/libaxp.a
	$(CC) $(LDFLAGS) $^ $(LDLIBS) -lm -o $@

$(B):
	mkdir -p $@

# test_msvcrt needs an Alpha msvcrt.dll of your own and is skipped without: make test AXP_DLL_DIR=/path/to/dlls
test: all $(UNIT)
	@set -e; for t in $(UNIT); do echo "== $$t"; $$t; done
	$(MAKE) -f Makefile.fp check-fp FP_OUT=$(B)/fp CC="$(CC)" FP_CFLAGS="-std=c11 -Wall -Wextra $(CFLAGS) $(SAN)"

clean:
	rm -rf $(B)

.PHONY: all test clean
.SECONDARY:
