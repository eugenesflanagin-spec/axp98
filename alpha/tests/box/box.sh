#!/bin/bash
# box.sh [OPTION...] COMMAND...: runs a command in a closed box that has nothing private in it
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# In the box: no home folder, no network, no graphics card, no sound, no session bus, no sight of other processes. The
# computer is called axp98-test and the user axp98. Only the folders named here can be seen. The home folder itself, or a
# folder above it, is refused.
#
#   --work DIR        this folder is /work, writable (needed; or AXP98_WORK)
#   --ro DIR:NAME     DIR of the PC is NAME in the box, read only (may be repeated)
#   --rw DIR:NAME     the same, writable
#   --env NAME=VALUE  variable for the command (may be repeated)
#   --toolchain DIR   Alpha compiler, is /inst (or AXP98_TOOLCHAIN)
#   --programs DIR    your own Alpha programs, are /orig, read only (or AXP98_PROGRAMS)
#   --print           only show the bwrap command
#
# AXP98_CAPPED: a program that limits memory and time of the command that follows it. Without it the limits of the
# shell are used (ulimit: 4 GB of data for each process, no core file).
set -u
self=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=${AXP98_WORK:-} toolchain=${AXP98_TOOLCHAIN:-} programs=${AXP98_PROGRAMS:-} print=0
binds=() envs=()
die() { echo "box.sh: $*" >&2; exit 2; }
homes=("$(realpath -m "${HOME:-/}")")
h=$(getent passwd "$(id -u)" | cut -d: -f6); [ -n "$h" ] && homes+=("$(realpath -m "$h")")
own() { # DIR: ends the script when a home folder is DIR or lies in it. HOME can be changed, so the user list counts, too
  local d h; d=$(realpath "$1"); [ "$d" = / ] || d+=/
  for h in "${homes[@]}"; do [[ $h/ != "$d"* ]] || die "'$1' has the home folder in it; name a folder of its own"; done
}
pair() { # DIR:NAME
  [[ $1 == *:/* ]] || die "'$1' is not DIR:NAME"
  local dir=${1%%:/*} name=/${1#*:/}
  [ -e "$dir" ] || die "there is no '$dir'"
  own "$dir"
  binds+=("$2" "$(realpath "$dir")" "$name")
}
while [ $# -gt 0 ]; do
  case $1 in
  --work) work=${2:?}; shift 2;;
  --ro) pair "${2:?}" --ro-bind; shift 2;;
  --rw) pair "${2:?}" --bind; shift 2;;
  --env) [[ ${2:?} == [A-Za-z_]*=* ]] || die "'$2' is not NAME=VALUE"; envs+=(--setenv "${2%%=*}" "${2#*=}"); shift 2;;
  --toolchain) toolchain=${2:?}; shift 2;;
  --programs) programs=${2:?}; shift 2;;
  --print) print=1; shift;;
  --) shift; break;;
  -*) die "unknown option $1";;
  *) break;;
  esac
done
[ $# -gt 0 ] || die "no command"
[ -n "$work" ] && [ -d "$work" ] || die "--work must name a folder"
command -v bwrap >/dev/null || die "bubblewrap (bwrap) is not installed"
own "$work"; work=$(realpath "$work")

box=(bwrap --unshare-all --die-with-parent --new-session --hostname axp98-test --uid 1000 --gid 1000
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/bin /sbin --symlink usr/lib /lib)
if [ -d /usr/lib64 ] && [ ! -L /usr/lib64 ]; then box+=(--symlink usr/lib64 /lib64); else box+=(--symlink usr/lib /lib64); fi
for f in /etc/ld.so.cache /etc/fonts /etc/alternatives; do [ -e $f ] && box+=(--ro-bind $f $f); done
# own user list, so that the name of the PC's user is not in the box
box+=(--ro-bind "$self/passwd" /etc/passwd --ro-bind "$self/group" /etc/group
  --proc /proc --dev /dev --tmpfs /tmp --tmpfs /var --tmpfs /home --dir /home/axp98 --dir /run
  --clearenv --setenv PATH /inst/bin:/usr/bin --setenv HOME /home/axp98 --setenv USER axp98 --setenv LOGNAME axp98
  --setenv LC_ALL C.UTF-8 --setenv TERM dumb --setenv TZ UTC)
[ -n "$toolchain" ] && { [ -d "$toolchain" ] || die "there is no '$toolchain'"; own "$toolchain"; box+=(--ro-bind "$(realpath "$toolchain")" /inst); }
[ -n "$programs" ] && { [ -d "$programs" ] || die "there is no '$programs'"; own "$programs"; box+=(--ro-bind "$(realpath "$programs")" /orig); }
box+=(--bind "$work" /work ${binds[@]+"${binds[@]}"} ${envs[@]+"${envs[@]}"} --chdir /work)

if [ $print = 1 ]; then printf '%q ' "${box[@]}" "$@"; echo; exit 0; fi
if [ -n "${AXP98_CAPPED:-}" ]; then exec "$AXP98_CAPPED" "${box[@]}" "$@"; fi
ulimit -c 0; ulimit -d $((4 * 1024 * 1024)) || die "the memory limit could not be set"
exec "${box[@]}" "$@"
