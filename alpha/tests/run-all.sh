#!/bin/bash
# axp98 - all tests of the Alpha engine
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# run-all.sh [quick|long] [SEED]
#   quick (default)  under one minute
#   long             LONG_SECONDS (default 600) of comparison in two processes, and more thread rounds
# Environment: BUILD (default build/tests at the top of the repository), and AXP_SRC, AXP_FP as in build.sh.
# ALPHA_TOOLS: how to reach a C compiler for Alpha, see compiled/run.py; without one that step is skipped.
# Needs: gcc, python3, qemu-alpha. The exit code is 0 when every test passed.
set -u
export PYTHONDONTWRITEBYTECODE=1
renice -n 15 $$ >/dev/null
here=$(cd "$(dirname "$0")" && pwd)
mode=${1:-quick}
seed=${2:-$((RANDOM * 32768 + RANDOM))}
out=${BUILD:-$here/../../build/tests}
mkdir -p "$out"
out=$(cd "$out" && pwd)
case $mode in
    quick) seconds=20; rounds=300; jobs=1; long=() ;;
    long)  seconds=${LONG_SECONDS:-600}; rounds=10000; jobs=2; long=(--long) ;;
    *)     echo "usage: run-all.sh [quick|long] [SEED]" >&2; exit 2 ;;
esac
names=() results=()

step() {                                      # step NAME COMMAND...: run it, keep the output, note the result
    local name=$1 log="$out/$1.log" code
    shift
    "$@" >"$log" 2>&1
    code=$?
    names+=("$name")
    if [ $code -eq 0 ]; then
        results+=("ok      $(tail -n 1 "$log")")
    else
        results+=("FAILED  $(tail -n 1 "$log") [$log]")
        failed=1
    fi
}

failed=0
echo "Alpha tests, $mode mode, seed $seed"
step assembler python3 "$here/asm/test_asm.py"
if command -v qemu-alpha >/dev/null; then have_qemu=1; else have_qemu=0; echo "qemu-alpha not found: no comparison"; fi
if [ $have_qemu = 1 ]; then
    step programs python3 "$here/programs/build.py" "$out/programs" --check
    step generator python3 "$here/compare/compare.py" --work "$out" --self-test
else
    step programs python3 "$here/programs/build.py" "$out/programs"
fi
step build "$here/build.sh" "$out"
if [ -x "$out/caserun" ]; then
    step disassembler python3 "$here/compare/disasm_test.py" "$out/caserun"
    step host-tests "$out/host_tests" $rounds
    if [ -x "$out/pe_run" ]; then
        step engine-pe python3 "$here/programs/build.py" "$out/programs" --engine "$out/pe_run"
        if [ -e "$out/no-fp" ]; then
            echo "no floating point in this build: compiled C not tested"
        else
            step compiled-c python3 "$here/compiled/run.py" --engine "$out/pe_run" --work "$out" --seed "$seed" "${long[@]}"
        fi
    fi
    if [ $have_qemu = 1 ]; then
        step directed python3 "$here/directed/directed.py" --work "$out" --caserun "$out/caserun"
        nofp=()
        [ -e "$out/no-fp" ] && nofp=(--no-fp)
        for ((j = 0; j < jobs; j++)); do
            python3 "$here/compare/compare.py" --work "$out" --caserun "$out/caserun" --seconds $seconds \
                --seed $((seed + j * 1000000)) "${nofp[@]}" >"$out/compare$j.log" 2>&1 &
            pids[j]=$!
        done
        for ((j = 0; j < jobs; j++)); do
            if wait "${pids[j]}"; then result=ok; else result=FAILED; failed=1; fi
            names+=("compare$j")
            results+=("$(printf '%-7s' $result) $(tail -n 1 "$out/compare$j.log") [$out/compare$j.log]")
            grep -E '^  (operands|moves|random|fp |FP|skipped|FAILED)' "$out/compare$j.log" | cut -c 1-400
        done
    fi
elif [ $have_qemu = 1 ]; then
    step directed python3 "$here/directed/directed.py" --work "$out"
fi
echo
for i in "${!names[@]}"; do printf '%-14s %s\n' "${names[i]}" "${results[i]}"; done
if [ $failed = 0 ]; then echo "All tests passed."; else echo "Some tests failed. Repeat with: run-all.sh $mode $seed"; fi
exit $failed
