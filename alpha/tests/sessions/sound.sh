#!/bin/bash
# sound.sh PROGRAM ARGUMENTS...: does the sound of a program reach the sound server, and does the program end by itself?
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs in box.sh, inside "SOUND=1 session.sh KIND". The word @WAV in the arguments stands for a test sound of 3 seconds,
# 440 Hz. The output of the silent sound device is recorded while the program runs. Passed when most of the energy of the
# recording is at 440 Hz, it is longer than 2 seconds (the sleeping sound server cuts off the start) and the program has ended
# by itself. LIMIT is the time in seconds after which it is stopped, 60 if not given.
#   STOP=1            the program is one that does not end by itself; being stopped is no failure then
#   ANSWER=TITLE:KEY  press this key when a window with exactly this title comes
# The sound recorder of Windows NT 4 says here that another program has changed its settings, asks whether it may correct
# them, and stays open until it has an answer:
#   ANSWER="Sound Recorder:Return" sound.sh /orig/.../sndrec32.exe /play /close @WAV
here=$(dirname "$(readlink -f "$0")"); . "$here/wine-env.sh"
limit=${LIMIT:-60}; bad=0; tmp=$(mktemp -d) || exit 1; trap 'rm -rf "$tmp"' EXIT
python3 - "$tmp/tone.wav" <<'EOP'
import math, struct, sys, wave
with wave.open(sys.argv[1], "wb") as w:
    w.setparams((1, 2, 22050, 0, "NONE", ""))
    w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * n / 22050))) for n in range(3 * 22050)))
EOP
use_driver || exit 1
parec -d axp98-null.monitor --format=s16le --rate=22050 --channels=1 >"$tmp/record.raw" 2>"$tmp/parec.log" & rec=$!
sleep 0.5
answer=
if [ -n "$ANSWER" ]; then
    { "$here/desk.py" wait "=${ANSWER%:*}" "$limit" >/dev/null 2>&1 && sleep 1 && "$here/desk.py" key "${ANSWER##*:}" &&
        echo "     the question '${ANSWER%:*}' was answered with ${ANSWER##*:}"; } & answer=$!
fi
wav="Z:$tmp/tone.wav"
timeout "$limit" "$WINE" "${@//@WAV/${wav//\//\\}}"; rc=$?
sleep 1; kill $rec; wait $rec 2>/dev/null
[ -n "$answer" ] && { kill $answer; wait $answer; } 2>/dev/null
if [ $rc != 124 ]; then
    echo "ok   the program ended by itself, exit code $rc"
elif [ -n "$STOP" ]; then
    echo "     the program was stopped after $limit s, as asked with STOP=1"
else
    echo "FAIL the program did not end by itself and was stopped after $limit s"; bad=1
fi
python3 - "$tmp/record.raw" <<'EOP' || bad=1
import array, math, sys
data = array.array("h", open(sys.argv[1], "rb").read())
loud = [i for i, v in enumerate(data) if abs(v) > 500]
if not loud:
    print("FAIL no sound arrived (%d samples)" % len(data)); sys.exit(1)
part = data[loud[0]:loud[-1] + 1]
def power(freq):
    a = sum(v * math.cos(2 * math.pi * freq * n / 22050) for n, v in enumerate(part))
    b = sum(v * math.sin(2 * math.pi * freq * n / 22050) for n, v in enumerate(part))
    return 2 * (a * a + b * b) / len(part)
total = sum(v * v for v in part)
# the tone may be cut into pieces, so a narrow band around 440 Hz counts
seconds, share = len(part) / 22050, max(power(440 + d / 10) for d in range(-10, 11)) / total
print("%s %.1f s of sound, %.0f %% of its energy at 440 Hz" % ("ok  " if share > 0.8 and seconds > 2 else "FAIL", seconds, 100 * share))
sys.exit(not (share > 0.8 and seconds > 2))
EOP
exit $bad
